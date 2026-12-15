"""
sheet_pdf.py — 把和弦譜輸出成靜態 PDF（純 Python，用 reportlab；不含音檔）

用途：HTML 譜面頁在手機上不一定打得開，PDF 則任何手機（雲端硬碟預覽、瀏覽器、檔案 App）都能直接看。
外觀照著 sheet_template.html 在手機寬度（390px）的樣子：黑體、歌詞大字、和弦粗體藍色在變換處的字正上方、
和弦前的淡灰「|」小節線、段落標題（小字灰色＋右側細線，副歌用藍色並在左側加淡藍直條）、
前奏／間奏列（圓角標籤＋一格一格的小節）。純檢視，沒有播放、變調、Capo。

build_song_pdf(song_id, data_dir, out_path)  從曲庫資料產生
build_pdf(data, out_path)                    直接給 sheet_builder.sheet_data 的 data 字典（測試用這個）

字型：reportlab 只吃 TrueType 輪廓，不吃 CFF 的 OpenType。
Noto Sans CJK（apt 的 fonts-noto-cjk）是 CFF，reportlab 會拒絕，所以優先找 TrueType 的黑體
（Colab：apt 的 fonts-wqy-microhei 文泉驛微米黑；macOS：黑體-繁 STHeiti；Windows：微軟正黑體），
明體（fonts-arphic-uming）只當備案。都找不到才退到 reportlab 內建 CID 字型 MSung-Light（明體）
（不嵌入字型，由閱讀器自備；手機閱讀器可能缺字，未驗證）。
英文字母、數字、和弦名稱改用英文無襯線字型（Liberation Sans／Arial／DejaVu Sans，嵌入 PDF；都沒有才用 Helvetica），
中英混排時逐段換字型，「C major」「BPM 129」這類字才不會被中文字型撐開成怪間距。
"""
import os
import statistics

from chord_tools import chord_name, uses_flats

# 唯一的調色盤：取自 sheet_tokens.css 的淺色主題（列印友善）
PALETTE = {
    "ink": "#111827",          # 歌詞、標題
    "muted": "#6b7280",        # 歌手、段落標題、前奏標籤文字
    "faint": "#9ca3af",        # 頁尾
    "line": "#e5e7eb",         # 段落標題右側細線、標籤外框
    "soft": "#f9fafb",         # 前奏／間奏標籤底色
    "rule": "#cbd5e1",         # 小節線
    "accent": "#2563eb",       # 和弦
    "accent_ink": "#1d4ed8",   # 副歌段落標題
    "accent_line": "#bfdbfe",  # 副歌左側直條
}

PAGE_SIZE = (105 * 72 / 25.4, 187 * 72 / 25.4)    # 約 105×187 mm，手機直式比例
PX = PAGE_SIZE[0] / 390                          # 網頁在 390px 寬手機上的 1px 對到 PDF 的點數（≈0.76pt）

MARGIN = 14 * PX            # 左右邊界（網頁窄螢幕的 main 左右留白）
MARGIN_TOP = 22 * PX
MARGIN_BOTTOM = 26 * PX     # 含頁尾
ROW_INDENT = 12 * PX        # 每列（.row）左右內距
LYRIC_SIZE = 22 * PX        # 譜面預設字級 22px → 約 16.8pt
CHORD_SIZE = LYRIC_SIZE * 0.76
INST_CHORD_SIZE = LYRIC_SIZE * 0.85
LABEL_SIZE = LYRIC_SIZE * 0.68
TITLE_SIZE = 28 * PX
ARTIST_SIZE = 17 * PX
FACT_SIZE = 14 * PX
HEAD_SIZE = 13 * PX
FOOT_SIZE = 10 * PX

CHORD_BAND = CHORD_SIZE * 1.3      # 和弦那一行的高度（.ch line-height 1.3em）
LYRIC_BAND = LYRIC_SIZE * 1.5      # 歌詞那一行的高度（.tx line-height 1.5em）
ROW_PAD_TOP = 6 * PX
ROW_PAD_BOTTOM = 8 * PX
HEAD_GAP_TOP = 26 * PX
HEAD_GAP_BOTTOM = 6 * PX
TRACKING = 0.05                    # 歌詞字距 .05em
MIN_CELL = 0.6                     # 每格至少 .6em
CHORD_GAP = 6 * PX                 # 同一行兩個和弦之間至少空這麼多（網頁 spaceChords 的 6px）
BAR_W = CHORD_SIZE * 0.45          # 「|」小節線加右側空隙的寬度
BOLD_STROKE = 0.035                # 中文字型沒有粗體：用描邊模擬（字級的比例）
CARRY_ALPHA = 0.45                 # 重複帶入的和弦（.ch.carry opacity .45）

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

NO_BREAK_BEFORE = set("，。！？、；：,.!?;:)）」』】》…")
BREAK_AFTER = NO_BREAK_BEFORE | set(" 　")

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


def key_label(key, flats):
    """調性照網頁的寫法：大調 C、小調 Am。"""
    if not key:
        return ""
    root = key[0]
    return chord_name((root, "min" if key[1] == "minor" else "maj", root), flats)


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


def wrap_text(text, font, size, width, bold=False):
    """標題這類單純文字依寬度斷行（中文逐字、英文盡量不拆字）。"""
    lines, line = [], ""
    for ch in text:
        if line and text_width(line + ch, font, size, bold) > width:
            cut = line.rfind(" ") if ch != " " and is_latin(ch) and " " in line else -1
            if cut > 0:
                lines.append(line[:cut])
                line = line[cut + 1:] + ch
            else:
                lines.append(line)
                line = ch.lstrip()
        else:
            line += ch
    if line:
        lines.append(line)
    return lines or [""]


# ---------- 版面 ----------

def row_cells(row, flats):
    """把一列（歌詞列或間奏列）轉成統一的格子：{'c','chord','bar','soft'}（soft = 重複帶入的淡色和弦）。"""
    if row["type"] == "lyric":
        return [{"c": cell.get("c", ""), "chord": chord_label(cell.get("chord"), flats),
                 "bar": bool(cell.get("bar")), "soft": bool(cell.get("carry"))} for cell in row["cells"]]
    groups = row.get("bars") or [row.get("chords", [])]
    cells = []
    for group in groups:
        for index, item in enumerate(group):
            cells.append({"c": "", "chord": chord_label(item["chord"], flats),
                          "bar": bool(row.get("bars")) and index == 0, "soft": bool(item.get("carry"))})
    return cells


def cell_width(cell, font, lyric_size):
    """一格歌詞字的寬度：中文字寬＋.05em 字距、至少 .6em；英文字母照原本字寬（單字才不會被拆散）；空格子（只有和弦）佔 1em。"""
    c = cell["c"]
    if not c:
        return lyric_size
    if c.strip() and all(is_latin(ch) for ch in c):
        return text_width(c, font, lyric_size) + 0.01 * lyric_size
    return max(text_width(c, font, lyric_size) + TRACKING * lyric_size, MIN_CELL * lyric_size)


def label_width(cell, chord_size):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    width = BAR_W * chord_size / CHORD_SIZE if cell["bar"] else 0
    if cell["chord"]:
        width += stringWidth(cell["chord"], CHORD_FONT, chord_size)
    return width


def layout_lines(cells, font, width, lyric_size=LYRIC_SIZE, chord_size=CHORD_SIZE):
    """
    把一列歌詞格子排成多行，做法和網頁一樣：
    - 和弦標在它那個字的左上角，可以往右蓋過後面沒有和弦的字（字不會被撐開）；
      只有下一個和弦會撞到時，才在下一個和弦的字前面補空隙（網頁的 spaceChords）。
    - 太長要換行時，優先在小節線前換，其次在標點後換，最後才逐字換；標點不放行首。
    - 換行後的新行開頭若沒有和弦，就把目前進行中的和弦用淡色帶過來，讀者才知道這行在彈什麼。
    回傳：[[{'x','w','c','chord','bar','soft'}, …], …]（x 是字的位置，和弦也從 x 開始）
    """
    lines, start, n = [], 0, len(cells)
    chord_scale = chord_size / CHORD_SIZE
    while start < n:
        line_cells = [dict(cell) for cell in cells[start:]]
        first = line_cells[0]
        if lines and not first["chord"]:
            current = next((c["chord"] for c in reversed(cells[:start]) if c["chord"]), "")
            if current:
                first.update(chord=current, soft=True)
        placed, x, label_end, overflow = [], 0.0, None, None
        for offset, cell in enumerate(line_cells):
            w = cell_width(cell, font, lyric_size)
            lw = label_width(cell, chord_size)
            if lw and label_end is not None and x < label_end + CHORD_GAP * chord_scale:
                x = label_end + CHORD_GAP * chord_scale
            end = max(x + w, x + lw)
            hang = cell["c"] in NO_BREAK_BEFORE and not lw and x + w <= width + 0.6 * lyric_size
            if offset and end > width and not hang:
                overflow = offset
                break
            placed.append(dict(cell, x=x, w=w))
            if lw:
                label_end = x + lw
            x += w
        if overflow is None:
            lines.append(placed)
            break
        cut = choose_break(placed, overflow, width, line_cells[overflow]["c"])
        lines.append(placed[:cut])
        start += cut
    return lines


def choose_break(placed, overflow, width, next_c=""):
    """從已排好的格子裡挑換行點（回傳新行從第幾格開始）。"""
    floor = 0.45 * width
    for test in (lambda i: placed[i]["bar"],
                 lambda i: placed[i - 1]["c"] in BREAK_AFTER and placed[i]["c"] not in NO_BREAK_BEFORE):
        for i in range(len(placed) - 1, 0, -1):
            if placed[i]["x"] >= floor and test(i):
                return i
    cut = overflow
    if next_c in NO_BREAK_BEFORE and cut > 1:
        cut -= 1                                  # 標點不放行首：連同前一個字一起換到下一行
    return cut


def inst_measures(row, flats):
    """間奏列 → 小節清單 [[(和弦名稱, 是否淡色), …], …]；沒有小節資訊時整列算一組。"""
    groups = row.get("bars") or [[item] for item in row.get("chords", [])]     # 沒有小節資訊：每個和弦自成一組，換行才有地方斷
    return [[(chord_label(item["chord"], flats), bool(item.get("carry"))) for item in group] for group in groups]


def layout_inst(label, measures, font, width, has_bars):
    """
    前奏／間奏列：圓角標籤＋一格一格的小節（每小節左側一條直線，最後補一條收尾線）。
    回傳多行，每行是 [('label'|'bar'|'chord'|'end', x, 附加資料)]。
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth
    pad = 0.5 * INST_CHORD_SIZE
    label_w = text_width(label, font, LABEL_SIZE) + 20 * PX
    lines, line, x = [], [("label", 0.0, label)], label_w + 6 * PX + 4 * PX
    for measure in measures:
        chords = [(name, soft, stringWidth(name, CHORD_FONT, INST_CHORD_SIZE) + 2 * pad) for name, soft in measure if name]
        if not chords:
            continue
        lead = 0.2 * INST_CHORD_SIZE if has_bars else 0
        need = lead + sum(w for _, _, w in chords)
        if x + need > width and len(line) > 1:
            if has_bars:
                line.append(("end", x, None))
            lines.append(line)
            line, x = [], 0.0
        if has_bars:
            line.append(("bar", x, None))
        x += lead
        for name, soft, w in chords:
            line.append(("chord", x + pad, (name, soft)))
            x += w
        x += 0.1 * INST_CHORD_SIZE
    if has_bars and len(line) > 1:
        line.append(("end", x, None))
    lines.append(line)
    return lines


def build_pdf(data, out_path, font_finder=None, page_size=PAGE_SIZE):
    """
    data：sheet_builder.sheet_data 回傳的字典（title、artist、key、rows…）。
    font_finder：不傳就用 find_cjk_font；測試可注入（回傳 (路徑, 編號) 或 None）。
    回傳 out_path。
    """
    from reportlab.lib.colors import HexColor
    from reportlab.pdfgen import canvas

    font = register_font((font_finder or find_cjk_font)())
    register_latin_fonts()
    color = {name: HexColor(value) for name, value in PALETTE.items()}
    page_w, page_h = page_size
    width = page_w - 2 * MARGIN
    inner = width - 2 * ROW_INDENT
    key = tuple(data["key"]) if data.get("key") else None
    flats = uses_flats(key) if key else False
    title = data.get("title") or data.get("song_id", "")
    artist = data.get("artist") or ""
    bpm = estimate_bpm(data.get("beats") or [])

    # 1. 排版：每個區塊是 (高度, 畫法(pdf, 上緣 y), 是否要跟下一塊同頁)
    blocks = []

    title_lines = wrap_text(title, font, TITLE_SIZE, width, bold=True)

    def draw_header(pdf, top):
        y = top
        for text in title_lines:
            y -= TITLE_SIZE * 1.15
            draw_text(pdf, MARGIN, y + TITLE_SIZE * 0.22, text, font, TITLE_SIZE, color["ink"], bold=True)
        if artist:
            y -= 6 * PX + ARTIST_SIZE * 1.3
            draw_text(pdf, MARGIN, y + ARTIST_SIZE * 0.3, artist, font, ARTIST_SIZE, color["muted"])
        if facts:
            y -= 12 * PX + FACT_SIZE * 1.4
            x = MARGIN
            for label, value, after in facts:
                if label:
                    x = draw_text(pdf, x, y + FACT_SIZE * 0.3, label + " ", font, FACT_SIZE, color["muted"])
                x = draw_text(pdf, x, y + FACT_SIZE * 0.3, value, font, FACT_SIZE, color["ink"], bold=True)
                if after:
                    x = draw_text(pdf, x, y + FACT_SIZE * 0.3, " " + after, font, FACT_SIZE, color["muted"])
                x += 16 * PX

    facts = []
    if key:
        facts.append(("原調", key_label(key, flats), ""))
    if bpm:
        facts.append(("", str(bpm), "BPM"))
    names = {chord_label(item["chord"], flats) for item in data.get("timeline") or [] if item.get("chord")}
    if names:
        facts.append(("", str(len(names)), "種和弦"))
    header_h = len(title_lines) * TITLE_SIZE * 1.15 + (6 * PX + ARTIST_SIZE * 1.3 if artist else 0) \
        + (12 * PX + FACT_SIZE * 1.4 if facts else 0) + 16 * PX
    blocks.append((header_h, draw_header, False))

    def head_block(text, chorus):
        def draw(pdf, top):
            base = top - HEAD_GAP_TOP - HEAD_SIZE * 0.95
            end = draw_spaced(pdf, MARGIN, base, text, HEAD_SIZE, color["accent_ink" if chorus else "muted"])
            pdf.setStrokeColor(color["line"])
            pdf.setLineWidth(0.75 * PX * 1.2)
            pdf.line(end + 10 * PX, base + HEAD_SIZE * 0.33, MARGIN + width, base + HEAD_SIZE * 0.33)
        return (HEAD_GAP_TOP + HEAD_SIZE * 1.25 + HEAD_GAP_BOTTOM, draw, True)

    def draw_spaced(pdf, x, base, text, size, fill):
        for ch in text:
            x = draw_text(pdf, x, base, ch, font, size, fill, bold=True) + 0.06 * size
        return x

    def stripe(pdf, top, height, first, last):
        y0 = top - height + (10 * PX if last else 0)
        y1 = top - (10 * PX if first else 0)
        pdf.setFillColor(color["accent_line"])
        pdf.roundRect(MARGIN, y0, 2 * PX * 1.2, y1 - y0, 1 * PX, stroke=0, fill=1)

    def lyric_block(line, first, last, chorus):
        height = (ROW_PAD_TOP if first else 0) + CHORD_BAND + LYRIC_BAND + (ROW_PAD_BOTTOM if last else 0)

        def draw(pdf, top):
            if chorus:
                stripe(pdf, top, height, first, last)
            band = top - (ROW_PAD_TOP if first else 0)
            chord_base = band - CHORD_SIZE * 0.98
            lyric_base = band - CHORD_BAND - (LYRIC_BAND - LYRIC_SIZE) / 2 - LYRIC_SIZE * 0.86
            left = MARGIN + ROW_INDENT
            for cell in line:
                x = left + cell["x"]
                if cell["bar"]:
                    pdf.setStrokeColor(color["rule"])
                    pdf.setLineWidth(0.9)
                    bx = x + 0.6
                    pdf.line(bx, chord_base - CHORD_SIZE * 0.2, bx, chord_base + CHORD_SIZE * 0.85)
                if cell["chord"]:
                    cx = x + (BAR_W if cell["bar"] else 0)
                    draw_text(pdf, cx, chord_base, cell["chord"], font, CHORD_SIZE, color["accent"], bold=True,
                              alpha=CARRY_ALPHA if cell["soft"] else 1.0)
                if cell["c"]:
                    draw_text(pdf, x, lyric_base, cell["c"], font, LYRIC_SIZE, color["ink"])
        return (height, draw, False)

    def inst_block(items, first, last):
        line_h = INST_CHORD_SIZE * 1.9
        height = (ROW_PAD_TOP if first else 0) + line_h + (ROW_PAD_BOTTOM if last else 0)

        def draw(pdf, top):
            mid = top - (ROW_PAD_TOP if first else 0) - line_h / 2
            left = MARGIN + ROW_INDENT
            for kind, x, extra in items:
                x += left
                if kind == "label":
                    w = text_width(extra, font, LABEL_SIZE) + 20 * PX
                    h = LABEL_SIZE * 1.55
                    pdf.setFillColor(color["soft"])
                    pdf.setStrokeColor(color["line"])
                    pdf.setLineWidth(0.8)
                    pdf.roundRect(x, mid - h / 2, w, h, h / 2, stroke=1, fill=1)
                    draw_text(pdf, x + 10 * PX, mid - LABEL_SIZE * 0.36, extra, font, LABEL_SIZE, color["muted"])
                elif kind in ("bar", "end"):
                    pdf.setStrokeColor(color["rule"])
                    pdf.setLineWidth(1.5 * PX * 1.3)
                    pdf.line(x, mid - INST_CHORD_SIZE * 0.7, x, mid + INST_CHORD_SIZE * 0.7)
                else:
                    name, soft = extra
                    draw_text(pdf, x, mid - INST_CHORD_SIZE * 0.36, name, font, INST_CHORD_SIZE, color["accent"],
                              bold=True, alpha=CARRY_ALPHA if soft else 1.0)
        return (height, draw, False)

    for row in data.get("rows", []):
        chorus = row.get("kind") == "chorus"
        if row.get("section"):
            blocks.append(head_block(row["section"], chorus))
        if row["type"] == "inst":
            measures = inst_measures(row, flats)
            lines = layout_inst(row.get("label") or "間奏", measures, font, inner, bool(row.get("bars")))
            for i, items in enumerate(lines):
                blocks.append(inst_block(items, i == 0, i == len(lines) - 1))
            continue
        lines = layout_lines(row_cells(row, flats), font, inner)
        for i, line in enumerate(lines):
            blocks.append(lyric_block(line, i == 0, i == len(lines) - 1, chorus))

    # 2. 分頁：段落標題不落單在頁尾
    pages, page, y = [], [], page_h - MARGIN_TOP
    bottom = MARGIN_BOTTOM
    for index, (height, draw, keep) in enumerate(blocks):
        need = height + (blocks[index + 1][0] if keep and index + 1 < len(blocks) else 0)
        if page and y - need < bottom:
            pages.append(page)
            page, y = [], page_h - MARGIN_TOP
        if keep and not page:
            y += HEAD_GAP_TOP * 0.7          # 段落標題在頁首時不用留那麼多上方空白
        page.append((y, draw))
        y -= height
    if page:
        pages.append(page)

    # 3. 畫
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    pdf = canvas.Canvas(out_path, pagesize=page_size, pageCompression=1)
    pdf.setTitle(title)
    pdf.setAuthor(artist or "genpu")
    total = len(pages)
    short = title if text_width(title, font, FOOT_SIZE) < width - 50 else title[:14] + "…"
    for number, page in enumerate(pages, 1):
        for top, draw in page:
            draw(pdf, top)
        base = MARGIN_BOTTOM * 0.42
        draw_text(pdf, MARGIN, base, short, font, FOOT_SIZE, color["faint"])
        mark = f"{number} / {total}"
        draw_text(pdf, page_w - MARGIN - text_width(mark, font, FOOT_SIZE), base, mark, font, FOOT_SIZE, color["faint"])
        pdf.showPage()
    pdf.save()
    return out_path


def build_song_pdf(song_id, data_dir, out_path, font_finder=None):
    """從曲庫產生 PDF（先確定已跑過 pipeline.process_song）；不改動 HTML 流程。"""
    from sheet_builder import sheet_data
    data, _ = sheet_data(song_id, data_dir)
    return build_pdf(data, out_path, font_finder=font_finder)
