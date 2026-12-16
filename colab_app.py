"""colab_app.py — Colab 上的曲庫網頁（Gradio）：瀏覽曲庫、看譜面頁、上傳新歌。

邏輯（列表、搜尋、上傳驗證、ngrok 權杖）都是不依賴 Gradio 的純函式；
gradio 只在 build_app、launch 裡才匯入。
"""
import html
import os

from library import add_song, list_songs
from lyrics_fetcher import normalise
from pipeline import process_song
from sheet_builder import build_sheet

AUDIO_PREFIX = 'src="/gradio_api/file='


def library_rows(data_dir, query=""):
    """曲庫列表：每列 [編號, 歌名, 歌手, 狀態]；query 以簡繁轉換後的歌名或歌手包含比對。"""
    wanted = normalise(query)
    rows = []
    for song in list_songs(data_dir):
        if wanted and wanted not in normalise(song.get("title")) and wanted not in normalise(song.get("artist")):
            continue
        ready = os.path.exists(os.path.join(data_dir, "chords", f"{song['song_id']}.csv"))
        rows.append([song["song_id"], song.get("title", ""), song.get("artist", ""), "可用" if ready else "尚未處理"])
    return rows


def sheet_frame(song_id, data_dir, base_url=""):
    """譜面頁的 iframe；音檔網址前綴換成 base_url。這首還沒處理完時回提示文字。"""
    if not os.path.exists(os.path.join(data_dir, "chords", f"{song_id}.csv")):
        return "<p>這首歌尚未處理完成。</p>"
    with open(build_sheet(song_id, data_dir), encoding="utf-8") as f:
        page = f.read()
    page = page.replace(AUDIO_PREFIX, f'src="{base_url.rstrip("/")}/gradio_api/file=')
    return f'<iframe srcdoc="{html.escape(page, quote=True)}" style="width:100%;height:85vh;border:0"></iframe>'


def check_upload(path, title, rights):
    """檢查上傳表單，回傳要用的歌名；不合法就拋 ValueError（繁體中文訊息）。"""
    if not rights:
        raise ValueError("請先勾選「我有權使用這個音檔」")
    if not path:
        raise ValueError("請選擇音檔")
    return (title or "").strip() or os.path.splitext(os.path.basename(path))[0]


def add_and_process(path, title, artist, lyrics, model_size, method, rights, data_dir, progress=None):
    """驗證 → 加入曲庫 → 辨識。回傳 (編號, 訊息)；辨識失敗時歌仍留在曲庫，可重試。"""
    title = check_upload(path, title, rights)
    song_id = add_song(path, title, artist, data_dir)
    try:
        process_song(song_id, lyrics, model_size, method, progress)
    except Exception as error:
        return song_id, f"處理失敗：{type(error).__name__}: {error}。歌已加入曲庫，可重試。"
    return song_id, f"{song_id}《{title}》處理完成，已加入曲庫。"


TOKEN_HELP = ("找不到 ngrok 權杖。請到 Colab 左側「密鑰」（鑰匙圖示）新增名為 NGROK_TOKEN 的密鑰、"
              "貼上你自己的 authtoken，並開啟「筆記本存取」；不要把權杖寫進儲存格。")


def read_ngrok_token(secret_getter=None, env=None):
    """先讀 Colab 密鑰 NGROK_TOKEN，再讀環境變數；都沒有就報錯（訊息不含任何權杖值）。"""
    if secret_getter is None:
        try:
            from google.colab import userdata
            secret_getter = userdata.get
        except ImportError:
            secret_getter = None
    env = os.environ if env is None else env
    if secret_getter is not None:
        try:
            token = secret_getter("NGROK_TOKEN")
        except Exception:
            token = None
        if token:
            return token
    token = env.get("NGROK_TOKEN")
    if token:
        return token
    raise RuntimeError(TOKEN_HELP)


def stop_ngrok():
    """關掉所有 ngrok 通道；沒裝 pyngrok 或沒有通道就略過。"""
    try:
        from pyngrok import ngrok
    except ImportError:
        return
    for tunnel in ngrok.get_tunnels():
        ngrok.disconnect(tunnel.public_url)


def start_ngrok(port, domain="", token=None):
    """先關舊通道，再把本機埠接到 ngrok，回傳 https 網址。domain 留空則由 ngrok 配隨機網址。"""
    stop_ngrok()
    from pyngrok import ngrok
    ngrok.set_auth_token(token or read_ngrok_token())
    options = {"domain": domain} if domain else {}
    return ngrok.connect(port, **options).public_url
