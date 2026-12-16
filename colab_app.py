"""colab_app.py — Colab 上的曲庫網頁（Gradio）：瀏覽曲庫、看譜面頁、上傳新歌。

邏輯（列表、搜尋、上傳驗證、ngrok 權杖）都是不依賴 Gradio 的純函式；
gradio 只在 build_app、launch 裡才匯入。
"""
import html
import os

from library import list_songs
from lyrics_fetcher import normalise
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
