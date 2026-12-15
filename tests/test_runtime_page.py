"""執行時載入版譜面（web/public/sheet.html）與舊的 write_page 路徑的測試。"""
import json
import os
import re

import pytest

import sheet_builder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "sheet_sample.json")
COMMITTED = os.path.join(ROOT, "web", "public", "sheet.html")

# 拿掉的控制項：注音／拼音、歌詞時間提早／延後、使用者自存的 YouTube 偏移、首句對拍
REMOVED_IDS = ["ruby", "earlier", "later", "offset", "ytEarlier", "ytLater", "ytOffset", "tapSync"]


@pytest.fixture
def song():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def runtime(tmp_path):
    out = tmp_path / "sheet.html"
    sheet_builder.write_runtime_page(str(out))
    return out.read_text(encoding="utf-8")


def script_of(html):
    """最後一個 <script>（譜面主程式，不含內嵌的 SoundTouch）。"""
    return html.rsplit("<script>", 1)[1]


def test_runtime_page_waits_for_data(runtime):
    assert "let SONG = null;" in runtime
    assert "genpu:load" in runtime
    assert "genpu:ready" in runtime
    assert "genpu:audio-error" in runtime
    assert "genpu:theme" in runtime
    assert "<title>跟譜</title>" in runtime
    assert 'src=""' in runtime


def test_runtime_page_placeholders_resolved(runtime):
    for placeholder in ("__SONG_DATA__", "__AUDIO_SRC__", "__TITLE__", "/*__TOKENS__*/", "/*__SOUNDTOUCH__*/",
                        "<!--__HEAD__-->", "<!--__TOP__-->"):
        assert placeholder not in runtime


def test_runtime_page_checks_origin(runtime):
    script = script_of(runtime)
    assert "e.origin !== location.origin" in script
    assert "e.source !== window.parent" in script


@pytest.mark.parametrize("ident", REMOVED_IDS)
def test_removed_controls_are_gone(runtime, ident):
    assert f'id="{ident}"' not in runtime
    assert f'$("{ident}")' not in runtime


def test_removed_handlers_and_ruby_are_gone(runtime):
    script = script_of(runtime)
    for word in ("showOffset", "setYtOffset", "firstLyric", "state.ruby", "c.zy", "c.py", '"ruby"'):
        assert word not in script
    assert ".zy" not in runtime
    assert "#sheet.ruby" not in runtime
    assert "第一句開始唱了" not in runtime
    assert "調歌詞時間" not in runtime


def test_builtin_lyric_offset_kept(runtime):
    assert re.search(r"offset: 0\.3\b", script_of(runtime))
    # 使用者不能再改，所以也不能從 localStorage 讀回舊的偏移
    keep = re.search(r"const KEEP = \[(.*?)\];", runtime).group(1)
    for key in ('"offset"', '"ytOffset"', '"ruby"'):
        assert key not in keep


def test_kept_controls_still_present(runtime):
    for ident in ("play", "seek", "source", "up", "down", "capo", "suggest", "speed", "pitchOn", "color",
                  "legend", "bars", "simple", "follow", "smaller", "bigger", "theme", "print", "sections",
                  "diagrams", "npLoop", "npPrev", "npNext", "ytPlayer", "ytError"):
        assert f'id="{ident}"' in runtime
    assert "genpu-theme" in runtime
    assert "SoundTouchLib" in runtime


def test_committed_runtime_page_is_up_to_date(runtime):
    with open(COMMITTED, encoding="utf-8") as f:
        assert f.read() == runtime, "請執行 python sheet_builder.py --runtime web/public/sheet.html"


def test_legacy_write_page_still_inlines_data(tmp_path, song):
    out = tmp_path / "legacy.html"
    sheet_builder.write_page(song, "audio.m4a", str(out))
    html = out.read_text(encoding="utf-8")
    assert "let SONG = {" in html
    assert "測試之歌" in html and "天空很藍" not in html  # 歌詞是逐字存的
    assert '"c": "天"' in html
    assert "<title>測試之歌 - 測試歌手</title>" in html
    assert 'src="audio.m4a"' in html
    assert "__SONG_DATA__" not in html and "/*__TOKENS__*/" not in html
    # 歌詞裡的 </ 被跳脫，不會提早結束 <script>
    data_js = html.split("let SONG = ", 1)[1].split(";\n", 1)[0]
    assert "</" not in data_js
    assert "<\\/script>" in data_js
    # 有資料時立刻初始化，不必等 genpu:load
    script = script_of(html)
    assert re.search(r"if \(SONG\) init\(\);", script)


def test_cli_writes_runtime_page(tmp_path):
    import subprocess
    import sys
    out = tmp_path / "x" / "sheet.html"
    subprocess.run([sys.executable, os.path.join(ROOT, "sheet_builder.py"), "--runtime", str(out)], check=True,
                   cwd=ROOT)
    assert "let SONG = null;" in out.read_text(encoding="utf-8")
