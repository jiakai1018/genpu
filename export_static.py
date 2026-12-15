"""
export_static.py — 把歌曲庫匯出成「靜態網站」（公開版，不需要 Colab 也能 24 小時打開）

    python export_static.py                     # 匯出到 site/
    python export_static.py --publish           # 匯出並推到 GitHub（需要 GITHUB_TOKEN、GITHUB_REPO）

私人使用：設定 SITE_PASSWORD 後每一頁都會加密，朋友輸入密碼才看得到（同一台裝置只要輸入一次）。

匯出內容：
    site/index.html      歌曲庫首頁：搜尋歌名、歌手、一句歌詞
    site/s/S001.html     每首歌的和弦譜（和網站同一個版面）
    site/robots.txt      請搜尋引擎不要收錄

和 Colab 網站的差別：
    - 不放音檔（版權），只能用 YouTube 內嵌播放；沒設定 YouTube 的歌只能看譜。
    - 不能新增歌曲、不能修改；要更新就在 Colab 加歌後重新匯出。
GitHub 上的網站由 Vercel（或 GitHub Pages）自動部署：Vercel 的 Root Directory 設成 site。
"""
import argparse
import base64
import colorsys
import hashlib
import html
import json
import os
import shutil
import subprocess
import tempfile

from library import list_songs, song_summary
from sheet_builder import sheet_data, write_page

DATA_DIR = os.environ.get("SONG_DATA_DIR", "data")
SITE_NAME = "跟譜"
NOTICE = "課程專題作品（Python 程式設計），僅供吉他練習交流；和弦與歌詞由程式自動辨識，可能有錯。"
HEAD = ('<meta name="robots" content="noindex, nofollow">\n'
        '<meta name="description" content="跟譜：華語歌曲吉他和弦譜，和弦、歌詞跟著音樂一起走。">')


def cover_color(text):
    hue = int(hashlib.md5(text.encode("utf-8")).hexdigest()[:4], 16) / 65535
    r, g, b = colorsys.hls_to_rgb(hue, 0.9, 0.55)
    return f"rgb({int(r * 255)},{int(g * 255)},{int(b * 255)})"


def short_key(key):
    return key.replace(" major", "").replace(" minor", "m") if key else ""


def hide_lyrics(data):
    """只公開和弦：歌詞換成空白（保留每個字的位置，和弦才對得上拍子）。"""
    for row in data["rows"]:
        for cell in row.get("cells") or []:
            cell["c"] = "　"
            cell.pop("zy", None)
            cell.pop("py", None)
    return data


# ---------------- 密碼鎖：整頁加密，只有知道密碼的人看得到 ----------------
# 網站是公開網址，但每一頁的內容都用 AES-256-GCM 加密（金鑰由密碼經 PBKDF2 推導），
# 瀏覽器輸入正確密碼後才在本機解密顯示；GitHub 上的檔案和網址本身都看不到歌詞與和弦。
ITERATIONS = 200_000


def make_locker(password):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt = os.urandom(16)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(password.encode("utf-8"))
    aes = AESGCM(key)

    def lock(page_html):
        nonce = os.urandom(12)
        blob = aes.encrypt(nonce, page_html.encode("utf-8"), None)
        payload = {"s": base64.b64encode(salt).decode(), "n": base64.b64encode(nonce).decode(),
                   "c": base64.b64encode(blob).decode(), "i": ITERATIONS}
        return LOCK_PAGE.replace("__PAYLOAD__", json.dumps(payload)).replace("__HEAD__", HEAD)
    return lock


def write_text(path, text, lock=None):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(lock(text) if lock else text)


def export(site_dir="site", data_dir=DATA_DIR, with_lyrics=True, password=None):
    if os.path.isdir(site_dir):
        shutil.rmtree(site_dir)
    os.makedirs(os.path.join(site_dir, "s"))
    lock = make_locker(password) if password else None
    top = (f'<nav class="topnav"><a href="../">← {SITE_NAME} 歌曲庫</a>'
           f'<span class="course">課程專題・僅供練習</span></nav>')
    songs = []
    for song in reversed(list_songs(data_dir)):
        summary = song_summary(song, data_dir)
        if not summary["ready"]:
            continue
        song_id = song["song_id"]
        try:
            data, _ = sheet_data(song_id, data_dir, compute_bars=False)
        except Exception as error:  # 一首壞掉不影響其他首
            print(f"[匯出] {song_id} 略過：{type(error).__name__}: {error}")
            continue
        if not with_lyrics:
            data = hide_lyrics(data)
        page = os.path.join(site_dir, "s", f"{song_id}.html")
        write_page(data, "", page, head=HEAD, top=top)
        if lock:
            with open(page, encoding="utf-8") as f:
                write_text(page, f.read(), lock)
        songs.append({"id": song_id, "title": song["title"], "artist": song["artist"],
                      "key": short_key(summary["key"]), "chords": summary["chords"],
                      "yt": bool(song.get("youtube")), "color": cover_color(song["title"]),
                      "lyrics": summary["lyrics"] if with_lyrics else ""})
    write_text(os.path.join(site_dir, "index.html"), index_html(songs), lock)
    with open(os.path.join(site_dir, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-agent: *\nDisallow: /\n")
    print(f"[匯出] {len(songs)} 首歌 → {os.path.abspath(site_dir)}" + ("（已加密碼鎖）" if lock else "（沒有密碼鎖，任何人都看得到）"))
    return site_dir, len(songs)


def index_html(songs):
    data = json.dumps(songs, ensure_ascii=False).replace("</", "<\\/")
    return INDEX.replace("__SONGS__", data).replace("__NOTICE__", html.escape(NOTICE)).replace("__HEAD__", HEAD)


def run(command, cwd=None, secret=""):
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        message = (result.stderr or result.stdout).replace(secret, "***") if secret else (result.stderr or result.stdout)
        raise RuntimeError(f"{' '.join(command[:3])} 失敗：{message.strip()[-500:]}")
    return result.stdout


CODE_FILES = ("README.md", "requirements.txt", "sheet_template.html")
CODE_DIRS = ("vendor",)
GITIGNORE = "data/\nsite_build/\n__pycache__/\n*.pyc\n.ipynb_checkpoints/\n"


def copy_code(code_dir, work):
    """把程式碼（*.py、版型、README）一起放進 repo 根目錄，期末交程式碼就用這個 repo。不含歌曲資料與音檔。"""
    for name in os.listdir(code_dir):
        path = os.path.join(code_dir, name)
        if (name.endswith(".py") or name in CODE_FILES) and os.path.isfile(path):
            shutil.copy2(path, os.path.join(work, name))
        elif name in CODE_DIRS and os.path.isdir(path):
            shutil.copytree(path, os.path.join(work, name), dirs_exist_ok=True)
    with open(os.path.join(work, ".gitignore"), "w", encoding="utf-8") as f:
        f.write(GITIGNORE)


def publish(site_dir, repo=None, token=None, branch="main", code_dir=None):
    """把 site/ 推到 GitHub repo 的 site/ 資料夾，順便更新程式碼（不含歌曲資料與音檔）。"""
    repo = (repo or os.environ.get("GITHUB_REPO", "")).strip().strip("/")
    token = (token or os.environ.get("GITHUB_TOKEN", "")).strip()
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/"):]
    repo = repo.removesuffix(".git")
    if not repo or not token:
        raise RuntimeError("需要在 Colab 密鑰設定 GITHUB_TOKEN 和 GITHUB_REPO（例如 yourname/genpu）")
    url = f"https://x-access-token:{token}@github.com/{repo}.git"
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "repo")
        try:
            run(["git", "clone", "--depth", "1", url, work], secret=token)
        except RuntimeError as error:
            if "empty repository" not in str(error) and "not found" not in str(error).lower():
                raise
            os.makedirs(work, exist_ok=True)
            run(["git", "init", "-b", branch], cwd=work)
            run(["git", "remote", "add", "origin", url], cwd=work, secret=token)
        target = os.path.join(work, "site")
        if os.path.isdir(target):
            shutil.rmtree(target)
        shutil.copytree(site_dir, target)
        copy_code(code_dir or os.path.dirname(os.path.abspath(__file__)), work)
        run(["git", "add", "-A"], cwd=work)
        if not run(["git", "status", "--porcelain"], cwd=work).strip():
            print("[發布] 網站內容沒有變化，不用更新")
            return False
        run(["git", "-c", "user.name=genpu-bot", "-c", "user.email=genpu-bot@users.noreply.github.com",
             "commit", "-m", "更新跟譜靜態網站與程式碼"], cwd=work)
        run(["git", "push", "origin", f"HEAD:{branch}"], cwd=work, secret=token)
    print(f"[發布] 已推到 https://github.com/{repo}（Vercel 約 30 秒後自動更新網站）")
    return True


LOCK_PAGE = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>跟譜</title>
__HEAD__
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #f9fafb; color: #111827;
         font-family: "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif; }
  @media (prefers-color-scheme: dark) { body { background: #0f1115; color: #e5e7eb; } .box { background: #171a21 !important; border-color: #262a33 !important; }
         input { background: #0f1115 !important; color: #e5e7eb !important; border-color: #262a33 !important; } }
  .box { background: #fff; border: 1px solid #e5e7eb; border-radius: 16px; padding: 26px 24px; width: min(340px, 88vw); text-align: center; }
  .logo { font-size: 28px; font-weight: 800; } .logo span { color: #2563eb; }
  p { color: #6b7280; font-size: 14px; margin: 6px 0 16px; }
  input { width: 100%; box-sizing: border-box; font: inherit; font-size: 16px; padding: 10px 14px; border: 1px solid #e5e7eb; border-radius: 10px; }
  button { margin-top: 10px; width: 100%; font: inherit; font-size: 15px; padding: 10px; border: 0; border-radius: 10px; background: #2563eb; color: #fff; cursor: pointer; }
  #err { color: #dc2626; font-size: 13px; min-height: 1.4em; margin-top: 8px; }
</style>
</head>
<body>
<form class="box" id="form" hidden>
  <div class="logo">跟<span>譜</span></div>
  <p>私人歌譜，請輸入密碼</p>
  <input id="pw" type="password" autocomplete="current-password" placeholder="密碼" autofocus>
  <button type="submit">進入</button>
  <div id="err"></div>
</form>
<script>
// 全部包在函式裡：解密後的頁面會寫進同一個視窗，外層不能留下全域變數，免得和頁面自己的變數撞名
(() => {
  const P = __PAYLOAD__, STORE = "genpu-site-password";
  const bytes = b => Uint8Array.from(atob(b), c => c.charCodeAt(0));
  async function unlock(pw) {
    const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
    const key = await crypto.subtle.deriveKey({name: "PBKDF2", salt: bytes(P.s), iterations: P.i, hash: "SHA-256"},
                                              base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
    const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: bytes(P.n)}, key, bytes(P.c));
    return new TextDecoder().decode(plain);
  }
  async function show(pw, remember) {
    const html = await unlock(pw);
    try { if (remember) localStorage.setItem(STORE, pw); } catch (e) {}
    document.open(); document.write(html); document.close();
  }
  (async () => {
    let saved = null;
    try { saved = localStorage.getItem(STORE); } catch (e) {}
    if (saved) { try { await show(saved, false); return; } catch (e) { try { localStorage.removeItem(STORE); } catch (_) {} } }
    const form = document.getElementById("form"); form.hidden = false;
    form.onsubmit = async e => {
      e.preventDefault();
      try { await show(document.getElementById("pw").value, true); }
      catch (err) { document.getElementById("err").textContent = "密碼不對，再試一次"; }
    };
  })();
})();
</script>
</body>
</html>
"""


INDEX = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>跟譜 · 華語歌曲吉他譜</title>
__HEAD__
<style>
  :root { color-scheme: light; --bg:#fff; --ink:#111827; --muted:#6b7280; --faint:#9ca3af; --line:#e5e7eb; --soft:#f9fafb;
          --accent:#2563eb; --accent-ink:#1d4ed8; --card:#fff; --tag:#f3f4f6; }
  :root[data-theme=dark] { color-scheme: dark; --bg:#0f1115; --ink:#e5e7eb; --muted:#9ca3af; --faint:#6b7280; --line:#262a33;
          --soft:#171a21; --accent:#60a5fa; --accent-ink:#93c5fd; --card:#12151b; --tag:#1f2430; }
  @media (prefers-color-scheme: dark) { :root:not([data-theme=light]) { color-scheme: dark; --bg:#0f1115; --ink:#e5e7eb; --muted:#9ca3af;
          --faint:#6b7280; --line:#262a33; --soft:#171a21; --accent:#60a5fa; --accent-ink:#93c5fd; --card:#12151b; --tag:#1f2430; } }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--ink); font-family: "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif; }
  .wrap { max-width: 1000px; margin: 0 auto; padding: 28px 20px 40px; }
  header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
  .logo { font-size: 30px; font-weight: 800; letter-spacing: .04em; } .logo span { color: var(--accent); }
  .tag { color: var(--muted); margin-top: 4px; }
  button { font: inherit; font-size: 14px; color: var(--ink); background: var(--card); border: 1px solid var(--line);
           border-radius: 999px; padding: 6px 14px; cursor: pointer; white-space: nowrap; }
  .search { margin: 26px 0 10px; display: flex; align-items: center; gap: 10px; background: var(--soft); border: 1px solid var(--line);
            border-radius: 999px; padding: 12px 18px; }
  .search input { flex: 1; border: 0; outline: 0; background: transparent; color: var(--ink); font: inherit; font-size: 17px; min-width: 0; }
  #count { color: var(--muted); font-size: 14px; margin: 14px 4px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }
  a.card { display: flex; gap: 14px; align-items: center; padding: 16px; border: 1px solid var(--line); border-radius: 16px;
           background: var(--card); color: inherit; text-decoration: none; transition: border-color .15s, transform .15s; }
  a.card:hover { border-color: var(--accent); transform: translateY(-1px); }
  .cover { width: 56px; height: 56px; border-radius: 12px; flex: none; display: grid; place-items: center; font-weight: 700; color: #1f2937; }
  :root[data-theme=dark] .cover { filter: saturate(.8) brightness(.85); }
  .t { font-weight: 700; font-size: 17px; } .a { color: var(--muted); font-size: 14px; margin-top: 2px; }
  .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .tags span { font-size: 12px; background: var(--tag); border-radius: 999px; padding: 2px 8px; color: var(--muted); }
  .tags span.yt { color: #dc2626; } .hit { color: var(--accent-ink); font-size: 13px; margin-top: 6px; }
  footer { margin-top: 40px; color: var(--faint); font-size: 12px; line-height: 1.6; border-top: 1px solid var(--line); padding-top: 14px; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div><div class="logo">跟<span>譜</span></div><div class="tag">搜尋一首歌，和弦、歌詞跟著音樂一起走。</div></div>
    <button id="theme" type="button" title="切換外觀"></button>
  </header>
  <label class="search"><span aria-hidden="true">🔍</span><input id="q" type="search" placeholder="搜尋歌名、歌手，或一句歌詞" autocomplete="off"></label>
  <div id="count"></div>
  <div class="grid" id="grid"></div>
  <footer>__NOTICE__<br>點開歌曲後可用 YouTube 同步播放；轉調、Capo、級數、和聲上色等功能都在譜上方。</footer>
</div>
<script>
const SONGS = __SONGS__;
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const norm = s => String(s || "").toLowerCase().replace(/[\\s\\p{P}\\p{S}]+/gu, "");
function render() {
  const q = norm($("q").value), cards = [];
  for (const s of SONGS) {
    let hit = "";
    if (q) {
      const inName = norm(s.title).includes(q) || norm(s.artist).includes(q);
      const line = (s.lyrics || "").split("\\n").find(l => norm(l).includes(q)) || "";
      if (!inName && !line) continue;
      if (!inName) hit = line;
    }
    cards.push(`<a class="card" href="s/${esc(s.id)}.html"><div class="cover" style="background:${s.color}">${esc(s.key || "…")}</div>` +
      `<div><div class="t">${esc(s.title)}</div><div class="a">${esc(s.artist)}</div><div class="tags">` +
      (s.key ? `<span>${esc(s.key)} 調</span>` : "") + `<span>${s.chords} 種和弦</span>` + (s.yt ? `<span class="yt">▶ YouTube</span>` : "") +
      `</div>${hit ? `<div class="hit">「${esc(hit)}」</div>` : ""}</div></a>`);
  }
  $("grid").innerHTML = cards.join("");
  $("count").textContent = cards.length ? `共 ${cards.length} 首` + (q ? `符合「${$("q").value}」` : "") : (q ? `找不到「${$("q").value}」` : "歌曲庫還是空的");
}
const KEY = "genpu-theme", NAMES = {auto: "◐ 跟隨系統", light: "☀ 淺色", dark: "☾ 深色"}, ORDER = ["auto", "light", "dark"];
function theme() { try { return localStorage.getItem(KEY) || "auto"; } catch (e) { return "auto"; } }
function applyTheme(v) { if (v === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = v; $("theme").textContent = NAMES[v]; }
$("theme").onclick = () => { const v = ORDER[(ORDER.indexOf(theme()) + 1) % 3]; try { localStorage.setItem(KEY, v); } catch (e) {} applyTheme(v); };
applyTheme(theme());
$("q").addEventListener("input", render);
render();
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="匯出跟譜靜態網站")
    parser.add_argument("--out", default="site")
    parser.add_argument("--no-lyrics", action="store_true", help="公開版只放和弦、不放歌詞")
    parser.add_argument("--publish", action="store_true", help="匯出後推到 GitHub")
    parser.add_argument("--no-password", action="store_true", help="不加密碼鎖（任何拿到網址的人都看得到）")
    args = parser.parse_args()
    password = os.environ.get("SITE_PASSWORD", "").strip()
    if not password and not args.no_password:
        raise SystemExit("沒有設定 SITE_PASSWORD：為了只給自己和朋友看，公開網站需要密碼。"
                         "請在 Colab 密鑰新增 SITE_PASSWORD；真的要不加密碼才用 --no-password。")
    site, count = export(args.out, DATA_DIR, with_lyrics=not args.no_lyrics, password=password or None)
    if args.publish and count:
        publish(site)


if __name__ == "__main__":
    main()
