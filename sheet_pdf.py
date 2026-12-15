"""
sheet_pdf.py — 把和弦譜輸出成靜態 PDF（純 Python，用 reportlab；不含音檔）

用途：HTML 譜面頁在手機上不一定打得開，PDF 則任何手機（雲端硬碟預覽、瀏覽器、檔案 App）都能直接看。
內容與網頁譜面一致：標題／歌手／調性／BPM、段落標題（主歌、副歌…）、
每句歌詞、和弦放在變換處的字正上方、小節線、前奏／間奏列。純檢視，沒有播放、變調、Capo。

build_song_pdf(song_id, data_dir, out_path)  從曲庫資料產生
build_pdf(data, out_path)                    直接給 sheet_builder.sheet_data 的 data 字典（測試用這個）

字型：reportlab 只吃 TrueType 輪廓，不吃 CFF 的 OpenType。
Noto Sans CJK（apt 的 fonts-noto-cjk）是 CFF，reportlab 會拒絕，所以優先找 TrueType 的黑體
（Colab：apt 的 fonts-wqy-microhei 文泉驛微米黑；macOS：黑體-繁 STHeiti；Windows：微軟正黑體），
明體（fonts-arphic-uming）只當備案。都找不到才退到 reportlab 內建 CID 字型 MSung-Light（明體）
（不嵌入字型，由閱讀器自備；手機閱讀器可能缺字，未驗證）。
英文字母、數字、和弦名稱改用英文無襯線字型，中英混排時逐段換字型。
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
PX = PAGE_SIZE[0] / 390                          # 網頁在 390px 寬手機上的 1px 對到 PDF 的點數（≈0.76pt）
MARGIN = 14 * PX
LYRIC_SIZE = 22 * PX        # 譜面預設字級 22px → 約 16.8pt
CHORD_SIZE = LYRIC_SIZE * 0.76
HEAD_SIZE = 13 * PX * 1.1
TITLE_SIZE = 28 * PX
SUB_SIZE = 14 * PX
FOOT_SIZE = 10 * PX
BOLD_STROKE = 0.035                # 中文字型沒有粗體：用描邊模擬（字級的比例）
BAR_PAD = 4            # 小節線前後留白
CHORD_GAP = 3          # 兩個和弦之間至少空這麼多
NO_BREAK_BEFORE = set("，。！？、；：,.!?;:)）」』】》…")

# 英文字母、數字、和弦用的無襯線字型（一般＋粗體），找到就嵌入 PDF；都找不到才用 PDF 內建的 Helvetica
# （內建字型不嵌入，由閱讀器替代，有些閱讀器會把粗體畫成細體）
LATIN_CANDIDATES = [
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("matplotlib:DejaVuSans.ttf", "matplotlib:DejaVuSans-Bold.ttf"),      # Colab 一定有 matplotlib
]
LATIN_FONT = "Helvetica"          # register_latin_fonts() 找到可嵌入的字型後會改成它
LATIN_BOLD = "Helvetica-Bold"
CHORD_FONT = LATIN_BOLD

# 字型候選：(路徑, TTC 子字型編號)。黑體優先，明體只當備案
FONT_CANDIDATES = [
    ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", 0),
    ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
    ("/System/Library/Fonts/STHeiti Light.ttc", 0),
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 0),
    ("C:/Windows/Fonts/msjh.ttc", 0),
    ("/usr/share/fonts/truetype/arphic/uming.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 3),      # CFF，reportlab 多半會拒絕，僅碰運氣
    ("/System/Library/Fonts/Supplemental/Songti.ttc", 2),
    ("C:/Windows/Fonts/mingliu.ttc", 0),
]
CID_FALLBACK = "MSung-Light"     # reportlab 內建的繁體 CID 只有明體
FONT_NAME = "GenpuCJK"

NO_FONT_MESSAGE = (
    "找不到可用的中文字型（需要 TrueType 輪廓；Noto Sans CJK 是 CFF，reportlab 無法使用）。\n"
    "Colab 請執行：!apt-get install -y fonts-wqy-microhei fonts-arphic-uming\n"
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
    name = f"{FONT_NAME}-{abs(hash((path, index))) % 10**8}"
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=index))
    except (TTFError, OSError) as error:
        raise FontNotFound(f"字型 {path} 無法使用：{error}\n" + NO_FONT_MESSAGE) from error
    return name


def _latin_path(path):
    if path.startswith("matplotlib:"):
        try:
            import matplotlib
        except ImportError:
            return ""
        return os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf", path.split(":", 1)[1])
    return path


def register_latin_fonts(candidates=None):
    """找一組可嵌入的英文無襯線字型（一般＋粗體）並設成目前使用的字型；回傳 (一般, 粗體) 字型名稱。"""
    global LATIN_FONT, LATIN_BOLD, CHORD_FONT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    for regular, bold in (candidates if candidates is not None else LATIN_CANDIDATES):
        regular, bold = _latin_path(regular), _latin_path(bold)
        if not (regular and bold and os.path.exists(regular) and os.path.exists(bold)):
            continue
        try:
            pdfmetrics.registerFont(TTFont("GenpuLatin", regular))
            pdfmetrics.registerFont(TTFont("GenpuLatin-Bold", bold))
        except (TTFError, OSError):
            continue
        LATIN_FONT, LATIN_BOLD = "GenpuLatin", "GenpuLatin-Bold"
        break
    else:
        LATIN_FONT, LATIN_BOLD = "Helvetica", "Helvetica-Bold"
    CHORD_FONT = LATIN_BOLD
    return LATIN_FONT, LATIN_BOLD


def estimate_bpm(beats):
    """由拍點時間估 BPM（取相鄰拍間隔的中位數）；資料不足回傳 None。"""
    gaps = [b - a for a, b in zip(beats, beats[1:]) if b > a]
    if len(gaps) < 4:
        return None
    return round(60 / statistics.median(gaps))


def chord_label(chord, flats):
    return chord_name(tuple(chord), flats) if chord else ""


# ---------- 中英混排 ----------

def is_latin(ch):
    """Helvetica（WinAnsi 編碼）印得出來的字元就用 Helvetica，其他交給中文字型。"""
    try:
        ch.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def runs(text, font, bold=False):
    """把文字切成 [(字型, 片段, 是否要模擬粗體)]。"""
    out = []
    for ch in text:
        latin = is_latin(ch)
        face = (LATIN_BOLD if bold else LATIN_FONT) if latin else font
        fake = bold and not latin
        if out and out[-1][0] == face:
            out[-1] = (face, out[-1][1] + ch, fake)
        else:
            out.append((face, ch, fake))
    return out


def text_width(text, font, size, bold=False):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    return sum(stringWidth(part, face, size) for face, part, _ in runs(text, font, bold))


def draw_text(pdf, x, y, text, font, size, color, bold=False, alpha=1.0):
    """在 (x, 基線 y) 畫中英混排文字，回傳結束的 x。"""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    pdf.saveState()
    pdf.setFillColor(color, alpha=alpha)
    pdf.setStrokeColor(color, alpha=alpha)
    for face, part, fake in runs(text, font, bold):
        pdf.saveState()                      # 描邊模式只限這一段，不能漏到後面的字
        obj = pdf.beginText(x, y)
        obj.setFont(face, size)
        if fake:
            obj.setTextRenderMode(2)
            pdf.setLineWidth(size * BOLD_STROKE)
        obj.textOut(part)
        pdf.drawText(obj)
        pdf.restoreState()
        x += stringWidth(part, face, size)
    pdf.restoreState()
    return x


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
        char_w = text_width(cell["c"], font, lyric_size) if cell["c"] else 0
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
    register_latin_fonts()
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
        short = title if text_width(title, font, FOOT_SIZE) < width - 40 else title[:14] + "…"
        draw_text(pdf, MARGIN, MARGIN - 4, short, font, FOOT_SIZE, muted)
        mark = str(state["page"])
        draw_text(pdf, page_w - MARGIN - text_width(mark, font, FOOT_SIZE), MARGIN - 4, mark, font, FOOT_SIZE, muted)
        pdf.setStrokeColor(rule)
        pdf.setLineWidth(0.4)
        pdf.line(MARGIN, MARGIN + 6, page_w - MARGIN, MARGIN + 6)

    def need(height):
        if state["y"] - height < bottom:
            footer()
            pdf.showPage()
            state["page"] += 1
            state["y"] = page_h - MARGIN

    draw_text(pdf, MARGIN, state["y"] - TITLE_SIZE, title[:30], font, TITLE_SIZE, ink, bold=True)
    state["y"] -= TITLE_SIZE + 6
    sub = "　".join(part for part in (artist, ("調性 " + key_name(key)) if key else "",
                                      f"BPM {bpm}" if bpm else "") if part)
    if sub:
        draw_text(pdf, MARGIN, state["y"] - SUB_SIZE, sub, font, SUB_SIZE, muted)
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
            draw_text(pdf, MARGIN, state["y"] - HEAD_SIZE, heading, font, HEAD_SIZE, accent, bold=True)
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
                    draw_text(pdf, x, top - CHORD_SIZE, cell["chord"], font, CHORD_SIZE,
                              muted if cell["soft"] else accent, bold=True)
                if cell["c"]:
                    draw_text(pdf, x, base, cell["c"], font, LYRIC_SIZE, ink)
            state["y"] = top - chord_h - LYRIC_SIZE - 9
    footer()
    pdf.save()
    return out_path


def build_song_pdf(song_id, data_dir, out_path, font_finder=None):
    """從曲庫產生 PDF（先確定已跑過 pipeline.process_song）；不改動 HTML 流程。"""
    from sheet_builder import sheet_data
    data, _ = sheet_data(song_id, data_dir)
    return build_pdf(data, out_path, font_finder=font_finder)
