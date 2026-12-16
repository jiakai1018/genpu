"""colab_app.py — Colab 上的曲庫網頁（Gradio）：瀏覽曲庫、看譜面頁、上傳新歌。

邏輯（列表、搜尋、上傳驗證、ngrok 權杖）都是不依賴 Gradio 的純函式；
gradio 只在 build_app、launch 裡才匯入。
"""
import html
import os

from genpu.core.library import add_song, list_songs
from genpu.lyrics.lyrics_fetcher import normalise
from genpu.core.pipeline import process_song
from genpu.sheet.sheet_builder import build_sheet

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
        if token and token.strip():
            return token.strip()
    token = env.get("NGROK_TOKEN")
    if token and token.strip():
        return token.strip()
    raise RuntimeError(TOKEN_HELP)


def stop_ngrok():
    """關掉 ngrok 程序與它的所有通道；沒裝 pyngrok 或程序沒在跑就略過。
    不用 get_tunnels／connect：它們會在權杖還沒設好時就啟動程序，導致 ERR_NGROK_4018。"""
    try:
        from pyngrok import ngrok
    except ImportError:
        return
    ngrok.kill()


def start_ngrok(port, domain="", token=None):
    """先關舊通道，再把本機埠接到 ngrok，回傳 https 網址。domain 留空則由 ngrok 配隨機網址。"""
    from pyngrok import conf, ngrok
    token = token or read_ngrok_token()
    conf.get_default().auth_token = token
    try:
        ngrok.set_auth_token(token)
    except Exception as error:
        if "already set" not in str(error):
            raise
    stop_ngrok()
    host = domain.strip().removeprefix("https://").removeprefix("http://").strip("/")
    options = {"url": f"https://{host}"} if host else {}
    return ngrok.connect(port, **options).public_url


LINK_MODES = ("none", "gradio", "ngrok")
RISK_NOTE = "注意：拿到這個網址的人可以瀏覽整個曲庫、播放每首歌的音檔，也能上傳歌曲占用你的 GPU；沒設密碼就是任何人。"
_running = {"demo": None}


def build_app(data_dir, base_url_getter=lambda: ""):
    """建立 Gradio 介面：曲庫分頁（搜尋、點一首看譜面頁）與新增歌曲分頁。"""
    import gradio as gr

    headers = ["編號", "歌名", "歌手", "狀態"]

    def refresh(query):
        return library_rows(data_dir, query)

    def show(query, evt: gr.SelectData):
        rows = library_rows(data_dir, query)
        if evt.index[0] >= len(rows):
            return "<p>請重新整理曲庫後再選一次。</p>"
        return sheet_frame(rows[evt.index[0]][0], data_dir, base_url_getter())

    def submit(path, title, artist, lyrics, model_size, method, rights, progress=gr.Progress()):
        try:
            _, message = add_and_process(path, title, artist, lyrics, model_size, method, rights, data_dir, progress)
        except ValueError as error:
            return str(error), gr.update()
        return message, library_rows(data_dir)

    with gr.Blocks(title="跟譜") as demo:
        with gr.Tabs():
            with gr.Tab("曲庫"):
                query = gr.Textbox(label="搜尋歌名或歌手", placeholder="輸入關鍵字，簡體也可以")
                table = gr.Dataframe(value=library_rows(data_dir), headers=headers, interactive=False,
                                     label="點一列開啟譜面頁")
                reload_button = gr.Button("重新整理")
                viewer = gr.HTML()
            with gr.Tab("新增歌曲"):
                audio = gr.File(label="音檔（mp3／wav／m4a／flac／ogg／aac，50 MB 以下）", type="filepath")
                title = gr.Textbox(label="歌名（留空用檔名）")
                artist = gr.Textbox(label="歌手（選填，填對較容易找到歌詞）")
                lyrics = gr.Textbox(label="歌詞（選填，一行一句）", lines=6)
                model = gr.Radio(["small", "medium"], value="small", label="歌詞辨識模型")
                method = gr.Radio([("深度學習（lv-chordia）", "deep"), ("模板比對（較快、較不準）", "template")],
                                  value="deep", label="和弦方法")
                rights = gr.Checkbox(label="我有權使用這個音檔，僅供個人練習")
                send = gr.Button("送出並辨識", variant="primary")
                result = gr.Textbox(label="結果", interactive=False)
        query.change(refresh, query, table)
        reload_button.click(refresh, query, table)
        table.select(show, query, viewer)
        send.click(submit, [audio, title, artist, lyrics, model, method, rights], [result, table])
    demo.queue(default_concurrency_limit=1)
    return demo


def launch(data_dir, link_mode="none", auth=None, ngrok_domain=""):
    """啟動曲庫網頁並回傳網址。link_mode：none（只在 Colab 內）、gradio（臨時連結）、ngrok（固定網址）。"""
    from genpu.core import pipeline
    if link_mode not in LINK_MODES:
        raise ValueError(f"LINK_MODE 只能是 {'、'.join(LINK_MODES)}，收到 {link_mode!r}")
    token = read_ngrok_token() if link_mode == "ngrok" else None
    if os.path.abspath(pipeline.DATA_DIR) != os.path.abspath(data_dir):
        raise RuntimeError("辨識流程讀到的資料夾與 data_dir 不同：SONG_DATA_DIR 必須在匯入 pipeline 之前設好，請重新啟動執行階段後從步驟 2 開始")
    stop_ngrok()
    if _running["demo"] is not None:
        _running["demo"].close()
    base = {"url": ""}
    demo = build_app(data_dir, lambda: base["url"])
    _running["demo"] = demo
    _, local_url, share_url = demo.launch(share=(link_mode == "gradio"), prevent_thread_lock=True,
                                          allowed_paths=[os.path.abspath(data_dir)], auth=auth)
    if link_mode == "ngrok":
        try:
            base["url"] = start_ngrok(demo.server_port, ngrok_domain, token)
        except Exception:
            demo.close()
            _running["demo"] = None
            raise
    elif link_mode == "gradio":
        base["url"] = share_url.rstrip("/")
    url = base["url"] or local_url
    if link_mode != "none":
        print(RISK_NOTE)
    return url
