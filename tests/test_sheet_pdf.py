"""sheet_pdf 的測試：用合成譜面，不需要音檔。"""
import importlib.util
import os

import pytest

import sheet_pdf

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
    assert sheet_pdf.LYRIC_SIZE >= 16
    assert 12 <= sheet_pdf.CHORD_SIZE < sheet_pdf.LYRIC_SIZE
    assert sheet_pdf.TITLE_SIZE >= 20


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
