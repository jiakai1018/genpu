"""
sheet_pdf.py — 把和弦譜輸出成靜態 PDF（純 Python，用 reportlab；不含音檔）

用途：HTML 譜面頁在手機上不一定打得開，PDF 則任何手機（雲端硬碟預覽、瀏覽器、檔案 App）都能直接看。
外觀照著 sheet_template.html 在手機寬度（390px）的樣子：黑體、歌詞大字、和弦粗體藍色在變換處的字正上方、
和弦前的淡灰「|」小節線、段落標題（小字灰色＋右側細線，副歌用藍色並在左側加淡藍直條）、
前奏／間奏列（圓角標籤＋一格一格的小節）。純檢視，沒有播放、變調、Capo。
為了不讓一首歌印成很多頁：字級比網頁小一點（歌詞約 13.7pt、和弦約 10.7pt），
和弦相同的重複段落（主歌 2、副歌 2…）只印一次：歌詞不同就把各段歌詞疊在同一組和弦下（左側標 1、2），
歌詞也相同就標「×2」；原本的位置留一行提示（見 merge_repeats）。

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
import difflib
import os
import re
import statistics

from genpu.chords.chord_tools import chord_name, uses_flats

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
MARGIN_TOP = 14 * PX
MARGIN_BOTTOM = 20 * PX     # 含頁尾
ROW_INDENT = 12 * PX        # 每列左側內距（合併段落時放「1」「2」標記）
LYRIC_SIZE = 18 * PX        # 歌詞 ≈ 13.7pt（網頁 22px 在 PDF 太佔頁數，縮成 18px）
CHORD_SIZE = LYRIC_SIZE * 0.78        # 和弦 ≈ 10.7pt 粗體
INST_CHORD_SIZE = LYRIC_SIZE * 0.85
LABEL_SIZE = LYRIC_SIZE * 0.72
TITLE_SIZE = 24 * PX
ARTIST_SIZE = 15 * PX
FACT_SIZE = 13 * PX
HEAD_SIZE = 12.5 * PX
FOOT_SIZE = 10 * PX
MARK_SIZE = 10 * PX                   # 合併段落左側的段次標記

CHORD_BAND = CHORD_SIZE * 1.2      # 和弦那一行的高度
LYRIC_BAND = LYRIC_SIZE * 1.4      # 歌詞那一行的高度
ROW_PAD_TOP = 2 * PX
ROW_PAD_BOTTOM = 4 * PX
HEAD_GAP_TOP = 10 * PX
HEAD_GAP_BOTTOM = 3 * PX
DOT = "\u00b7"                     # 段次之間的間隔號「·」（中文字型多半沒有「・」）
REPEAT_SIMILARITY = 0.85
SHORT_LINE = 7                     # 不超過這麼多字的短句，同一段裡相鄰的可以併成一行
JOIN_GAP = 1.5                     # 併在同一行的兩句之間空 1.5 個字           # 每一句的和弦（含小節線）相似度都 ≥ 這個值，才算同一段的重複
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
    if cell.get("gap"):
        return cell["gap"] * lyric_size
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


def short_line(cells):
    return 0 < sum(1 for cell in cells if cell["c"].strip()) <= SHORT_LINE


def pack_lines(cell_lists, font, width, lyric_size=LYRIC_SIZE, chord_size=CHORD_SIZE):
    """
    同一段裡相鄰的短句（≤ SHORT_LINE 字）併成一行，中間空 JOIN_GAP 個字；
    每句保留自己的和弦位置與小節線，和弦太擠時沿用 layout_lines 的補空隙規則，排得進一行才併。
    cell_lists 裡的 None 代表這句不能併（例如合併段落裡疊了好幾行歌詞的句子）。回傳 [格子串 或 None, …]。
    """
    out = []
    for cells in cell_lists:
        last = out[-1] if out else None
        if cells is not None and last is not None and short_line(cells) and last.get("short"):
            joined = last["cells"] + [{"c": "", "chord": "", "bar": False, "soft": False, "gap": JOIN_GAP}] + cells
            if len(layout_lines(joined, font, width, lyric_size, chord_size)) == 1:
                last["cells"] = joined
                continue
        out.append({"cells": cells, "short": cells is not None and short_line(cells)})
    return [item["cells"] for item in out]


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


# ---------- 重複段落合併 ----------

def group_rows(rows):
    """把 rows 分成段落：間奏列各自一組；歌詞列從有 section 的那列開始，到下一個 section 或間奏為止。"""
    groups = []
    for row in rows:
        if row["type"] == "inst":
            groups.append({"type": "inst", "row": row})
            continue
        if row.get("section") or not groups or groups[-1]["type"] != "lyric":
            groups.append({"type": "lyric", "label": row.get("section") or "", "kind": row.get("kind", ""), "rows": []})
        groups[-1]["rows"].append(row)
    return groups


def chord_tokens(row, flats, loose=False):
    """
    一句的和弦進行（含小節線），用來比對兩段是不是同一套和弦。
    行首淡色帶入的和弦（不是小節開頭）不算。loose=True 時只比根音（C/E 當 C、D7 當 D）。
    """
    tokens = []
    for cell in row["cells"]:
        chord, bar = cell.get("chord"), bool(cell.get("bar"))
        if (cell.get("carry") and not bar) or not (chord or bar):
            continue
        name = ""
        if chord:
            name = chord_name((chord[0], "maj", chord[0]), flats) if loose else chord_label(chord, flats)
        tokens.append(("|" if bar else "") + name)
    return tokens


def line_text(row):
    return "".join(cell.get("c", "") for cell in row["cells"]).strip()


def same_chords(a, b, flats, tolerance=REPEAT_SIMILARITY, loose=False):
    """兩段句數相同，且每一句的和弦進行相似度都 ≥ tolerance → 視為同一段的重複（loose：只比根音）。"""
    if len(a["rows"]) != len(b["rows"]):
        return False
    for x, y in zip(a["rows"], b["rows"]):
        ta, tb = chord_tokens(x, flats, loose), chord_tokens(y, flats, loose)
        if (ta or tb) and difflib.SequenceMatcher(None, ta, tb, autojunk=False).ratio() < tolerance:
            return False
    return True


def split_label(label):
    """「主歌 2」→（「主歌」, 「2」）；沒有編號的標籤不合併。"""
    match = re.fullmatch(r"(.+?)\s*(\d+)", label or "")
    return (match.group(1), match.group(2)) if match else (None, None)


def merge_repeats(groups, flats):
    """
    把和弦相同的重複段落併到第一次出現的地方（看內容，不看標籤：段落偵測常把整首都標成「橋段 N」）：
    - 句數相同、每句和弦相似度 ≥ 0.85 就算重複；先比完整和弦，比不上再只比根音（C/E 與 C、D7 與 D 視為相同），
      印出來的和弦一律用第一次出現的那段；
    - 和弦只印一次，每次重複的歌詞疊在同一組和弦下（左側標段次「1」「3」），同一句歌詞相同的只印一行；
    - 歌詞也完全一樣的就不重印，標籤寫「副歌 ×2」；
    - 原本重複出現的位置留一行「橋段 3 → 和弦同「橋段 1·3」，唱標 3 的歌詞」，照著唱的順序看也不會迷路。
    回傳新的段落清單：歌詞段落多了 'tracks'（[{'numbers', 'rows'}]）與 'numbers'；重複處變成 {'type': 'ref'}。
    """
    out, masters = [], []
    for group in groups:
        if group["type"] != "lyric":
            out.append(group)
            continue
        part, number = split_label(group["label"])
        occurrence = (part, number, group["label"])
        master = None
        if group["label"]:
            for loose in (False, True):
                for same_part in (True, False):
                    master = next((m for m in masters if (m["part"] == part or not same_part)
                                   and same_chords(m, group, flats, loose=loose)), None)
                    if master:
                        break
                if master:
                    break
        if master is None:
            group = dict(group, part=part, occurrences=[occurrence],
                         tracks=[{"occurrences": [occurrence], "rows": group["rows"]}])
            if group["label"]:
                masters.append(group)
            out.append(group)
            continue
        master["occurrences"].append(occurrence)
        texts = [line_text(row) for row in group["rows"]]
        track = next((t for t in master["tracks"] if [line_text(row) for row in t["rows"]] == texts), None)
        if track:
            track["occurrences"].append(occurrence)
        else:
            master["tracks"].append({"occurrences": [occurrence], "rows": group["rows"]})
        out.append({"type": "ref", "label": group["label"], "kind": group["kind"], "master": master,
                    "occurrence": occurrence})

    def mark(master, occurrence):
        part, number, label = occurrence
        if not (part and number):
            return label
        one_part = len({o[0] for o in master["occurrences"]}) == 1
        return number if one_part else part[0] + number

    for group in out:
        if group["type"] == "ref":
            group["name"] = mark(group["master"], group["occurrence"])
        if group["type"] != "lyric" or "occurrences" not in group:
            continue
        for track in group["tracks"]:
            track["numbers"] = [mark(group, o) for o in track["occurrences"]]
        group["numbers"] = [mark(group, o) for o in group["occurrences"]]
        if len(group["occurrences"]) < 2:
            continue
        by_part = {}
        for part, number, label in group["occurrences"]:
            by_part.setdefault(part or label, []).append(number)
        if len(group["tracks"]) == 1 and len(by_part) == 1:
            group["label"] = f"{next(iter(by_part))} ×{len(group['occurrences'])}"
        else:
            group["label"] = "／".join(f"{part} {DOT.join(n for n in numbers if n)}".strip()
                                      for part, numbers in by_part.items())
    return out


def line_tracks(tracks, index):
    """第 index 句：歌詞相同的段次併成一行，回傳 [(標記, 那一列), …]；全部段次都一樣時標記留空。"""
    merged = []
    for track in tracks:
        row = track["rows"][index]
        same = next((m for m in merged if line_text(m[1]) == line_text(row)), None)
        if same:
            same[0].extend(track["numbers"])
        else:
            merged.append((list(track["numbers"]), row))
    if len(merged) == 1:
        return [("", merged[0][1])]
    return [(DOT.join(numbers), row) for numbers, row in merged]


def segments(cells):
    """一句切成「和弦段」：每個和弦（或小節線）開始一段，段裡是它底下的字。"""
    segs = []
    for cell in cells:
        if not segs or cell["chord"] or cell["bar"]:
            segs.append({"chord": cell["chord"], "bar": cell["bar"], "soft": cell["soft"], "cells": []})
        segs[-1]["cells"].append(cell)
    return segs


def layout_merged(tracks, font, width, lyric_size=LYRIC_SIZE, chord_size=CHORD_SIZE):
    """
    同一組和弦下疊好幾行歌詞（重複段落合併用）。tracks：每個段次一串格子（row_cells 的結果）。
    以第一段的和弦段為欄，其他段次的和弦段用 difflib 對齊到同一欄（對不上的併到前一欄），
    每欄寬度取各行字寬與和弦寬的最大值，所以每行的字都從和弦正下方開始。
    回傳多行：[[{'x','w','chord','bar','soft','texts': [[格子…] × 段次]}, …], …]
    """
    token = lambda seg: (seg["bar"], seg["chord"])
    base = segments(tracks[0])
    columns = [dict(seg, texts=[seg["cells"]] + [[] for _ in tracks[1:]]) for seg in base]
    for k, cells in enumerate(tracks[1:], 1):
        other = segments(cells)
        if not columns:
            columns = [{"chord": "", "bar": False, "soft": False, "texts": [[] for _ in tracks]}]
        matcher = difflib.SequenceMatcher(None, [token(s) for s in base], [token(s) for s in other], autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            for j in range(j1, j2):
                i = i1 + (j - j1) if tag in ("equal", "replace") and i1 + (j - j1) < i2 else max(i1 - 1, 0)
                columns[min(i, len(columns) - 1)]["texts"][k] += other[j]["cells"]

    def text_w(cells):
        return sum(cell_width(cell, font, lyric_size) for cell in cells)

    pieces = []
    for col in columns:
        label = label_width(col, chord_size)
        need = max([text_w(t) for t in col["texts"]] + [label + CHORD_GAP])
        if need <= width:
            pieces.append(dict(col, w=need))
            continue
        chunks = []                     # 一欄比整行還寬：每行各自逐字切開，後面的塊淡色帶入同一個和弦
        for k, cells in enumerate(col["texts"]):
            part, used, index = [], 0.0, 0
            for cell in cells:
                cw = cell_width(cell, font, lyric_size)
                if part and used + cw > width:
                    while len(chunks) <= index:
                        chunks.append([[] for _ in tracks])
                    chunks[index][k] = part
                    part, used, index = [], 0.0, index + 1
                part.append(cell)
                used += cw
            while len(chunks) <= index:
                chunks.append([[] for _ in tracks])
            chunks[index][k] = part
        for n, texts in enumerate(chunks):
            pieces.append({"chord": col["chord"], "bar": col["bar"] and n == 0, "soft": col["soft"] or n > 0,
                           "texts": texts, "w": max([text_w(t) for t in texts] + [label])})

    lines, line, x = [], [], 0.0
    for piece in pieces:
        if line and x + min(piece["w"], max([text_w(t) for t in piece["texts"]] + [label_width(piece, chord_size)])) > width:
            cut = next((i for i in range(len(line) - 1, 0, -1) if line[i]["bar"] and line[i]["x"] >= 0.45 * width), len(line))
            lines.append(line[:cut])
            rest = line[cut:]
            line, x = [], 0.0
            for item in rest:
                line.append(dict(item, x=x))
                x += item["w"]
        if not line and not piece["chord"] and lines:
            current = next((p["chord"] for l in reversed(lines) for p in reversed(l) if p["chord"]), "")
            piece = dict(piece, chord=current, soft=True)
        line.append(dict(piece, x=x))
        x += piece["w"]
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

    # 1. 排版：每個區塊是 (高度, 畫法(pdf, 上緣 y), 是否要跟下一塊同頁, 錨點)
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
    blocks.append((header_h, draw_header, False, None))

    def head_block(text, chorus, anchor=None):
        def draw(pdf, top):
            base = top - HEAD_GAP_TOP - HEAD_SIZE * 0.95
            end = draw_spaced(pdf, MARGIN, base, text, HEAD_SIZE, color["accent_ink" if chorus else "muted"])
            pdf.setStrokeColor(color["line"])
            pdf.setLineWidth(0.75 * PX * 1.2)
            pdf.line(end + 10 * PX, base + HEAD_SIZE * 0.33, MARGIN + width, base + HEAD_SIZE * 0.33)
        return (HEAD_GAP_TOP + HEAD_SIZE * 1.25 + HEAD_GAP_BOTTOM, draw, True, anchor)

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
        return (height, draw, False, None)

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
        return (height, draw, False, None)

    def draw_chord(pdf, x, chord_base, item):
        if item["bar"]:
            pdf.setStrokeColor(color["rule"])
            pdf.setLineWidth(0.9)
            pdf.line(x + 0.6, chord_base - CHORD_SIZE * 0.2, x + 0.6, chord_base + CHORD_SIZE * 0.85)
        if item["chord"]:
            draw_text(pdf, x + (BAR_W if item["bar"] else 0), chord_base, item["chord"], font, CHORD_SIZE,
                      color["accent"], bold=True, alpha=CARRY_ALPHA if item["soft"] else 1.0)

    def merged_block(line, marks, indent, first, last, chorus):
        height = (ROW_PAD_TOP if first else 0) + CHORD_BAND + len(marks) * LYRIC_BAND + (ROW_PAD_BOTTOM if last else 0)

        def draw(pdf, top):
            if chorus:
                stripe(pdf, top, height, first, last)
            band = top - (ROW_PAD_TOP if first else 0)
            chord_base = band - CHORD_SIZE * 0.98
            left = MARGIN + indent
            for k, mark in enumerate(marks):
                base = band - CHORD_BAND - k * LYRIC_BAND - (LYRIC_BAND - LYRIC_SIZE) / 2 - LYRIC_SIZE * 0.86
                draw_text(pdf, MARGIN + 4 * PX, base + 1, mark, font, MARK_SIZE, color["faint"], bold=True)
                for piece in line:
                    x = left + piece["x"]
                    for cell in piece["texts"][k]:
                        if cell["c"]:
                            draw_text(pdf, x, base, cell["c"], font, LYRIC_SIZE, color["ink"])
                        x += cell_width(cell, font, LYRIC_SIZE)
            for piece in line:
                draw_chord(pdf, left + piece["x"], chord_base, piece)
        return (height, draw, False, None)

    def ref_block(group, first):
        gap = HEAD_GAP_TOP * 0.8 if first else 2 * PX
        height = gap + HEAD_SIZE * 1.5

        def draw(pdf, top):
            base = top - gap - HEAD_SIZE * 0.9
            master = group["master"]
            chorus = group["kind"] == "chorus"
            x = draw_spaced(pdf, MARGIN, base, group["label"], HEAD_SIZE, color["accent_ink" if chorus else "muted"])
            target = anchors.get(id(master))
            where = "（見上方）" if target == state["page"] else (f"（第 {target} 頁）" if target else "")
            name = group["name"]
            text = f"→ 重複「{master['label']}」" if len(master["tracks"]) == 1 else \
                f"→ 和弦同「{master['label']}」，唱標 {name} 的歌詞"
            draw_text(pdf, x + 4 * PX, base, text + where, font, HEAD_SIZE, color["muted"])
        return (height, draw, False, None)

    previous = None
    for group in merge_repeats(group_rows(data.get("rows", [])), flats):
        first_ref = previous is None or previous["type"] != "ref"
        previous = group
        if group["type"] == "ref":
            blocks.append(ref_block(group, first_ref))
            continue
        if group["type"] == "inst":
            row = group["row"]
            if row.get("section"):
                blocks.append(head_block(row["section"], row.get("kind") == "chorus"))
            measures = inst_measures(row, flats)
            lines = layout_inst(row.get("label") or "間奏", measures, font, inner, bool(row.get("bars")))
            for i, items in enumerate(lines):
                blocks.append(inst_block(items, i == 0, i == len(lines) - 1))
            continue
        chorus = group["kind"] == "chorus"
        if group["label"]:
            blocks.append(head_block(group["label"], chorus, anchor=id(group)))
        tracks = group["tracks"]
        if len(tracks) == 1:
            for cells in pack_lines([row_cells(row, flats) for row in group["rows"]], font, inner):
                lines = layout_lines(cells, font, inner)
                for i, line in enumerate(lines):
                    blocks.append(lyric_block(line, i == 0, i == len(lines) - 1, chorus))
            continue
        per_line = [line_tracks(tracks, index) for index in range(len(tracks[0]["rows"]))]
        indent = max([ROW_INDENT] + [text_width(mark, font, MARK_SIZE, bold=True) + 8 * PX
                                     for line in per_line for mark, _ in line])
        stacked_width = width - indent - ROW_INDENT
        singles = [row_cells(entries[0][1], flats) if len(entries) == 1 else None for entries in per_line]
        packed, cursor = [], 0                     # 各段次都一樣的短句（只印一行）才併，疊好幾行的句子不動
        for cells in pack_lines(singles, font, stacked_width):
            if cells is None:
                packed.append([(mark, row_cells(row, flats)) for mark, row in per_line[cursor]])
                cursor += 1
            else:
                packed.append([("", cells)])
                cursor += sum(1 for c in cells if c.get("gap")) + 1
        for entries in packed:
            marks = [mark for mark, _ in entries]
            lines = layout_merged([cells for _, cells in entries], font, stacked_width)
            for i, line in enumerate(lines):
                blocks.append(merged_block(line, marks, indent, i == 0, i == len(lines) - 1, chorus))

    # 2. 分頁：段落標題不落單在頁尾；記下每個合併段落在第幾頁（給「見第幾頁」用）
    pages, page, y, anchors = [], [], page_h - MARGIN_TOP, {}
    bottom = MARGIN_BOTTOM
    for index, (height, draw, keep, anchor) in enumerate(blocks):
        need = height + (blocks[index + 1][0] if keep and index + 1 < len(blocks) else 0)
        if page and y - need < bottom:
            pages.append(page)
            page, y = [], page_h - MARGIN_TOP
        if keep and not page:
            y += HEAD_GAP_TOP * 0.7          # 段落標題在頁首時不用留那麼多上方空白
        if anchor is not None:
            anchors[anchor] = len(pages) + 1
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
    state = {"page": 0}
    for number, page in enumerate(pages, 1):
        state["page"] = number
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
    from genpu.sheet.sheet_builder import sheet_data
    data, _ = sheet_data(song_id, data_dir)
    return build_pdf(data, out_path, font_finder=font_finder)
