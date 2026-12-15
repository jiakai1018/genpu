"""
sheet_pdf.py — 把和弦譜輸出成靜態 PDF（純 Python，用 reportlab；不含音檔）

用途：HTML 譜面頁在手機上不一定打得開，PDF 則任何手機（雲端硬碟預覽、瀏覽器、檔案 App）都能直接看。
內容與網頁譜面一致：標題／歌手／調性／BPM、段落標題（主歌、副歌…）、
每句歌詞、和弦放在變換處的字正上方、小節線、前奏／間奏列。純檢視，沒有播放、變調、Capo。

build_song_pdf(song_id, data_dir, out_path)  從曲庫資料產生
build_pdf(data, out_path)                    直接給 sheet_builder.sheet_data 的 data 字典（測試用這個）

字型：reportlab 只吃 TrueType 輪廓，不吃 CFF 的 OpenType。
Noto Sans CJK（apt 的 fonts-noto-cjk）是 CFF，reportlab 會拒絕，所以優先找 TrueType 的中文字型
（Colab：apt 的 fonts-arphic-uming／fonts-wqy-microhei；macOS：Songti／STHeiti；Windows：微軟正黑體）。
都找不到才退到 reportlab 內建 CID 字型 MSung-Light（不嵌入字型，由閱讀器自備；手機閱讀器可能缺字，未驗證）。
"""
import os
import statistics

from chord_tools import chord_name, key_name, uses_flats

# 唯一的調色盤：黑／深灰／一個強調色（列印友善；與 sheet_tokens.css 的 ink、muted、accent 一致）
PALETTE = {
    "ink": "#111827",      # 歌詞
    "muted": "#6b7280",    # 頁尾、副標、重複帶入的和弦
    "rule": "#cbd5e1",     # 小節線、分隔線
    "accent": "#2563eb",   # 和弦、段落標題
}

PAGE_SIZE = (105 * 72 / 25.4, 187 * 72 / 25.4)    # 約 105×187 mm，手機直式比例
MARGIN = 8 * 72 / 25.4
LYRIC_SIZE = 15
CHORD_SIZE = 11.5
CHORD_FONT = "Helvetica-Bold"
HEAD_SIZE = 11
TITLE_SIZE = 20
SUB_SIZE = 11
FOOT_SIZE = 8
BAR_PAD = 4            # 小節線前後留白
CHORD_GAP = 3          # 兩個和弦之間至少空這麼多
NO_BREAK_BEFORE = set("，。！？、；：,.!?;:)）」』】》…")

# 字型候選：(路徑, TTC 子字型編號)。繁體優先
FONT_CANDIDATES = [
    ("/usr/share/fonts/truetype/arphic/uming.ttc", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 3),      # CFF，reportlab 多半會拒絕，僅碰運氣
    ("/System/Library/Fonts/Supplemental/Songti.ttc", 1),
    ("/System/Library/Fonts/STHeiti Light.ttc", 0),
    ("C:/Windows/Fonts/msjh.ttc", 0),
    ("C:/Windows/Fonts/mingliu.ttc", 0),
]
CID_FALLBACK = "MSung-Light"
FONT_NAME = "GenpuCJK"

NO_FONT_MESSAGE = (
    "找不到可用的中文字型（需要 TrueType 輪廓；Noto Sans CJK 是 CFF，reportlab 無法使用）。\n"
    "Colab 請執行：!apt-get install -y fonts-arphic-uming fonts-wqy-microhei\n"
    "（或自行指定字型：build_pdf(..., font_finder=lambda: ('/路徑/字型.ttf', 0))）"
)


class FontNotFound(RuntimeError):
    """找不到中文字型。"""


def find_cjk_font(candidates=None, allow_cid=True):
    """依序試候選字型，回傳 (路徑, 子字型編號)；都不行時退到內建 CID 字型 ('CID', 名稱)，再不行就丟 FontNotFound。"""
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    for path, index in (candidates if candidates is not None else FONT_CANDIDATES):
        if not os.path.exists(path):
            continue
        try:
            TTFont("genpu_probe", path, subfontIndex=index)
            return path, index
        except (TTFError, OSError, IndexError):
            continue
    if allow_cid:
        return "CID", CID_FALLBACK
    raise FontNotFound(NO_FONT_MESSAGE)


def register_font(found):
    """註冊字型並回傳字型名稱。found 是 find_cjk_font 的結果。"""
    from reportlab.pdfbase import pdfmetrics
    if not found:
        raise FontNotFound(NO_FONT_MESSAGE)
    path, index = found
    if path == "CID":
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont(index))
        return index
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    try:
        pdfmetrics.registerFont(TTFont(FONT_NAME, path, subfontIndex=index))
    except (TTFError, OSError) as error:
        raise FontNotFound(f"字型 {path} 無法使用：{error}\n" + NO_FONT_MESSAGE) from error
    return FONT_NAME


def estimate_bpm(beats):
    """由拍點時間估 BPM（取相鄰拍間隔的中位數）；資料不足回傳 None。"""
    gaps = [b - a for a, b in zip(beats, beats[1:]) if b > a]
    if len(gaps) < 4:
        return None
    return round(60 / statistics.median(gaps))


def chord_label(chord, flats):
    return chord_name(tuple(chord), flats) if chord else ""


def row_cells(row, flats):
    """把一列（歌詞列或間奏列）轉成統一的格子：{'c','chord','bar','soft'}（soft = 重複帶入的淡色和弦）。"""
    if row["type"] == "lyric":
        return [{"c": cell.get("c", ""), "chord": chord_label(cell.get("chord"), flats),
                 "bar": bool(cell.get("bar")), "soft": bool(cell.get("carry"))} for cell in row["cells"]]
    groups = row.get("bars") or [row.get("chords", [])]
    cells = []
    for number, group in enumerate(groups):
        for index, item in enumerate(group):
            cells.append({"c": "", "chord": chord_label(item["chord"], flats),
                          "bar": bool(row.get("bars")) and index == 0, "soft": bool(item.get("carry"))})
    return cells


def layout_lines(cells, font, width, lyric_size=LYRIC_SIZE, chord_size=CHORD_SIZE):
    """
    把格子排成多行（超過 width 就換行）。每個有和弦的格子至少和和弦一樣寬，和弦才不會疊在一起。
    換行後的新行開頭若沒有和弦，就把目前進行中的和弦用淡色帶過來，讀者才知道這行在彈什麼。
    回傳：[[{'x','c','chord','bar','soft'}, …], …]
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth
    lines, line, x, current = [], [], 0.0, ""
    for cell in cells:
        char_w = stringWidth(cell["c"], font, lyric_size) if cell["c"] else 0
        chord_w = stringWidth(cell["chord"], CHORD_FONT, chord_size) + CHORD_GAP if cell["chord"] else 0
        pad = BAR_PAD if cell["bar"] else 0
        cell_w = max(char_w, chord_w) + pad
        slack = lyric_size if cell["c"] in NO_BREAK_BEFORE else 0
        if line and x + cell_w > width + slack and cell["c"] not in NO_BREAK_BEFORE:
            lines.append(line)
            line, x = [], 0.0
            if not cell["chord"] and current and cell["c"]:
                cell = dict(cell, chord=current, soft=True)
                chord_w = stringWidth(current, CHORD_FONT, chord_size) + CHORD_GAP
                cell_w = max(char_w, chord_w) + pad
        line.append(dict(cell, x=x + pad, w=cell_w))
        x += cell_w
        if cell["chord"] and not cell["soft"]:
            current = cell["chord"]
        elif cell["chord"]:
            current = cell["chord"]
    if line:
        lines.append(line)
    return lines


def build_pdf(data, out_path, font_finder=None, page_size=PAGE_SIZE):
    """
    data：sheet_builder.sheet_data 回傳的字典（title、artist、key、rows…）。
    font_finder：不傳就用 find_cjk_font；測試可注入（回傳 (路徑, 編號) 或 None）。
    回傳 out_path。
    """
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    font = register_font((font_finder or find_cjk_font)())
    ink, muted, rule, accent = (HexColor(PALETTE[k]) for k in ("ink", "muted", "rule", "accent"))
    page_w, page_h = page_size
    width = page_w - 2 * MARGIN
    key = tuple(data["key"]) if data.get("key") else None
    flats = uses_flats(key) if key else False
    title = data.get("title") or data.get("song_id", "")
    artist = data.get("artist") or ""
    bpm = estimate_bpm(data.get("beats") or [])

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    pdf = canvas.Canvas(out_path, pagesize=page_size, pageCompression=1)
    pdf.setTitle(title)
    pdf.setAuthor(artist or "genpu")
    state = {"page": 1, "y": page_h - MARGIN}
    bottom = MARGIN + 14

    def footer():
        pdf.setFont(font, FOOT_SIZE)
        pdf.setFillColor(muted)
        short = title if stringWidth(title, font, FOOT_SIZE) < width - 40 else title[:14] + "…"
        pdf.drawString(MARGIN, MARGIN - 4, short)
        pdf.drawRightString(page_w - MARGIN, MARGIN - 4, str(state["page"]))
        pdf.setStrokeColor(rule)
        pdf.setLineWidth(0.4)
        pdf.line(MARGIN, MARGIN + 6, page_w - MARGIN, MARGIN + 6)

    def need(height):
        if state["y"] - height < bottom:
            footer()
            pdf.showPage()
            state["page"] += 1
            state["y"] = page_h - MARGIN

    pdf.setFillColor(ink)
    pdf.setFont(font, TITLE_SIZE)
    pdf.drawString(MARGIN, state["y"] - TITLE_SIZE, title[:30])
    state["y"] -= TITLE_SIZE + 6
    sub = "　".join(part for part in (artist, ("調性 " + key_name(key)) if key else "",
                                      f"BPM {bpm}" if bpm else "") if part)
    if sub:
        pdf.setFont(font, SUB_SIZE)
        pdf.setFillColor(muted)
        pdf.drawString(MARGIN, state["y"] - SUB_SIZE, sub)
        state["y"] -= SUB_SIZE + 6
    pdf.setStrokeColor(rule)
    pdf.setLineWidth(0.6)
    pdf.line(MARGIN, state["y"] - 2, page_w - MARGIN, state["y"] - 2)
    state["y"] -= 14

    for row in data.get("rows", []):
        heading = row.get("section") or (row.get("label") if row["type"] == "inst" else "")
        lines = layout_lines(row_cells(row, flats), font, width)
        if not lines:
            continue
        has_chord = lambda line: any(cell["chord"] for cell in line)
        first_height = (CHORD_SIZE + 3 if has_chord(lines[0]) else 0) + LYRIC_SIZE + 9
        if heading:
            need(HEAD_SIZE + 12 + first_height)
            state["y"] -= 6
            pdf.setFont(font, HEAD_SIZE)
            pdf.setFillColor(accent)
            pdf.drawString(MARGIN, state["y"] - HEAD_SIZE, heading)
            state["y"] -= HEAD_SIZE + 6
        for line in lines:
            chord_h = CHORD_SIZE + 3 if has_chord(line) else 0
            need(chord_h + LYRIC_SIZE + 9)
            top = state["y"]
            base = top - chord_h - LYRIC_SIZE * 0.85
            for cell in line:
                x = MARGIN + cell["x"]
                if cell["bar"]:
                    pdf.setStrokeColor(rule)
                    pdf.setLineWidth(0.8)
                    pdf.line(x - BAR_PAD / 2 - 0.5, top - chord_h - LYRIC_SIZE * 0.95, x - BAR_PAD / 2 - 0.5, top + 1)
                if cell["chord"]:
                    pdf.setFont(CHORD_FONT, CHORD_SIZE)
                    pdf.setFillColor(muted if cell["soft"] else accent)
                    pdf.drawString(x, top - CHORD_SIZE, cell["chord"])
                if cell["c"]:
                    pdf.setFont(font, LYRIC_SIZE)
                    pdf.setFillColor(ink)
                    pdf.drawString(x, base, cell["c"])
            state["y"] = top - chord_h - LYRIC_SIZE - 9
    footer()
    pdf.save()
    return out_path


def build_song_pdf(song_id, data_dir, out_path, font_finder=None):
    """從曲庫產生 PDF（先確定已跑過 pipeline.process_song）；不改動 HTML 流程。"""
    from sheet_builder import sheet_data
    data, _ = sheet_data(song_id, data_dir)
    return build_pdf(data, out_path, font_finder=font_finder)
