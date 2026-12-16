"""sheet_builder.write_page 產生的單機譜面頁：資料直接內嵌、載入後立刻初始化。"""
import json
import os
import re

import pytest

from genpu.sheet import sheet_builder
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "sheet_sample.json")


@pytest.fixture
def song():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def script_of(html):
    """最後一個 <script>（譜面主程式，不含內嵌的 SoundTouch）。"""
    return html.rsplit("<script>", 1)[1]


def test_write_page_inlines_data(tmp_path, song):
    out = tmp_path / "page.html"
    sheet_builder.write_page(song, "audio.m4a", str(out))
    html = out.read_text(encoding="utf-8")
    assert "let SONG = {" in html
    assert "測試之歌" in html and "天空很藍" not in html  # 歌詞是逐字存的
    assert '"c": "天"' in html
    assert "<title>測試之歌 - 測試歌手</title>" in html
    assert 'src="audio.m4a"' in html
    for placeholder in ("__SONG_DATA__", "__AUDIO_SRC__", "__TITLE__", "/*__TOKENS__*/", "/*__SOUNDTOUCH__*/",
                        "<!--__HEAD__-->", "<!--__TOP__-->"):
        assert placeholder not in html
    # 歌詞裡的 </ 被跳脫，不會提早結束 <script>
    data_js = html.split("let SONG = ", 1)[1].split(";\n", 1)[0]
    assert "</" not in data_js
    assert "<\\/script>" in data_js
    assert re.search(r"if \(SONG\) init\(\);", script_of(html))


def test_write_page_keeps_player_features(tmp_path, song):
    out = tmp_path / "page.html"
    sheet_builder.write_page(song, "audio.m4a", str(out))
    html = out.read_text(encoding="utf-8")
    # 播放、轉調（up/down）、Capo、建議 Capo、調速、按法圖、段落、深色模式等控制項
    for ident in ("player", "sheet", "play", "seek", "up", "down", "capo", "suggest", "speed", "pitchOn", "color",
                  "legend", "bars", "simple", "follow", "smaller", "bigger", "theme", "print", "sections",
                  "diagrams", "npLoop", "npPrev", "npNext"):
        assert f'id="{ident}"' in html, ident
    assert "SoundTouchLib" in html
    assert re.search(r"offset: 0\.3\b", script_of(html))


def test_卡啦OK平滑掃色與手機播放畫面可點選捲動(tmp_path, song):
    out = tmp_path / "page.html"
    sheet_builder.write_page(song, "audio.m4a", str(out))
    html = out.read_text(encoding="utf-8")
    js = script_of(html)
    # 卡啦 OK 漸層掃色樣式與結束時間屬性
    assert "background-clip: text" in html and "-webkit-background-clip: text" in html
    assert "var(--p" in html
    assert 'data-e="' in js
    assert "setKaraoke" in js
    # 手機播放畫面可捲動、可點選跳播，且 npBand 有快取避免每幀重繪
    assert "overflow-y: auto" in html
    assert "npBandKey" in js
    assert "buildNpLyrics" in js
    assert 'closest(".ln[data-start]")' in js


def test_介面不使用類emoji符號_改用單色SVG圖示(tmp_path, song):
    out = tmp_path / "page.html"
    sheet_builder.write_page(song, "audio.m4a", str(out))
    html = out.read_text(encoding="utf-8")
    for sym in ("⏮", "⏭", "▶", "⚙", "ⓘ", "⟳", "⇆", "♪"):
        assert sym not in html, f"不應包含可能被手機轉成 emoji 的符號：{sym}"
    for ident in ("play", "settingsBtn", "npClose", "npPrev", "npPlay", "npNext", "npLoop"):
        m = re.search(rf'id="{ident}"[^>]*>.*?</button>', html, re.S)
        assert m and "<svg" in m.group(0), f"按鈕 {ident} 應使用單色 SVG 圖示"
