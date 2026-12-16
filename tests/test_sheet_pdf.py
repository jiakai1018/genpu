"""sheet_pdf 的測試：用合成譜面，不需要音檔。"""
import importlib.util
import os

import pytest

from genpu.sheet import sheet_pdf
pytest.importorskip("reportlab")

C = [0, "maj", 0]
G = [7, "maj", 7]
AM = [9, "min", 9]
CMAJ7_LONG = [0, "maj7", 4]      # Cmaj7/E，名稱很長


def lyric_row(text, chords=None, section=None, bars=()):
    chords = chords or {}
    cells = [{"c": ch, "t": i, "chord": chords.get(i), "bar": i in bars} for i, ch in enumerate(text)]
    row = {"type": "lyric", "start": 0, "end": 1, "cells": cells}
    if section:
        row["section"] = section
    return row


def sheet(n=6, text="我愛你到天荒地老海枯石爛"):
    rows = [{"type": "inst", "label": "前奏", "start": 0, "end": 1,
             "chords": [{"t": 0, "chord": C}, {"t": 1, "chord": G}],
             "bars": [[{"t": 0, "chord": C}], [{"t": 1, "chord": G}]]}]
    for i in range(n):
        rows.append(lyric_row(text, {0: C, 4: G, 8: AM, 10: CMAJ7_LONG}, "主歌 1" if i == 0 else None, bars={0, 8}))
    return {"title": "測試歌曲", "artist": "歌手", "key": [0, "major"], "rows": rows,
            "beats": [i * 0.5 for i in range(40)]}


def pages(path):
    pypdf = pytest.importorskip("pypdf")
    return pypdf.PdfReader(path).pages


def test_pdf_created(tmp_path):
    out = sheet_pdf.build_pdf(sheet(), str(tmp_path / "a.pdf"))
    data = open(out, "rb").read()
    assert data.startswith(b"%PDF")
    assert len(data) > 1000


def test_page_count_grows(tmp_path):
    few = sheet_pdf.build_pdf(sheet(3), str(tmp_path / "a.pdf"))
    many = sheet_pdf.build_pdf(sheet(60), str(tmp_path / "b.pdf"))
    assert len(pages(few)) >= 1
    assert len(pages(many)) > len(pages(few))


def test_text_extraction_contains_lyrics(tmp_path):
    out = sheet_pdf.build_pdf(sheet(2), str(tmp_path / "a.pdf"))
    text = "".join(p.extract_text() for p in pages(out)).replace("\n", "").replace(" ", "")
    assert "測試歌曲" in text
    assert "天荒地老" in text
    assert "Cmaj7/E" in text and "Am" in text


def test_long_line_wraps_within_width():
    from reportlab.pdfbase.pdfmetrics import stringWidth
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    text = "天" * 60
    cells = [{"c": ch, "chord": "C" if i in (0, 30) else "", "bar": False, "soft": False} for i, ch in enumerate(text)]
    width = 250
    lines = sheet_pdf.layout_lines(cells, font, width)
    assert len(lines) > 2
    assert "".join(cell["c"] for line in lines for cell in line) == text
    for line in lines:
        assert line[-1]["x"] + stringWidth(line[-1]["c"], font, sheet_pdf.LYRIC_SIZE) <= width + 0.01
    assert lines[1][0]["chord"] == "C" and lines[1][0]["soft"]      # 換行後帶入進行中的和弦


def test_wide_chord_pushes_next_char():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    cells = [{"c": "你", "chord": "Cmaj7/E", "bar": False, "soft": False},
             {"c": "好", "chord": "G", "bar": False, "soft": False}]
    line = sheet_pdf.layout_lines(cells, font, 250)[0]
    from reportlab.pdfbase.pdfmetrics import stringWidth
    assert line[1]["x"] >= stringWidth("Cmaj7/E", sheet_pdf.CHORD_FONT, sheet_pdf.CHORD_SIZE)


def test_missing_font_raises_clear_error(tmp_path):
    with pytest.raises(sheet_pdf.FontNotFound) as error:
        sheet_pdf.find_cjk_font(candidates=[(str(tmp_path / "none.ttf"), 0)], allow_cid=False)
    assert "apt-get install" in str(error.value) and "字型" in str(error.value)


def test_injected_font_finder_none_raises(tmp_path):
    with pytest.raises(sheet_pdf.FontNotFound):
        sheet_pdf.build_pdf(sheet(), str(tmp_path / "a.pdf"), font_finder=lambda: None)


def test_cff_font_is_skipped(tmp_path):
    fake = tmp_path / "fake.ttc"
    fake.write_bytes(b"OTTO" + b"\0" * 100)
    assert sheet_pdf.find_cjk_font(candidates=[(str(fake), 0)])[0] == "CID"


def test_estimate_bpm():
    assert sheet_pdf.estimate_bpm([i * 0.5 for i in range(20)]) == 120
    assert sheet_pdf.estimate_bpm([]) is None


def test_wide_chord_overhangs_plain_chars():
    """和弦比字寬時往右蓋過後面沒有和弦的字，不把字撐開（和網頁一樣）。"""
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    cells = [{"c": "你", "chord": "Cmaj7/E", "bar": False, "soft": False},
             {"c": "好", "chord": "", "bar": False, "soft": False}]
    line = sheet_pdf.layout_lines(cells, font, 250)[0]
    assert line[1]["x"] == pytest.approx(line[0]["w"])


def test_break_prefers_bar_boundary():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    text = "走過那條熟悉的街風還是一樣的輕輕輕輕"
    cells = [{"c": ch, "chord": "Am" if i == 9 else ("C" if i == 0 else ""), "bar": i in (0, 9), "soft": False}
             for i, ch in enumerate(text)]
    lines = sheet_pdf.layout_lines(cells, font, 15 * sheet_pdf.LYRIC_SIZE)
    assert len(lines) == 2
    assert lines[1][0]["c"] == "還" and lines[1][0]["bar"] and not lines[1][0]["soft"]


def test_punctuation_never_starts_a_line():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    text = "天天天天天天天天天天，地地地地地地地地地地，"
    cells = [{"c": ch, "chord": "", "bar": False, "soft": False} for ch in text]
    for width in range(100, 300, 7):
        for line in sheet_pdf.layout_lines(cells, font, width)[1:]:
            assert line[0]["c"] not in sheet_pdf.NO_BREAK_BEFORE


def test_latin_text_uses_latin_face():
    """「C major」「BPM 129」整段用英文字型，不會被中文字型撐開。"""
    parts = sheet_pdf.runs("調性 C major　BPM 129", "CJK")
    assert parts[0] == ("CJK", "調性", False)
    assert parts[1][0] == sheet_pdf.LATIN_FONT and parts[1][1] == " C major"
    assert parts[3][1] == "BPM 129"
    assert all(face == sheet_pdf.LATIN_BOLD for face, _, _ in sheet_pdf.runs("F#m7-5", "CJK", bold=True))


def test_sans_font_preferred():
    """Colab 的 fonts-wqy-microhei（黑體）排第一，fonts-arphic-uming（明體）只當備案。"""
    paths = [path for path, _ in sheet_pdf.FONT_CANDIDATES]
    assert "wqy-microhei" in paths[0]
    assert paths.index("/usr/share/fonts/truetype/arphic/uming.ttc") > paths.index("/System/Library/Fonts/STHeiti Medium.ttc")
    assert "fonts-wqy-microhei" in sheet_pdf.NO_FONT_MESSAGE


def test_type_sizes_readable_on_phone():
    """手機上看得清楚，但不要大到一首歌印成 9 頁：歌詞約 13～14pt、和弦約 10～11pt。"""
    assert 13 <= sheet_pdf.LYRIC_SIZE <= 14.5
    assert 10 <= sheet_pdf.CHORD_SIZE <= 11.5
    assert sheet_pdf.TITLE_SIZE > sheet_pdf.LYRIC_SIZE


# ---------- 重複段落合併 ----------

F = [5, "maj", 5]
EM = [4, "min", 4]
DM = [2, "min", 2]
VERSE_CHORDS = [{0: C, 2: G, 4: AM, 6: EM}, {0: F, 2: C, 4: DM, 6: G}]


def section(label, texts, chords=VERSE_CHORDS, kind="verse"):
    rows = []
    for i, text in enumerate(texts):
        rows.append(lyric_row(text, chords[i % len(chords)], label if i == 0 else None, bars={0, 4}))
        rows[-1]["kind"] = kind
    return rows


def groups_of(rows):
    return sheet_pdf.merge_repeats(sheet_pdf.group_rows(rows), False)


def test_repeat_with_new_lyrics_stacks_under_same_chords():
    rows = section("主歌 1", ["小時候你牽我手", "走過長長巷口"]) + section("主歌 2", ["後來我們走遠了", "忘了巷口模樣"])
    groups = groups_of(rows)
    assert [g["type"] for g in groups] == ["lyric", "ref"]
    assert groups[0]["label"] == "主歌 1·2"
    assert [t["numbers"] for t in groups[0]["tracks"]] == [["1"], ["2"]]
    assert groups[1]["master"] is groups[0]


def test_identical_repeat_printed_once_with_times():
    chorus = ["小手拉大手", "一起往前走"]
    rows = section("副歌 1", chorus, kind="chorus") + section("副歌 2", chorus, kind="chorus")
    groups = groups_of(rows)
    assert groups[0]["label"] == "副歌 ×2" and len(groups[0]["tracks"]) == 1


def test_different_chords_print_separately():
    other = [{0: AM, 2: F, 4: C, 6: G}, {0: DM, 2: AM, 4: EM, 6: F}]
    rows = section("主歌 1", ["小時候你牽我手", "走過長長巷口"]) + section("主歌 2", ["後來我們走遠了", "忘了巷口模樣"], other)
    assert [g["type"] for g in groups_of(rows)] == ["lyric", "lyric"]


def test_similarity_tolerance():
    """每句 8 個和弦錯 1 個（相似度 0.875）仍算重複；4 個錯 1 個（0.75）就分開印。"""
    eight = {i: ch for i, ch in enumerate([C, G, AM, EM, F, C, DM, G])}
    eight_off = {**eight, 5: AM}
    a = {"rows": [lyric_row("我愛你到天荒地老", eight, bars={0, 4})]}
    b = {"rows": [lyric_row("我愛你到海枯石爛", eight_off, bars={0, 4})]}
    assert sheet_pdf.same_chords(a, b, False)
    four = {0: C, 2: G, 4: AM, 6: EM}
    c = {"rows": [lyric_row("我愛你到天荒地老", four, bars={0, 4})]}
    d = {"rows": [lyric_row("我愛你到天荒地老", {**four, 6: F}, bars={0, 4})]}
    assert not sheet_pdf.same_chords(c, d, False)
    assert not sheet_pdf.same_chords(c, {"rows": c["rows"] * 2}, False)      # 句數不同


def test_merged_lines_start_under_their_chord():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    one = sheet_pdf.row_cells(lyric_row("小時候你牽我手", VERSE_CHORDS[0], bars={0, 4}), False)
    two = sheet_pdf.row_cells(lyric_row("後來我們長大後走遠", {0: C, 3: G, 5: AM, 8: EM}, bars={0, 5}), False)
    lines = sheet_pdf.layout_merged([one, two], font, 250)
    assert len(lines) == 1
    columns = lines[0]
    assert [c["chord"] for c in columns] == ["C", "G", "Am", "Em"]
    assert ["".join(cell["c"] for cell in c["texts"][1]) for c in columns] == ["後來我", "們長", "大後走", "遠"]
    for left, right in zip(columns, columns[1:]):
        assert right["x"] == pytest.approx(left["x"] + left["w"])


def long_song():
    """約 60 句的完整歌曲：主歌、導歌、副歌各重複，副歌歌詞完全一樣。"""
    verse1 = ["小時候你牽著我的手走過", "那條長長的巷口", "風吹過屋簷下的鈴鐺", "叮噹叮噹響個不停"] * 2
    verse2 = ["後來我們各自走得很遠", "忘了巷口的模樣", "偶爾想起那年的夏天", "蟬聲吵得睡不著"] * 2
    pre1, pre2 = ["一年又一年", "我們慢慢長大"] * 2, ["一天又一天", "我們越走越遠"] * 2
    chorus = ["小手拉大手", "一起往前走", "不管風多大雨多大", "都不放開手"] * 2
    bridge = ["如果時間能夠倒流", "我想回到那個路口", "再牽一次你的手", "再聽你說一次"]
    pre_chords = [{0: F, 2: G, 4: EM, 5: AM}, {0: DM, 2: G, 4: C, 5: G}]
    chorus_chords = [{0: F, 2: G, 4: C, 5: AM}, {0: DM, 2: G, 4: C, 5: C}]
    rows = [sheet(0)["rows"][0]]
    rows += section("主歌 1", verse1) + section("導歌 1", pre1, pre_chords, "pre") + section("副歌 1", chorus, chorus_chords, "chorus")
    rows += section("主歌 2", verse2) + section("導歌 2", pre2, pre_chords, "pre") + section("副歌 2", chorus, chorus_chords, "chorus")
    rows += section("橋段 1", bridge, [{0: AM, 3: EM, 5: F}], "bridge")
    rows += section("副歌 3", chorus, chorus_chords, "chorus") + section("副歌 4", chorus, chorus_chords, "chorus")
    return dict(sheet(0), rows=rows)


def test_long_song_fits_in_four_pages(tmp_path):
    out = sheet_pdf.build_pdf(long_song(), str(tmp_path / "long.pdf"))
    all_pages = pages(out)
    assert len(all_pages) <= 4
    text = "".join(p.extract_text() for p in all_pages).replace("\n", "").replace(" ", "")
    assert "小時候你牽著我的手走過" in text and "後來我們各自走得很遠" in text      # 兩段主歌的歌詞都在
    assert text.count("副歌×4") == 4                # 副歌只印一次（標籤 1 次＋另外 3 次的「重複」提示）
    assert "唱標2的歌詞" in text


def test_footer_has_page_numbers(tmp_path):
    out = sheet_pdf.build_pdf(sheet(30), str(tmp_path / "a.pdf"))
    all_pages = pages(out)
    assert len(all_pages) >= 2
    assert f"1 / {len(all_pages)}" in all_pages[0].extract_text()


def test_palette_matches_tokens():
    import re
    css = open(os.path.join(os.path.dirname(sheet_pdf.__file__), "sheet_tokens.css"), encoding="utf-8").read()
    light = css.split(":root[data-theme=dark]")[0]
    for name, value in sheet_pdf.PALETTE.items():
        token = name.replace("_", "-")
        assert re.search(rf"--{token}:\s*{value}\b", light, re.I), name


def test_palette_is_single_source():
    source = open(sheet_pdf.__file__, encoding="utf-8").read()
    import re
    assert len(re.findall(r"#[0-9a-fA-F]{6}", source)) == len(sheet_pdf.PALETTE)


# ---------- 模仿真實資料（S001〈小手拉大手〉）：段落偵測把整首都標成「橋段 N」 ----------

CE = [0, "maj", 4]          # C/E
D = [2, "maj", 2]
D7 = [2, "7", 2]
G7 = [7, "7", 7]
A_CHORDS = [{0: C, 2: G, 4: AM, 6: EM}, {0: F, 3: C, 5: D, 7: G}, {0: C, 2: AM, 4: F, 6: G}]
A_LOOSE = [{0: CE, 2: G, 4: AM, 6: EM}, {0: F, 3: CE, 5: D7, 7: G7}, {0: C, 2: AM, 4: F, 6: G}]   # 只差低音／七和弦
B_CHORDS = [{0: AM, 2: EM, 4: F, 6: C}, {0: DM, 2: G, 4: C, 6: C}]
B_LOOSE = [{0: AM, 2: EM, 4: F, 6: CE}, {0: DM, 2: G7, 4: C, 6: C}]
HOOK = "我們小手拉大手"


def s001_like(a_lines=6, b_lines=5, a_texts=None, b_texts=None):
    """5 段都叫「橋段 N」：1/3/5 和弦幾乎一樣（只差 C/E、D7 這類），2/4 一樣；每段最後一句都是「我們小手拉大手」。"""
    def texts(n, seed):
        words = "春夏秋冬風雨晴雪山海天地日月星雲花草"
        return [words[(seed + i) % 20] + "天的我們走過那條路" for i in range(n - 1)] + [HOOK]
    rows = [sheet(0)["rows"][0]]
    plan = [(A_CHORDS, a_lines, 1), (B_CHORDS, b_lines, 2), (A_LOOSE, a_lines, 3), (B_LOOSE, b_lines, 4), (A_LOOSE, a_lines, 5)]
    for number, (chords, n, seed) in enumerate(plan, 1):
        rows += section(f"橋段 {number}", texts(n, seed), chords, "bridge")
    return dict(sheet(0), rows=rows)


def test_merge_by_content_not_label():
    groups = groups_of(s001_like()["rows"][1:])
    kinds = [g["type"] for g in groups]
    assert kinds == ["lyric", "lyric", "ref", "ref", "ref"]
    assert groups[0]["label"] == "橋段 1·3·5" and groups[1]["label"] == "橋段 2·4"
    assert groups[2]["master"] is groups[0] and groups[3]["master"] is groups[1]


def test_loose_match_ignores_bass_and_extension_but_prints_first_chords():
    a = {"rows": section("橋段 1", ["一二三四五六七八"] * 3, A_CHORDS)}
    b = {"rows": section("橋段 3", ["一二三四五六七八"] * 3, A_LOOSE)}
    assert not sheet_pdf.same_chords(a, b, False)
    assert sheet_pdf.same_chords(a, b, False, loose=True)
    rows = a["rows"] + b["rows"]
    master = groups_of(rows)[0]
    printed = [cell["chord"] for row in master["tracks"][0]["rows"] for cell in row["cells"] if cell.get("chord")]
    assert CE not in printed and D7 not in printed and G7 not in printed      # 印的是第一段的和弦


def test_loose_match_still_rejects_different_roots():
    a = {"rows": section("橋段 1", ["一二三四五六七八"], [{0: C, 2: G, 4: AM, 6: EM}])}
    b = {"rows": section("橋段 2", ["一二三四五六七八"], [{0: F, 2: D, 4: AM, 6: EM}])}
    assert not sheet_pdf.same_chords(a, b, False, loose=True)


def test_cross_label_merge_names_each_part():
    rows = section("主歌 1", ["小時候你牽我手", "走過長長巷口"]) + section("副歌 1", ["後來我們走遠了", "忘了巷口模樣"])
    groups = groups_of(rows)
    assert groups[0]["label"] == "主歌 1／副歌 1"
    assert [t["numbers"] for t in groups[0]["tracks"]] == [["主1"], ["副1"]]
    assert groups[1]["name"] == "副1"


def test_identical_lines_printed_once_within_merged_section():
    tracks = [{"numbers": ["1"], "rows": section("橋段 1", ["春天", HOOK])},
              {"numbers": ["3"], "rows": section("橋段 3", ["夏天", HOOK])}]
    assert [m for m, _ in sheet_pdf.line_tracks(tracks, 0)] == ["1", "3"]
    assert [m for m, _ in sheet_pdf.line_tracks(tracks, 1)] == [""]          # 「我們小手拉大手」只印一行


def test_s001_like_real_length_fits_in_four_pages(tmp_path):
    """64 句、全部標成「橋段 N」的真實長度歌曲：1/3/5 各 14 句、2/4 各 11 句。"""
    data = s001_like(a_lines=14, b_lines=11)
    assert sum(r["type"] == "lyric" for r in data["rows"]) == 64
    out = sheet_pdf.build_pdf(data, str(tmp_path / "s001.pdf"))
    all_pages = pages(out)
    assert len(all_pages) <= 4
    text = "".join(p.extract_text() for p in all_pages).replace("\n", "").replace(" ", "")
    assert "橋段1·3·5" in text and "橋段2·4" in text


# ---------- 短句併行 ----------

def cells_of(text, chords, bars=()):
    return sheet_pdf.row_cells(lyric_row(text, chords, bars=bars), False)


def test_two_short_lines_share_one_row():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    a, b = cells_of("今天加油", {0: C, 2: G}, {0}), cells_of("今天為我加油", {0: AM, 3: F}, {0})
    packed = sheet_pdf.pack_lines([a, b], font, 250)
    assert len(packed) == 1
    line = sheet_pdf.layout_lines(packed[0], font, 250)[0]
    assert "".join(c["c"] for c in line) == "今天加油今天為我加油"
    assert [c["chord"] for c in line if c["chord"]] == ["C", "G", "Am", "F"]       # 和弦還在各自的字上
    assert [c["c"] for c in line if c["chord"]] == ["今", "加", "今", "我"]
    assert [c["c"] for c in line if c["bar"]] == ["今", "今"]
    gap = next(c for c in line if c.get("gap"))
    second = next(c for c in line if c["chord"] == "Am")
    assert second["x"] >= gap["x"] + sheet_pdf.JOIN_GAP * sheet_pdf.LYRIC_SIZE - 0.01


def test_long_line_stays_alone():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    short, long = cells_of("今天加油", {0: C}), cells_of("小時候你牽著我的手走過", {0: G})
    assert len(sheet_pdf.pack_lines([short, long, short], font, 250)) == 3
    assert len(sheet_pdf.pack_lines([short, None, short], font, 250)) == 3          # 疊行的句子不併


def test_short_lines_not_joined_when_too_wide():
    font = sheet_pdf.register_font(sheet_pdf.find_cjk_font())
    a = cells_of("今天加油吧", {0: [0, "maj7", 4], 2: [7, "sus4", 7], 4: [9, "min7", 9]})
    assert len(sheet_pdf.pack_lines([a, a, a], font, 120)) == 3


SHORTS = ["今天加油", "今天為我加油", "加油加油", "一起走吧", "向前走"]


def s001_with_short_lines():
    """64 句、全部標成「橋段 N」，夾雜 10 句 4～6 字的短句（A 段第 2、3 句，B 段第 3、4 句；重複時歌詞相同）。"""
    data = s001_like(a_lines=14, b_lines=11)
    block, index = None, 0
    for row in data["rows"]:
        if row["type"] != "lyric":
            continue
        if row.get("section"):
            block, index = row["section"], 0
        else:
            index += 1
        a_block = block in ("橋段 1", "橋段 3", "橋段 5")
        if (a_block and index in (1, 2)) or (not a_block and index in (2, 3)):
            text = SHORTS[(index + (0 if a_block else 2)) % len(SHORTS)]
            row["cells"] = lyric_row(text, {0: C if a_block else AM, 2: G if a_block else F}, bars={0})["cells"]
    return data


def test_s001_with_short_lines_fewer_pages(tmp_path):
    data = s001_with_short_lines()
    out = sheet_pdf.build_pdf(data, str(tmp_path / "short.pdf"))
    text = "".join(p.extract_text() for p in pages(out)).replace("\n", "").replace(" ", "")
    assert sum(1 for r in data["rows"] if r["type"] == "lyric" and len(r["cells"]) <= 6) == 10
    assert "今天為我加油" in text
    assert len(pages(out)) <= 4
