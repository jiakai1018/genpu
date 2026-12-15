"""
sheet_builder.py — F5 歌詞與和弦對齊＋產生和弦譜網頁

build_sheet(song_id, data_dir="data")
    讀 data/lyrics/S001_words.json（或 S001.srt）與 data/chords/S001.csv
    1. 對齊：每個和弦依開始時間放到對應那一句、對應那一個字的上方
       兩句之間沒有歌詞但有和弦的地方 → 前奏／間奏／尾奏列
    2. 寫出 data/final/S001.csv（報告約定格式：一句一列，多個和弦以「|」串接）
    3. 寫出 data/sheets/S001.html：一個獨立的網頁（音檔也包在裡面），
       可以播放、歌詞跟著亮、點一句跳過去、轉調、Capo、和弦按法圖、調速、列印
回傳網頁路徑。
"""

import base64
import csv
import json
import mimetypes
import os
import subprocess
import re
import tempfile
from difflib import SequenceMatcher
from urllib.parse import quote

from chord_tools import chord_name, key_name, parse_chord, parse_key
from library import get_song
from lyrics_processor import is_punctuation, line_text, read_srt

LEAD = 0.35            # 和弦比這句開始早 0.35 秒以內，還是算這一句的
CHAR_SLACK = 0.15      # 和弦比某個字早 0.15 秒以內，就放在這個字上
INTERLUDE_GAP = 4.0    # 一句唱完後超過 4 秒才出現的和弦 → 放到間奏列
HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "sheet_template.html")
SOUNDTOUCH = os.path.join(HERE, "vendor", "soundtouch.js")
TOKENS = os.path.join(HERE, "sheet_tokens.css")
OFFLINE_DIR = os.path.join(tempfile.gettempdir(), "genpu_offline")   # 離線版（含音檔）放暫存區，不佔雲端硬碟
SIMILAR_LYRIC = 0.75    # 兩句歌詞相似度超過這個值，算「重複」
SIMILAR_CHORDS = 0.6    # 兩段和弦進行相似度超過這個值，算「同一種段落」


def load_lines(song_id, data_dir):
    words = os.path.join(data_dir, "lyrics", f"{song_id}_words.json")
    if os.path.exists(words):
        with open(words, encoding="utf-8") as f:
            lines = json.load(f)
        cleaned = []
        for line in lines:
            chars = [ch for ch in line["chars"] if not is_punctuation(ch["c"])]
            if chars:
                cleaned.append({"start": chars[0]["start"], "end": chars[-1]["end"],
                                "text": line_text(chars), "chars": chars})
        return cleaned
    srt = os.path.join(data_dir, "lyrics", f"{song_id}.srt")
    if os.path.exists(srt):
        return read_srt(srt)
    return []


def load_chords(song_id, data_dir):
    path = os.path.join(data_dir, "chords", f"{song_id}.csv")
    chords, key = [], None
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            chord = parse_chord(row["chord"])
            key = key or parse_key(row.get("key", ""))
            if chord is not None:
                chords.append({"start": float(row["start"]), "end": float(row["end"]), "chord": chord})
    return chords, key


def align(lines, chords):
    """回傳 rows：歌詞列 {'type':'lyric', 'cells':[{'c','t','chord'}]} 或間奏列 {'type':'inst', 'chords':[…]}。"""
    lines = sorted(lines, key=lambda l: l["start"])
    rows = []
    used = set()

    def chords_between(start, end):
        picked = [i for i, ch in enumerate(chords) if start <= ch["start"] < end and i not in used]
        used.update(picked)
        return [chords[i] for i in picked]

    def inst_row(label, start, end):
        items = chords_between(start, end)
        if items:
            rows.append({"type": "inst", "label": label, "start": items[0]["start"], "end": end,
                         "chords": [{"t": ch["start"], "chord": list(ch["chord"])} for ch in items]})

    if not lines:
        inst_row("和弦", 0, float("inf"))
        return rows

    inst_row("前奏", 0, lines[0]["start"] - LEAD)
    for index, line in enumerate(lines):
        next_start = lines[index + 1]["start"] if index + 1 < len(lines) else float("inf")
        own_end = min(next_start, line["end"] + INTERLUDE_GAP) - LEAD
        cells = [{"c": ch["c"], "t": ch["start"], "chord": None} for ch in line["chars"]]
        in_line = chords_between(line["start"] - LEAD, own_end)

        starts_at_head = any(ch["start"] <= line["start"] + LEAD for ch in in_line)
        if not starts_at_head:
            active = next((ch for ch in chords if ch["start"] < line["start"] < ch["end"]), None)
            if active is not None and cells:
                cells[0]["chord"] = list(active["chord"])
                cells[0]["carry"] = True

        for ch in in_line:
            position = next((i for i, cell in enumerate(cells) if cell["t"] >= ch["start"] - CHAR_SLACK), len(cells))
            while position < len(cells) and cells[position]["chord"] is not None and not cells[position].get("carry"):
                position += 1
            if position >= len(cells):
                cells.append({"c": "", "t": ch["start"], "chord": None})
                position = len(cells) - 1
            cells[position]["chord"] = list(ch["chord"])
            cells[position]["ct"] = ch["start"]
            cells[position].pop("carry", None)

        rows.append({"type": "lyric", "start": line["start"], "end": line["end"], "cells": cells,
                     "window": [line["start"] - LEAD, own_end]})
        if next_start - line["end"] > INTERLUDE_GAP:
            label = "尾奏" if index + 1 == len(lines) else "間奏"
            inst_row(label, own_end, next_start - LEAD)
    return rows


def beats_path(song_id, data_dir):
    return os.path.join(data_dir, "chords", f"{song_id}_beats.json")


def needs_bars(song_id, data_dir):
    """舊歌曲還沒有小節資料（第一次打開時要在背景補算）。"""
    return (not os.path.exists(beats_path(song_id, data_dir))
            and os.path.exists(os.path.join(data_dir, "chords", f"{song_id}.csv")))


def load_bars(song_id, data_dir, chords, compute=True):
    """讀 data/chords/S001_beats.json；舊歌曲沒有這個檔時，compute=True 就現場算一次並存起來。"""
    path = beats_path(song_id, data_dir)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("downbeats", [])
    if not compute:
        return []
    song = get_song(song_id, data_dir) or {}
    audio = os.path.join(data_dir, song.get("audio_path", "")) if song.get("audio_path") else ""
    if not audio or not os.path.exists(audio) or not chords:
        return []
    try:
        from chord_postprocess import postprocess
        segments = [(c["start"], c["end"], tuple(c["chord"])) for c in chords]
        _, info = postprocess(audio, segments, use_vote=False)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(info, f)
        return info.get("downbeats", [])
    except Exception as error:
        print(f"[小節] {song_id} 找不到小節線：{type(error).__name__}: {error}")
        return []


def load_beats(song_id, data_dir):
    """拍點（給手機播放畫面的拍子圓點用）；沒有就空的。"""
    path = beats_path(song_id, data_dir)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [round(x, 3) for x in json.load(f).get("beats", [])]


def active_chord(chords, t):
    for ch in chords:
        if ch["start"] - 0.05 <= t < ch["end"]:
            return ch["chord"]
    return None


def add_bars(rows, chords, downbeats):
    """
    在譜上加小節線：
      歌詞列：小節開頭落在哪個字，就在那個字的和弦前加「|」；那裡沒有換和弦時，淡色重複目前的和弦（像 91 譜的 |C |C |）
      間奏列：把和弦依小節分組
    """
    if len(downbeats) < 2:
        return
    bar_len = (downbeats[-1] - downbeats[0]) / (len(downbeats) - 1)
    for row in rows:
        if row["type"] == "lyric":
            low, high = row.get("window", [row["start"], row["end"]])
            cells = row["cells"]
            tolerance = 0.3 * bar_len
            for d in [d for d in downbeats if low <= d < high]:
                near = [i for i, cell in enumerate(cells)
                        if "ct" in cell and abs(cell["ct"] - d) <= tolerance and not cell.get("bar")]
                if near:
                    cells[min(near, key=lambda i: abs(cells[i]["ct"] - d))]["bar"] = True
                    continue
                if cells and cells[0].get("carry") and not cells[0].get("bar") and abs(row["start"] - d) <= tolerance:
                    cells[0]["bar"] = True
                    continue
                position = next((i for i, cell in enumerate(cells) if cell["t"] >= d - CHAR_SLACK), len(cells))
                while position < len(cells) and cells[position].get("bar"):
                    position += 1
                if position >= len(cells):
                    cells.append({"c": "", "t": d, "chord": None})
                cell = cells[position]
                cell["bar"] = True
                if cell["chord"] is None:
                    chord = active_chord(chords, d)
                    if chord is not None:
                        cell["chord"] = list(chord)
                        cell["carry"] = True
                        cell["barcarry"] = True
        else:
            inside = [d for d in downbeats if row["start"] - 0.2 <= d < row["end"]]
            if not inside:
                continue
            edges = inside + [inside[-1] + bar_len]
            bars = []
            for a, b in zip(edges[:-1], edges[1:]):
                items = [{"t": c["t"], "chord": c["chord"]} for c in row["chords"] if a - 0.2 <= c["t"] < b - 0.2]
                if not items or items[0]["t"] > a + 0.3:
                    chord = active_chord(chords, a + 0.05)
                    if chord is not None and (not items or items[0]["chord"] != list(chord)):
                        items.insert(0, {"t": a, "chord": list(chord), "carry": True})
                if items:
                    bars.append(items)
            if bars:
                row["bars"] = bars


def search_text_of(title, artist, rows):
    """搜尋用文字：歌名、歌手與所有歌詞行，以換行相接（runner 與搬移程式共用）。"""
    lines = [lyric_of(row) for row in rows if row.get("type") == "lyric"]
    return "\n".join([title or "", artist or ""] + [line for line in lines if line])


def lyric_of(row):
    return re.sub(r"\s+", "", "".join(cell["c"] for cell in row["cells"]))


def chords_of(rows):
    names = []
    for row in rows:
        cells = row["cells"] if row["type"] == "lyric" else row["chords"]
        for cell in cells:
            if cell.get("chord") and not cell.get("carry") and not cell.get("barcarry"):
                names.append(chord_name(tuple(cell["chord"])))
    return names


def similar(a, b, limit):
    return bool(a) and bool(b) and SequenceMatcher(None, a, b).ratio() >= limit


def norm_text(text):
    return re.sub(r"[\s\W_]+", "", text or "")


def mark_sections(rows, title=""):
    """
    段落標記（模仿人用耳朵分段的線索）：
    1. 副歌重複最多次：把相似的句子分群，算每句在整首出現幾次
    2. 副歌常含歌名：含歌名的句子加分（但如果幾乎每句都含歌名，例如〈寶貝〉，就不用這條）
    3. 從「種子句」往前後延伸，重複次數夠多的連續句子都算副歌
    4. 其他有歌詞的段落：和弦進行跟第一段主歌相似 → 主歌，否則 → 橋段；只有一句的小段併到前一段
    每段第一列加上 row["section"]，回傳段落清單 [{"label", "start", "kind"}]。
    """
    lyric_index = [i for i, r in enumerate(rows) if r["type"] == "lyric" and len(lyric_of(r)) >= 3]
    texts = {i: norm_text(lyric_of(rows[i])) for i in lyric_index}
    count = {i: sum(1 for j in lyric_index if similar(texts[i], texts[j], SIMILAR_LYRIC)) for i in lyric_index}

    name = norm_text(title)
    has_title = {i for i in lyric_index if len(name) >= 2 and name in texts[i]}
    if len(has_title) > 0.6 * max(1, len(lyric_index)):
        has_title = set()
    top = max(count.values(), default=1)
    seeds = {i for i in has_title if count[i] >= 2} or ({i for i in lyric_index if count[i] == top} if top >= 3 else set())
    if not seeds and top == 2:
        seeds = {i for i in has_title}

    chorus = set()
    if seeds:
        floor = max(2, min(count[i] for i in seeds))
        position = {i: p for p, i in enumerate(lyric_index)}
        for seed in seeds:
            chorus.add(seed)
            for step in (-1, 1):
                p = position[seed] + step
                while 0 <= p < len(lyric_index) and count[lyric_index[p]] >= floor:
                    chorus.add(lyric_index[p])
                    p += step

    blocks, current = [], None
    for i, row in enumerate(rows):
        if row["type"] == "inst":
            kind = "inst"
        elif i in chorus or (current and current["kind"] == "chorus" and len(lyric_of(row)) < 3):
            kind = "chorus"
        else:
            kind = "verse"
        if current is None or kind != current["kind"] or kind == "inst":
            current = {"kind": kind, "rows": []}
            blocks.append(current)
        current["rows"].append(i)

    merged = []
    for block in blocks:
        lyric_rows = [i for i in block["rows"] if i in count]
        if merged and block["kind"] != "inst" and merged[-1]["kind"] != "inst" and len(lyric_rows) <= 1:
            merged[-1]["rows"] += block["rows"]
        else:
            merged.append(block)

    blocks = []
    for index, block in enumerate(merged):
        following = merged[index + 1]["kind"] if index + 1 < len(merged) else None
        lyric_rows = [i for i in block["rows"] if i in count]
        if block["kind"] == "verse" and following == "chorus":
            tail = []
            for i in reversed(lyric_rows):
                if count[i] >= 2 and len(tail) < 4:
                    tail.insert(0, i)
                else:
                    break
            head = [i for i in lyric_rows if i not in tail]
            if tail and len(head) >= 2 and all(count[i] == 1 for i in head):
                cut = block["rows"].index(tail[0])
                blocks.append({"kind": "verse", "rows": block["rows"][:cut]})
                blocks.append({"kind": "pre", "rows": block["rows"][cut:]})
                continue
        blocks.append(block)

    lyric_blocks = [b for b in blocks if b["kind"] == "verse"]
    first_verse = lyric_blocks[0] if lyric_blocks else None
    verse_pattern = chords_of([rows[i] for i in first_verse["rows"]]) if first_verse else []
    verse_texts = [texts[i] for i in first_verse["rows"] if i in texts] if first_verse else []

    def like_first_verse(block):
        mine = [texts[i] for i in block["rows"] if i in texts]
        return bool(mine) and sum(any(similar(a, b, SIMILAR_LYRIC) for b in verse_texts) for a in mine) >= len(mine) / 2

    counts, sections = {}, []
    for index, block in enumerate(blocks):
        first = rows[block["rows"][0]]
        following = blocks[index + 1]["kind"] if index + 1 < len(blocks) else None
        lyric_rows = [i for i in block["rows"] if i in count]
        if block["kind"] == "inst":
            label = first.get("label", "間奏")
        else:
            if block["kind"] == "chorus":
                part = "副歌"
            elif block["kind"] == "pre":
                part = "導歌"
            elif block is first_verse or like_first_verse(block):
                part = "主歌"
            elif similar(chords_of([rows[i] for i in block["rows"]]), verse_pattern, SIMILAR_CHORDS):
                part = "主歌"
            else:
                part = "橋段"
            counts[part] = counts.get(part, 0) + 1
            label = f"{part} {counts[part]}"
            first["section"] = label
        for i in block["rows"]:
            rows[i]["kind"] = block["kind"]
        sections.append({"label": label, "start": first["start"], "kind": block["kind"]})
    return sections


def write_final_csv(song_id, rows, key, data_dir):
    """報告約定的 final/S001.csv：song_id, line_no, start, end, lyric, chords, chord_starts, key"""
    path = os.path.join(data_dir, "final", f"{song_id}.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["song_id", "line_no", "start", "end", "lyric", "chords", "chord_starts", "key"])
        for number, row in enumerate(rows, 1):
            if row["type"] == "lyric":
                items = [(c["t"], c["chord"]) for c in row["cells"] if c["chord"]]
                lyric = "".join(c["c"] for c in row["cells"])
            else:
                items = [(c["t"], c["chord"]) for c in row["chords"]]
                lyric = ""
            writer.writerow([song_id, number, f"{row['start']:.2f}", f"{row['end']:.2f}" if row["end"] != float("inf") else "",
                             lyric, "|".join(chord_name(tuple(ch)) for _, ch in items),
                             "|".join(f"{t:.2f}" for t, _ in items), key_name(key)])
    return path


def fill_template(title, song_js, audio_src, head="", top=""):
    """把模板的佔位字填好並回傳 HTML：song_js 是放進 `let SONG = …;` 的 JavaScript 字面值。"""
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    html = html.replace("__TITLE__", title)
    html = html.replace("__SONG_DATA__", song_js)
    html = html.replace("__AUDIO_SRC__", audio_src)
    html = html.replace("<!--__HEAD__-->", head).replace("<!--__TOP__-->", top)
    with open(TOKENS, encoding="utf-8") as f:
        html = html.replace("/*__TOKENS__*/", f.read())
    with open(SOUNDTOUCH, encoding="utf-8") as f:
        html = html.replace("/*__SOUNDTOUCH__*/", f.read().replace("</script", "<\\/script"))
    return html


def save_html(html, out):
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)


def write_page(data, audio_src, out, head="", top=""):
    """S001.html 把音檔包在網頁裡（下載後離線可播）；S001_web.html 從網站串流音檔（手機上比較順）。"""
    song_js = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    save_html(fill_template(f"{data['title']} - {data['artist']}", song_js, audio_src, head, top), out)


def write_runtime_page(out):
    """
    執行時載入版（web/public/sheet.html）：不含任何歌曲資料與音檔，
    由外層 React 頁面用 postMessage 傳入 genpu:load（樂譜資料＋音檔臨時網址）後才初始化。
    """
    save_html(fill_template("跟譜", "null", ""), out)


def web_path(song_id, data_dir):
    return os.path.join(data_dir, "sheets", f"{song_id}_web.html")


def source_files(song_id, data_dir):
    return [os.path.join(data_dir, "songs.csv"),
            os.path.join(data_dir, "chords", f"{song_id}.csv"), beats_path(song_id, data_dir),
            os.path.join(data_dir, "lyrics", f"{song_id}_words.json"), os.path.join(data_dir, "lyrics", f"{song_id}.srt"),
            TEMPLATE, SOUNDTOUCH, TOKENS, os.path.abspath(__file__)]


def is_fresh(path, song_id, data_dir):
    """產生好的譜比所有來源檔案都新 → 直接用，不必重做。"""
    if not os.path.exists(path):
        return False
    newest = max((os.path.getmtime(p) for p in source_files(song_id, data_dir) if os.path.exists(p)), default=0)
    return os.path.getmtime(path) >= newest


def sheet_data(song_id, data_dir, compute_bars=True):
    song = get_song(song_id, data_dir) or {"title": song_id, "artist": "", "audio_path": ""}
    lines = load_lines(song_id, data_dir)
    chords, key = load_chords(song_id, data_dir)
    rows = align(lines, chords)
    for row in rows:
        if row["end"] == float("inf"):
            row["end"] = row["start"] + 30
    downbeats = load_bars(song_id, data_dir, chords, compute=compute_bars)
    add_bars(rows, chords, downbeats)
    sections = mark_sections(rows, song.get("title", ""))
    write_final_csv(song_id, rows, key, data_dir)
    data = {
        "song_id": song_id,
        "title": song.get("title", song_id),
        "artist": song.get("artist", ""),
        "key": list(key) if key else None,
        "rows": rows,
        "sections": sections,
        "youtube": ({"id": song.get("youtube"), "offset": float(song.get("yt_offset") or 0)}
                    if song.get("youtube") else None),
        "timeline": [{"s": ch["start"], "e": ch["end"], "chord": list(ch["chord"])} for ch in chords],
        "downbeats": [round(x, 3) for x in downbeats],
        "beats": load_beats(song_id, data_dir),
    }
    audio_path = os.path.join(data_dir, song.get("audio_path", "")) if song.get("audio_path") else ""
    return data, (audio_path if audio_path and os.path.exists(audio_path) else "")


def play_path(song_id, data_dir, audio_path):
    """
    播放用的音檔：轉成 AAC（.m4a）存在 data/play/。
    原因：使用者上傳的 mp3 常是「變動位元率（VBR）」，瀏覽器（尤其 iPhone Safari）跳轉時只能「估」位置，
    播到一半拖進度條或點歌詞跳轉後，聲音和歌詞會差好幾秒。m4a 檔內有完整的時間索引，跳到哪就是哪。
    轉檔失敗就用原檔。
    """
    if not audio_path:
        return ""
    out = os.path.join(data_dir, "play", f"{song_id}.m4a")
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(audio_path):
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", audio_path, "-vn", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", out], check=True)
        return out
    except (subprocess.CalledProcessError, FileNotFoundError):
        return audio_path


def build_sheet(song_id, data_dir="data", compute_bars=True, force=False):
    """
    產生網站用的和弦譜 data/sheets/S001_web.html（約 100 KB，音檔用串流）並回傳路徑。
    資料沒變就直接回傳上次的結果；compute_bars=False 時不現場算小節線（點卡片時先秒開用）。
    """
    out = web_path(song_id, data_dir)
    has_play = os.path.exists(os.path.join(data_dir, "play", f"{song_id}.m4a"))
    if not force and has_play and is_fresh(out, song_id, data_dir):
        return out
    data, audio_path = sheet_data(song_id, data_dir, compute_bars)
    audio_path = play_path(song_id, data_dir, audio_path)
    streamed = "/gradio_api/file=" + quote(os.path.abspath(audio_path), safe="/") if audio_path else ""
    write_page(data, streamed, out)
    return out


def build_offline(song_id, data_dir="data"):
    """產生「離線版」：把音檔包進同一個 HTML，下載後雙擊就能播放。放在暫存區，不佔雲端硬碟。"""
    out = os.path.join(OFFLINE_DIR, f"{song_id}.html")
    web = web_path(song_id, data_dir)
    if os.path.exists(out) and os.path.exists(web) and os.path.getmtime(out) >= os.path.getmtime(web):
        return out
    data, audio_path = sheet_data(song_id, data_dir, compute_bars=False)
    audio_path = play_path(song_id, data_dir, audio_path)
    embedded = ""
    if audio_path:
        mime = mimetypes.guess_type(audio_path)[0] or "audio/mpeg"
        with open(audio_path, "rb") as f:
            embedded = f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")
    write_page(data, embedded, out)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--runtime":
        # python sheet_builder.py --runtime web/public/sheet.html
        write_runtime_page(sys.argv[2])
        print(sys.argv[2])
    else:
        print(build_sheet(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "data"))
