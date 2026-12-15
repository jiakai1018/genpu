"""
app.py — 「跟譜」網站介面（F6）：歌曲庫搜尋 → 和弦譜（音檔或 YouTube 同步播放）；新增歌曲時自動分軌、歌詞、和弦、對齊

在 Colab 執行（會產生一個 https://xxxx.gradio.live 公開網址，手機也能開）：
    !python app.py --share
在自己電腦執行（開 http://127.0.0.1:7860）：
    python app.py
不開網站、直接處理一首（除錯用）：
    python app.py --song S001
"""

import argparse
import colorsys
import hashlib
import html
import os
import time
import re
import traceback
from urllib.parse import quote_plus

import gradio as gr

from chord_recognition import recognize_chords
from library import add_song, get_song, list_songs, song_summary, update_song, youtube_id
from lyrics_fetcher import fetch_lyrics_synced
import lyrics_processor
from lyrics_processor import is_punctuation, lrc_path, process_lyrics, separate, to_traditional
from sheet_builder import build_offline, build_sheet, needs_bars

DATA_DIR = os.environ.get("SONG_DATA_DIR", "data")

THEME = gr.themes.Base(
    primary_hue="blue", neutral_hue="slate", radius_size="lg",
    font=[gr.themes.GoogleFont("Noto Sans TC"), "PingFang TC", "Microsoft JhengHei", "system-ui", "sans-serif"],
).set(
    body_background_fill="#ffffff", body_background_fill_dark="#0f1115",
    block_border_width="0px", block_shadow="none", block_background_fill_dark="#0f1115",
    button_primary_background_fill="#2563eb", button_primary_background_fill_hover="#1d4ed8",
    button_primary_background_fill_dark="#3b82f6", button_primary_background_fill_hover_dark="#60a5fa",
    button_primary_text_color="#ffffff", input_background_fill="#f9fafb", input_background_fill_dark="#171a21",
)

# 外觀切換：淺色／深色／跟隨系統。網站與和弦譜共用同一個設定（存在瀏覽器 localStorage 的 genpu-theme）。
HEAD = """
<script>
(function () {
  var KEY = "genpu-theme", NAMES = {auto: "◐ 跟隨系統", light: "☀ 淺色", dark: "☾ 深色"}, ORDER = ["auto", "light", "dark"];
  function current() { try { return localStorage.getItem(KEY) || "auto"; } catch (e) { return "auto"; } }
  function apply(v) {
    var dark = v === "dark" || (v === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
    if (document.body) document.body.classList.toggle("dark", dark);
    document.querySelectorAll("iframe").forEach(function (f) {
      try { if (f.contentWindow && f.contentWindow.genpuApplyTheme) f.contentWindow.genpuApplyTheme(v); } catch (e) {}
    });
    var b = document.getElementById("genpu-theme"); if (b) b.textContent = NAMES[v];
  }
  window.genpuSetTheme = function (v) { try { localStorage.setItem(KEY, v); } catch (e) {} apply(v); };
  function boot() {
    if (!document.getElementById("genpu-theme")) {
      var b = document.createElement("button");
      b.id = "genpu-theme"; b.type = "button"; b.title = "切換外觀";
      b.onclick = function () { window.genpuSetTheme(ORDER[(ORDER.indexOf(current()) + 1) % 3]); };
      document.body.appendChild(b);
    }
    apply(current());
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
  [300, 1200, 3000].forEach(function (ms) { setTimeout(function () { apply(current()); }, ms); });
  if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { apply(current()); });
})();
</script>
"""

CSS = """
.gradio-container { max-width: 1080px !important; margin: auto !important; padding-top: 8px !important; }
#genpu-theme { position: absolute; top: 14px; right: 16px; z-index: 100; font: 14px "Noto Sans TC", system-ui, sans-serif;
  padding: 6px 14px; border-radius: 999px; border: 1px solid #e5e7eb; background: #fff; color: #374151; cursor: pointer; }
.dark #genpu-theme { background: #171a21; border-color: #262a33; color: #d1d5db; }
.dark #brand .logo { color: #e5e7eb; } .dark #brand .logo span { color: #60a5fa; } .dark #brand .tag, .dark #count { color: #9ca3af; }
.dark #library button.gallery-item, .dark #library .gallery-item { background: #12151b !important; border-color: #262a33 !important; }
.dark #library button.gallery-item:hover, .dark #library .gallery-item:hover { border-color: #1e3a8a !important; }
.dark .song-card .t { color: #e5e7eb; } .dark .song-card .a { color: #9ca3af; }
.dark .song-card .tags span { background: #1f2430; color: #d1d5db; }
.dark .song-card .tags span.yt { background: #3b1219; color: #fca5a5; } .dark .song-card .tags span.wait { background: #3a2a0c; color: #fcd34d; }
.dark .song-card .hit { color: #93c5fd; } .dark .song-card .cover { filter: saturate(.8) brightness(.85); }
.dark #sheetframe iframe { border-color: #262a33; background: #0f1115; }
footer { display: none !important; }
#brand { padding: 22px 4px 6px; }
#brand .logo { font-size: 26px; font-weight: 700; letter-spacing: .02em; color: #111827; }
#brand .logo span { color: #2563eb; }
#brand .tag { color: #6b7280; font-size: 15px; margin-top: 4px; }
#search textarea, #search input { font-size: 18px !important; padding: 14px 18px !important; border-radius: 999px !important; }
#count { color: #6b7280; font-size: 14px; padding: 2px 6px; }
#library .label, #library > .label-wrap { display: none !important; }
#library .gallery { display: grid !important; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px; }
#library .gallery-item { width: 100% !important; margin: 0 !important; }
#library button.gallery-item, #library .gallery-item { border: 1px solid #e5e7eb !important; border-radius: 16px !important;
  background: #fff !important; padding: 0 !important; text-align: left !important; transition: box-shadow .15s, border-color .15s; }
#library button.gallery-item:hover, #library .gallery-item:hover { border-color: #bfdbfe !important; box-shadow: 0 6px 20px rgba(37,99,235,.08); }
.song-card { display: flex; gap: 14px; align-items: center; padding: 14px; width: 100%; min-width: 0; }
.song-card .cover { flex: none; width: 56px; height: 56px; border-radius: 14px; display: grid; place-items: center;
  font-weight: 700; font-size: 18px; color: #1f2937; }
.song-card .meta { min-width: 0; flex: 1; }
.song-card .t { font-weight: 700; font-size: 16px; color: #111827; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.song-card .a { color: #6b7280; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.song-card .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.song-card .tags span { font-size: 12px; color: #374151; background: #f3f4f6; border-radius: 999px; padding: 1px 9px; }
.song-card .tags span.yt { background: #fef2f2; color: #b91c1c; }
.song-card .tags span.wait { background: #fffbeb; color: #92400e; }
.song-card .hit { margin-top: 6px; font-size: 13px; color: #2563eb; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.empty { color: #6b7280; padding: 40px 0; text-align: center; }
#sheetframe iframe { width: 100%; height: 86vh; border: 1px solid #e5e7eb; border-radius: 16px; background: #fff; }
.hint { color: #6b7280; font-size: 13px; }
"""


# ---------------- 處理流程 ----------------

def audio_duration(song_id):
    song = get_song(song_id, DATA_DIR)
    try:
        import soundfile as sf
        return sf.info(os.path.join(DATA_DIR, song["audio_path"])).duration
    except Exception:
        return None


def find_lyrics(song_id, title=None, artist=None):
    """用歌名、歌手上 LRCLIB 找歌詞。回傳 (歌詞, 說明)，找不到時歌詞是 None。
    有同步時間的話存成 data/lyrics/S001.lrc，對齊時當作錨點。"""
    song = get_song(song_id, DATA_DIR) or {}
    try:
        text, note, synced = fetch_lyrics_synced(title or song.get("title", ""),
                                                 artist if artist is not None else song.get("artist", ""),
                                                 audio_duration(song_id))
        path = lrc_path(song_id, DATA_DIR)
        if text and synced:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(synced)
        elif text and os.path.exists(path):
            os.remove(path)                     # 換了一份沒有時間的歌詞，舊的錨點不能再用
        return text, note
    except Exception as error:
        traceback.print_exc()
        return None, f"找歌詞時出錯：{type(error).__name__}"


def run_chords(song_id, method="deep", use_vote=False):
    """辨識和弦；深度學習模型失敗或沒有輸出時，自動改用模板法。回傳警告訊息清單。"""
    if method == "deep":
        try:
            recognize_chords(song_id, DATA_DIR, method="deep", use_vote=use_vote)
            return []
        except Exception as error:
            traceback.print_exc()
            reason = f"{type(error).__name__}: {error}"
            recognize_chords(song_id, DATA_DIR, method="template", mode="triad", use_vote=use_vote)
            return [f"深度學習和弦模型失敗，已改用模板法（{reason[:300]}）"]
    recognize_chords(song_id, DATA_DIR, method="template", mode="triad", use_vote=use_vote)
    return []


def process_song(song_id, lyrics_text=None, model_size="medium", method="deep", progress=None, auto_lyrics=True):
    """完整流程。歌詞失敗時仍然產生只有和弦的譜，並回傳訊息清單。"""
    def step(value, text):
        if progress is not None:
            progress(value, desc=text)
        print(f"[{song_id}] {text}")

    notes = []
    step(0.05, "分離人聲與伴奏（Demucs）…")
    separate(song_id, DATA_DIR)

    if auto_lyrics and not (lyrics_text and lyrics_text.strip()):
        step(0.3, "上網找歌詞（LRCLIB）…")
        found, note = find_lyrics(song_id)
        if found:
            lyrics_text = found
            notes.append(f"歌詞來源：{note}，已對齊到你的音檔")
        else:
            notes.append(f"{note}，改用 AI 聽寫歌詞（可能有錯字）")

    step(0.35, "辨識歌詞（Whisper）…" if not (lyrics_text and lyrics_text.strip()) else "把歌詞對齊到音檔…")
    try:
        process_lyrics(song_id, lyrics_text, DATA_DIR, model_size)
        if lyrics_processor.LAST_ANCHOR_NOTE:
            notes.append(lyrics_processor.LAST_ANCHOR_NOTE)
    except Exception as error:
        traceback.print_exc()
        notes.append(f"歌詞辨識失敗，先只顯示和弦：{type(error).__name__}: {error}")

    step(0.7, "辨識和弦、調性與小節…")
    notes += run_chords(song_id, method)

    step(0.92, "排版和弦譜…")
    path = build_sheet(song_id, DATA_DIR)
    step(1.0, "完成")
    return path, notes


# ---------------- 歌曲庫 ----------------

def normalise(text):
    return re.sub(r"[\s\W_]+", "", to_traditional(text or "").lower())


def cover_color(text):
    hue = int(hashlib.md5(text.encode("utf-8")).hexdigest()[:4], 16) / 65535
    r, g, b = colorsys.hls_to_rgb(hue, 0.9, 0.55)
    return f"rgb({int(r * 255)},{int(g * 255)},{int(b * 255)})"


def card_html(song, summary, hit=""):
    key = summary["key"].replace(" major", "").replace(" minor", "m") if summary["key"] else "…"
    tags = []
    if summary["ready"]:
        tags.append(f"<span>{html.escape(key)} 調</span><span>{summary['chords']} 種和弦</span>")
    else:
        tags.append("<span class='wait'>處理中或未完成</span>")
    if song.get("youtube"):
        tags.append("<span class='yt'>▶ YouTube</span>")
    hit_html = f"<div class='hit'>「{html.escape(hit)}」</div>" if hit else ""
    return (f"<div class='song-card'><div class='cover' style='background:{cover_color(song['title'])}'>{html.escape(key)}</div>"
            f"<div class='meta'><div class='t'>{html.escape(song['title'])}</div>"
            f"<div class='a'>{html.escape(song['artist'])}</div><div class='tags'>{''.join(tags)}</div>{hit_html}</div></div>")


def search_library(query=""):
    """用歌名、歌手或一句歌詞搜尋。回傳 (卡片, 歌曲編號, 說明文字)。"""
    wanted = normalise(query)
    cards, ids = [], []
    for song in reversed(list_songs(DATA_DIR)):
        summary = song_summary(song, DATA_DIR)
        hit = ""
        if wanted:
            in_name = wanted in normalise(song["title"]) or wanted in normalise(song["artist"])
            line = next((l for l in summary["lyrics"].splitlines() if wanted in normalise(l)), "")
            if not in_name and not line:
                continue
            hit = "".join(ch for ch in line if not is_punctuation(ch)) if (line and not in_name) else ""
        cards.append([card_html(song, summary, hit)])
        ids.append(song["song_id"])
    if not ids:
        message = f"找不到「{query}」。到「新增歌曲」上傳一次，之後大家都能搜尋到。" if wanted else "歌曲庫還是空的，先到「新增歌曲」上傳第一首。"
    else:
        message = f"共 {len(ids)} 首" + (f"符合「{query}」" if wanted else "")
    return cards, ids, message


def song_choices():
    return [(f"{s['title']} － {s['artist']}", s["song_id"]) for s in reversed(list_songs(DATA_DIR))]


def sheet_iframe(path):
    web = path.replace(".html", "_web.html")
    if os.path.exists(web):
        path = web
    with open(path, encoding="utf-8") as f:
        page = f.read()
    return f'<iframe srcdoc="{html.escape(page, quote=True)}" allow="autoplay; encrypted-media; fullscreen"></iframe>'


def youtube_fields(song_id):
    song = get_song(song_id, DATA_DIR) or {}
    url = f"https://www.youtube.com/watch?v={song['youtube']}" if song.get("youtube") else ""
    offset = float(song.get("yt_offset") or 0)
    query = quote_plus(f"{song.get('title', '')} {song.get('artist', '')}")
    link = f"<span class='hint'>還沒有影片？<a href='https://www.youtube.com/results?search_query={query}' target='_blank'>在 YouTube 搜尋這首歌 ↗</a>，複製網址貼到上面。</span>"
    return url, offset, link


def open_song(song_id):
    """打開一首歌（快速）：資料沒變就用上次的譜；不在這裡算小節線，也不產生離線下載檔。"""
    if not song_id:
        return "", None, "", 0, ""
    path = build_sheet(song_id, DATA_DIR, compute_bars=False)
    url, offset, link = youtube_fields(song_id)
    return sheet_iframe(path), None, url, offset, link


def on_finish(song_id):
    """打開之後在背景做比較慢的事：舊歌補算小節線（算好才更新畫面）、準備離線下載檔。"""
    if not song_id:
        return gr.update(), None
    frame = gr.update()
    if needs_bars(song_id, DATA_DIR):
        frame = sheet_iframe(build_sheet(song_id, DATA_DIR, compute_bars=True, force=True))
    try:
        offline = build_offline(song_id, DATA_DIR)
    except Exception:
        traceback.print_exc()
        offline = None
    return frame, offline


# ---------------- 事件 ----------------

def on_search(query):
    cards, ids, message = search_library(query)
    return gr.Dataset(samples=cards or [["<div class='empty'>沒有符合的歌曲</div>"]]), ids, message


def on_card(index, ids):
    if index is None or not ids or index >= len(ids):
        raise gr.Error("請點一首歌")
    song_id = ids[index]
    frame, path, url, offset, link = open_song(song_id)
    return (gr.update(choices=song_choices(), value=song_id), frame, path, url, offset, link, gr.update(selected="sheet"))


def on_pick(song_id):
    return open_song(song_id)


def on_save_youtube(song_id, url, offset):
    if not song_id:
        raise gr.Error("請先選一首歌")
    vid = youtube_id(url)
    if url and url.strip() and not vid:
        raise gr.Error("看不懂這個 YouTube 網址，請貼影片頁面的網址（例如 https://www.youtube.com/watch?v=...）")
    update_song(song_id, DATA_DIR, youtube=vid, yt_offset=round(float(offset or 0), 2) if vid else "")
    gr.Info("已儲存 YouTube 設定" if vid else "已移除 YouTube 影片")
    return open_song(song_id)


def on_upload(audio_path, title, artist, youtube, lyrics, model_size, method, auto_lyrics, progress=gr.Progress()):
    if not audio_path:
        raise gr.Error("請先選擇音檔")
    try:
        song_id = add_song(audio_path, title, artist, DATA_DIR, youtube)
    except ValueError as error:
        raise gr.Error(str(error))
    try:
        path, notes = process_song(song_id, lyrics, model_size, method, progress, auto_lyrics)
    except Exception as error:
        traceback.print_exc()
        raise gr.Error(f"{song_id} 處理失敗：{type(error).__name__}: {error}")
    message = f"✅ 已加入歌曲庫" + "".join(f"\n{'ℹ️' if n.startswith('歌詞來源') else '⚠️'} {n}" for n in notes)
    frame, path, url, offset, link = open_song(song_id)
    cards, ids, count = search_library("")
    return (frame, path, message, gr.update(choices=song_choices(), value=song_id), url, offset, link,
            gr.Dataset(samples=cards), ids, count, gr.update(selected="sheet"))


def on_rechord(song_id, method, use_vote, progress=gr.Progress()):
    if not song_id:
        raise gr.Error("請先選一首歌")
    progress(0.2, desc="重新辨識和弦…")
    try:
        notes = run_chords(song_id, method, use_vote)
    except Exception as error:
        traceback.print_exc()
        raise gr.Error(f"和弦辨識失敗：{type(error).__name__}: {error}")
    if notes:
        gr.Warning(notes[0])
    frame, *_ = open_song(song_id)
    return frame, None


def on_find_lyrics(song_id, title, artist):
    if not song_id:
        raise gr.Error("請先選一首歌")
    found, note = find_lyrics(song_id, title.strip() or None, artist.strip() if artist.strip() else None)
    if not found:
        raise gr.Error(f"{note}。可以換個歌名或原唱歌手再找，或自己貼歌詞")
    gr.Info(f"找到了：{note}。確認歌詞沒問題後按「重新對齊」")
    return found


def on_realign(song_id, lyrics, model_size, progress=gr.Progress()):
    if not song_id:
        raise gr.Error("請先選一首歌")
    if not lyrics or not lyrics.strip():
        raise gr.Error("請貼上正確歌詞")
    progress(0.2, desc="用你貼的歌詞重新對齊時間…")
    try:
        process_lyrics(song_id, lyrics, DATA_DIR, model_size)
    except Exception as error:
        raise gr.Error(f"重新對齊失敗：{error}")
    progress(0.9, desc="重新排版…")
    frame, *_ = open_song(song_id)
    return frame, None


# ---------------- 版面 ----------------

def build_app():
    cards, ids, count = search_library("")
    with gr.Blocks(title="跟譜 · 華語歌曲吉他譜") as demo:
        gr.HTML("<div id='brand'><div class='logo'>跟<span>譜</span></div>"
                "<div class='tag'>搜尋一首歌，和弦、歌詞跟著音樂一起走。</div></div>")
        ids_state = gr.State(ids)
        with gr.Tabs() as tabs:
            with gr.Tab("歌曲庫", id="library"):
                search = gr.Textbox(placeholder="🔍  搜尋歌名、歌手，或一句歌詞", show_label=False, elem_id="search")
                count_md = gr.Markdown(count, elem_id="count")
                library = gr.Dataset(components=[gr.HTML(visible=False)], samples=cards or [["<div class='empty'>歌曲庫還是空的</div>"]],
                                     type="index", layout="gallery", samples_per_page=24, elem_id="library", label="歌曲")

            with gr.Tab("和弦譜", id="sheet"):
                with gr.Row(equal_height=True):
                    picker = gr.Dropdown(choices=song_choices(), label="歌曲", scale=3)
                    download = gr.File(label="下載離線版（單一 HTML，含音檔；打開歌曲後幾秒內準備好）", scale=2)
                sheet = gr.HTML(elem_id="sheetframe")
                with gr.Accordion("YouTube 設定", open=False):
                    with gr.Row():
                        yt_url = gr.Textbox(label="YouTube 網址", placeholder="https://www.youtube.com/watch?v=…", scale=3)
                        yt_offset = gr.Number(label="對齊偏移（秒）", value=0, step=0.1, scale=1,
                                              info="影片比音檔晚幾秒開始唱；可在譜頁按「第一句開始唱了」算出來")
                    yt_link = gr.HTML()
                    save_yt = gr.Button("儲存 YouTube 設定", variant="primary")
                with gr.Accordion("和弦不對？重新辨識和弦", open=False):
                    re_method = gr.Radio([("深度學習（lv-chordia）", "deep"), ("模板比對（備案）", "template")],
                                         value="deep", label="和弦辨識方法")
                    re_vote = gr.Checkbox(value=False, label="重複段落投票修正（實驗功能）",
                                          info="重複的段落互相投票修正和弦；實測 7 首平均只進步 0.2 個百分點，預設關閉")
                    rechord = gr.Button("重新辨識和弦")
                with gr.Accordion("歌詞有錯字？上網找歌詞或自己貼，再重新對齊", open=False):
                    with gr.Row():
                        search_title = gr.Textbox(label="搜尋用歌名（空白＝用歌曲庫的歌名）")
                        search_artist = gr.Textbox(label="搜尋用歌手（翻唱請填原唱）")
                        find = gr.Button("上網找歌詞（LRCLIB）")
                    fix_lyrics = gr.Textbox(lines=8, label="正確歌詞（一行一句，可以自己修改）")
                    fix_model = gr.Radio(["small", "medium", "large-v3"], value="medium", label="對齊用模型")
                    fix = gr.Button("重新對齊")

            with gr.Tab("新增歌曲", id="upload"):
                gr.Markdown("每首歌只要上傳**一次**，處理完就會加入歌曲庫，之後所有人都能直接搜尋。")
                with gr.Row():
                    with gr.Column(scale=3):
                        audio = gr.Audio(label="音檔（mp3／wav／m4a／flac，50 MB 內）", type="filepath", sources=["upload"])
                        with gr.Row():
                            title = gr.Textbox(label="歌名", placeholder="例如：小手拉大手")
                            artist = gr.Textbox(label="歌手／版本", placeholder="例如：梁靜茹")
                        youtube = gr.Textbox(label="YouTube 網址（選填）", placeholder="之後也可以在「和弦譜」的 YouTube 設定補上")
                        lyrics = gr.Textbox(label="正確歌詞（選填）", lines=5,
                                            placeholder="有貼歌詞：只對齊時間，不會有錯字\n沒貼：自動上網找歌詞；找不到才用 AI 聽寫")
                    with gr.Column(scale=2):
                        auto_lyrics = gr.Checkbox(value=True, label="沒貼歌詞時，自動上 LRCLIB 找歌詞",
                                                  info="翻唱版請在「歌手」填原唱，或寫成「原唱 翻唱者」")
                        model_size = gr.Radio(["small", "medium", "large-v3"], value="medium", label="歌詞辨識模型",
                                              info="large-v3 最準但最慢")
                        method = gr.Radio([("深度學習（lv-chordia）", "deep"), ("模板比對（備案）", "template")],
                                          value="deep", label="和弦辨識方法")
                        run = gr.Button("加入歌曲庫", variant="primary", size="lg")
                        status = gr.Textbox(label="狀態", interactive=False, lines=3)
                        gr.Markdown("<span class='hint'>音檔只存在這個 Colab／雲端硬碟，不會上傳到其他地方；僅供個人練習使用。</span>")

        finish = dict(fn=on_finish, inputs=picker, outputs=[sheet, download], show_progress="hidden")
        search.change(on_search, search, [library, ids_state, count_md], show_progress="hidden")
        library.click(on_card, [library, ids_state], [picker, sheet, download, yt_url, yt_offset, yt_link, tabs]).then(**finish)
        picker.input(on_pick, picker, [sheet, download, yt_url, yt_offset, yt_link]).then(**finish)
        save_yt.click(on_save_youtube, [picker, yt_url, yt_offset], [sheet, download, yt_url, yt_offset, yt_link]).then(**finish)
        run.click(on_upload, [audio, title, artist, youtube, lyrics, model_size, method, auto_lyrics],
                  [sheet, download, status, picker, yt_url, yt_offset, yt_link, library, ids_state, count_md, tabs]).then(**finish)
        rechord.click(on_rechord, [picker, re_method, re_vote], [sheet, download]).then(**finish)
        find.click(on_find_lyrics, [picker, search_title, search_artist], fix_lyrics)
        fix.click(on_realign, [picker, fix_lyrics, fix_model], [sheet, download]).then(**finish)
        demo.load(lambda: on_search(""), None, [library, ids_state, count_md])
    return demo


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--share", action="store_true", help="產生公開網址（Colab 一定要加）")
    parser.add_argument("--ngrok", action="store_true",
                        help="用 ngrok 固定網址取代 gradio.live 亂碼網址（需要環境變數 NGROK_TOKEN）")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--song", help="不開網站，直接處理這首（例如 S001）")
    parser.add_argument("--lyrics", help="搭配 --song：正確歌詞文字檔")
    args = parser.parse_args()

    if args.song:
        text = open(args.lyrics, encoding="utf-8").read() if args.lyrics else None
        path, notes = process_song(args.song, text)
        print(path, *notes, sep="\n")
        return

    os.makedirs(DATA_DIR, exist_ok=True)
    from lyrics_processor import compact_storage
    compact_storage(DATA_DIR)
    share = args.share
    if args.ngrok:
        if open_ngrok(args.port or 7860):
            share = False
            args.port = args.port or 7860
        else:
            print("[網址] ngrok 沒開成功，改用 gradio.live 的臨時網址")
    build_app().launch(share=share, server_port=args.port, css=CSS, theme=THEME, head=HEAD, max_file_size="50mb",
                       allowed_paths=[os.path.abspath(DATA_DIR)], show_error=True)


def open_ngrok(port):
    """用 ngrok 開一個固定網址（免費帳號送一個固定的 xxx.ngrok-free.app / .dev，每次開都一樣）。
    NGROK_TOKEN：ngrok 帳號的 authtoken；NGROK_DOMAIN（選填）：在 ngrok 後台 Domains 看到的網域。"""
    token = os.environ.get("NGROK_TOKEN", "").strip()
    if not token:
        print("[網址] 沒有設定 NGROK_TOKEN")
        return False
    try:
        from pyngrok import conf, ngrok
    except ImportError:
        print("[網址] 沒有安裝 pyngrok")
        return False
    conf.get_default().auth_token = token
    try:
        ngrok.kill()                      # 這次 Colab 裡如果有舊的 ngrok 還在跑，先關掉
    except Exception:
        pass
    domain = os.environ.get("NGROK_DOMAIN", "").strip().replace("https://", "").strip("/")
    options = {"domain": domain} if domain else {}
    # 換執行階段（例如 GPU → CPU）後，舊的連線要等 ngrok 那邊逾時才會釋放（ERR_NGROK_334），所以等一下再試
    for attempt in range(8):
        try:
            tunnel = ngrok.connect(port, "http", **options)
            print("\n" + "=" * 52)
            print(f"  🎸 跟譜網站：{tunnel.public_url}")
            print("  （這個網址固定不變，可以加到手機主畫面）")
            print("=" * 52 + "\n", flush=True)
            return True
        except Exception as error:
            if "ERR_NGROK_334" in str(error) and attempt < 7:
                print(f"[網址] 上一次的連線還沒釋放，20 秒後再試（{attempt + 1}/7）…", flush=True)
                time.sleep(20)
                continue
            print(f"[網址] ngrok 錯誤：{error}")
            return False
    return False


if __name__ == "__main__":
    main()
