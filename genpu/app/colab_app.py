"""colab_app.py — Colab 上的曲庫網頁（Gradio）：瀏覽曲庫、看譜面頁、上傳新歌。

邏輯（列表、搜尋、上傳驗證、ngrok 權杖）都是不依賴 Gradio 的純函式；
gradio 只在 build_app、launch 裡才匯入。
"""
import html
import os
import re
from urllib.parse import quote

from genpu.core.library import add_song, get_song, list_songs
from genpu.lyrics.lyrics_fetcher import normalise
from genpu.core.pipeline import process_song
from genpu.sheet.sheet_builder import build_sheet, is_fresh
from genpu.sheet.sheet_pdf import build_song_pdf

AUDIO_PREFIX = 'src="/gradio_api/file='
INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n]+')
APP_STYLE = """<style>
.genpu-card{border:1px solid var(--border-color-primary, #d1d5db);border-radius:14px;padding:16px;
background:var(--block-background-fill, #ffffff);color:var(--body-text-color, #111827) !important;margin:6px 0}
.genpu-card .genpu-title{font-size:18px;font-weight:700;margin:0 0 4px;color:var(--body-text-color, #111827) !important}
.genpu-card .genpu-sub{font-size:14px;color:var(--body-text-color-subdued, #6b7280) !important;margin:0 0 12px}
.genpu-btns{display:flex;flex-wrap:wrap;gap:10px}
.genpu-btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:10px 16px;border-radius:10px;
font-size:15px;font-weight:600;text-decoration:none !important;flex:1 1 200px;text-align:center;box-sizing:border-box}
.genpu-btn-primary{background:#2563eb !important;color:#ffffff !important;border:1px solid #2563eb}
.genpu-btn-secondary{background:rgba(37,99,235,0.16) !important;color:var(--body-text-color, #1d4ed8) !important;border:1px solid rgba(59,130,246,0.55)}
.genpu-hint{padding:14px 16px;border-radius:12px;background:var(--block-background-fill, #f3f4f6);
border:1px solid var(--border-color-primary, #d1d5db);color:var(--body-text-color, #1f2937) !important;font-size:14px;line-height:1.5}
.genpu-table td:focus,.genpu-table td:focus-within,.genpu-table .selected{outline:none !important;box-shadow:none !important}
</style>"""


def _safe_filename(text):
    """移除檔名不允許的字元並整理空白。"""
    cleaned = INVALID_FILENAME_CHARS.sub("", (text or "").strip())
    return re.sub(r"\s+", " ", cleaned).strip()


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


def library_choices(data_dir, query=""):
    """下拉選單選項：每項 (顯示文字, 編號)，手機點擊與搜尋比表格更直覺。"""
    choices = []
    for song_id, title, artist, status in library_rows(data_dir, query):
        who = f" — {artist}" if artist and artist != "未填" else ""
        choices.append((f"{song_id}｜{title}{who}（{status}）", song_id))
    return choices


def file_url(path, base_url=""):
    """把本機檔案路徑轉成 Gradio 靜態檔案網址。"""
    return f"{base_url.rstrip('/')}/gradio_api/file={quote(os.path.abspath(path), safe='/')}"


def song_pdf_path(song_id, data_dir):
    """取得（必要時產生）這首歌的手機靜態 PDF 路徑；尚未處理完回傳 None。"""
    if not song_id or not os.path.exists(os.path.join(data_dir, "chords", f"{song_id}.csv")):
        return None
    song = get_song(song_id, data_dir) or {}
    safe_title = _safe_filename(song.get("title", ""))
    filename = f"{song_id}_{safe_title}.pdf" if safe_title and safe_title != song_id else f"{song_id}.pdf"
    out_path = os.path.join(data_dir, "pdf", filename)
    if is_fresh(out_path, song_id, data_dir):
        return out_path
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    return build_song_pdf(song_id, data_dir, out_path)


def sheet_page_url(song_id, data_dir, base_url=""):
    """互動譜面頁的獨立分頁網址（手機開新分頁可避免雙層 iframe 捲動卡頓）；未處理完回傳空字串。"""
    if not song_id or not os.path.exists(os.path.join(data_dir, "chords", f"{song_id}.csv")):
        return ""
    return file_url(build_sheet(song_id, data_dir), base_url)


def song_actions_html(song_id, data_dir, base_url="", pdf_path=None):
    """選取歌曲後顯示的操作卡片：提供「全螢幕開啟互動譜」與「直接檢視 PDF 靜態譜」按鈕。"""
    if not song_id:
        return '<div class="genpu-hint">請先從上方選擇一首歌，即可全螢幕開啟互動譜或下載手機靜態 PDF 譜。</div>'
    if not os.path.exists(os.path.join(data_dir, "chords", f"{song_id}.csv")):
        return '<div class="genpu-hint">這首歌尚未處理完成。</div>'
    song = get_song(song_id, data_dir) or {"title": song_id, "artist": ""}
    title = html.escape(song.get("title") or song_id)
    artist = html.escape(song.get("artist") or "")
    subtitle = f"{html.escape(song_id)}" + (f" · {artist}" if artist and artist != "未填" else "")
    web_url = sheet_page_url(song_id, data_dir, base_url)
    pdf_file = pdf_path if pdf_path is not None else song_pdf_path(song_id, data_dir)
    buttons = []
    if web_url:
        buttons.append(
            f'<a class="genpu-btn genpu-btn-primary" href="{html.escape(web_url, quote=True)}" '
            f'target="_blank" rel="noopener">全螢幕開啟互動譜（可播放／轉調）</a>'
        )
    if pdf_file:
        pdf_url = file_url(pdf_file, base_url)
        buttons.append(
            f'<a class="genpu-btn genpu-btn-secondary" href="{html.escape(pdf_url, quote=True)}" '
            f'target="_blank" rel="noopener">直接檢視手機 PDF 靜態譜</a>'
        )
    return (
        f'<div class="genpu-card">'
        f'<div class="genpu-title">{title}</div>'
        f'<div class="genpu-sub">{subtitle}</div>'
        f'<div class="genpu-btns">{"".join(buttons)}</div>'
        f'</div>'
    )


def sheet_frame(song_id, data_dir, base_url=""):
    """譜面頁的 iframe；音檔網址前綴換成 base_url。這首還沒處理完時回提示文字。"""
    if not song_id or not os.path.exists(os.path.join(data_dir, "chords", f"{song_id}.csv")):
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
    """建立 Gradio 介面：手機友善的曲庫選歌、互動譜新分頁與 PDF 靜態譜下載，以及新增歌曲分頁。"""
    import gradio as gr

    headers = ["編號", "歌名", "歌手", "狀態"]

    def select_song(song_id):
        if not song_id:
            return (
                song_actions_html(None, data_dir, base_url_getter()),
                gr.update(value=None, visible=False),
                "",
            )
        pdf_path = None
        try:
            pdf_path = song_pdf_path(song_id, data_dir)
        except Exception:
            pdf_path = None
        card = song_actions_html(song_id, data_dir, base_url_getter(), pdf_path=pdf_path)
        pdf_btn = gr.update(value=pdf_path, visible=bool(pdf_path))
        return card, pdf_btn, ""

    def load_inline_preview(song_id):
        if not song_id:
            return "<p>請先從上方選擇一首歌。</p>"
        return sheet_frame(song_id, data_dir, base_url_getter())

    def refresh_all(query):
        return (
            gr.update(choices=library_choices(data_dir)),
            library_rows(data_dir, query),
        )

    def filter_table(query):
        return library_rows(data_dir, query)

    def pick_from_table(query, evt: gr.SelectData):
        rows = library_rows(data_dir, query)
        if evt.index[0] >= len(rows):
            return gr.update(), "<div class='genpu-hint'>請重新整理曲庫後再選一次。</div>", gr.update(value=None, visible=False), ""
        song_id = rows[evt.index[0]][0]
        card, pdf_btn, cleared_viewer = select_song(song_id)
        return gr.update(value=song_id), card, pdf_btn, cleared_viewer

    def submit(path, title, artist, lyrics, model_size, method, rights, progress=gr.Progress()):
        try:
            song_id, message = add_and_process(path, title, artist, lyrics, model_size, method, rights, data_dir, progress)
        except ValueError as error:
            return str(error), gr.update(), gr.update(), "", gr.update(value=None, visible=False)
        pdf_path = None
        try:
            pdf_path = song_pdf_path(song_id, data_dir)
        except Exception:
            pdf_path = None
        card = song_actions_html(song_id, data_dir, base_url_getter(), pdf_path=pdf_path) if pdf_path else ""
        return (
            message,
            gr.update(choices=library_choices(data_dir), value=song_id),
            library_rows(data_dir),
            card,
            gr.update(value=pdf_path, visible=bool(pdf_path)),
        )

    with gr.Blocks(title="跟譜") as demo:
        gr.HTML(APP_STYLE)
        with gr.Tabs():
            with gr.Tab("曲庫"):
                with gr.Row():
                    song_picker = gr.Dropdown(
                        choices=library_choices(data_dir),
                        value=None,
                        label="選擇歌曲（點一下選歌，或直接輸入歌名／歌手搜尋）",
                        filterable=True,
                        scale=4,
                    )
                    reload_button = gr.Button("重新整理曲庫", scale=1)
                actions = gr.HTML(value=song_actions_html(None, data_dir))
                pdf_download = gr.DownloadButton("下載手機靜態 PDF 譜", variant="primary", visible=False)
                with gr.Accordion("在頁內預覽互動譜（電腦推薦；手機建議按上方「全螢幕開啟互動譜」）", open=False):
                    preview_button = gr.Button("載入頁內互動譜預覽")
                    viewer = gr.HTML()
                with gr.Accordion("完整曲庫清單（點一列也可選歌）", open=False):
                    query = gr.Textbox(label="篩選歌名或歌手", placeholder="輸入關鍵字，簡體也可以")
                    table = gr.Dataframe(
                        value=library_rows(data_dir),
                        headers=headers,
                        interactive=False,
                        elem_classes=["genpu-table"],
                        label="點一列選取歌曲",
                    )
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
                result = gr.Textbox(label="處理結果", interactive=False)
                new_actions = gr.HTML()
                new_pdf_download = gr.DownloadButton("下載這首歌的手機 PDF 靜態譜", variant="primary", visible=False)

        song_picker.change(select_song, song_picker, [actions, pdf_download, viewer])
        preview_button.click(load_inline_preview, song_picker, viewer)
        reload_button.click(refresh_all, query, [song_picker, table])
        query.change(filter_table, query, table)
        table.select(pick_from_table, query, [song_picker, actions, pdf_download, viewer])
        send.click(
            submit,
            [audio, title, artist, lyrics, model, method, rights],
            [result, song_picker, table, new_actions, new_pdf_download],
        )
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
