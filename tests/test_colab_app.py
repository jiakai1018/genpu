import csv
import html
import os

import pytest

import colab_app

FIELDS = ["song_id", "title", "artist", "source", "audio_path", "license", "youtube", "yt_offset"]


def make_library(tmp_path, songs, ready=()):
    with open(tmp_path / "songs.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for song_id, title, artist in songs:
            writer.writerow({"song_id": song_id, "title": title, "artist": artist, "source": "upload",
                             "audio_path": "", "license": "", "youtube": "", "yt_offset": ""})
    os.makedirs(tmp_path / "chords", exist_ok=True)
    for song_id in ready:
        (tmp_path / "chords" / f"{song_id}.csv").write_text("start,end,chord\n0,1,C\n", encoding="utf-8")
    return str(tmp_path)


def test_空曲庫回空列表(tmp_path):
    assert colab_app.library_rows(str(tmp_path)) == []


def test_有譜的歌標可用_沒譜的標尚未處理(tmp_path):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹"), ("S002", "新歌", "某人")], ready=["S001"])
    rows = colab_app.library_rows(data)
    assert [r[3] for r in rows] == ["可用", "尚未處理"]
    assert rows[0][:3] == ["S001", "小手拉大手", "梁靜茹"]


def test_關鍵字找得到歌名(tmp_path):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹"), ("S002", "別的歌", "某人")], ready=["S001", "S002"])
    assert [r[0] for r in colab_app.library_rows(data, "小手拉大手")] == ["S001"]
    assert [r[0] for r in colab_app.library_rows(data, "拉大")] == ["S001"]


def test_簡體關鍵字找得到繁體歌手(tmp_path):
    pytest.importorskip("opencc")
    data = make_library(tmp_path, [("S001", "甲", "梁靜茹"), ("S002", "乙", "某人")], ready=["S001", "S002"])
    assert [r[0] for r in colab_app.library_rows(data, "梁静茹")] == ["S001"]


def test_歌手也能搜(tmp_path):
    data = make_library(tmp_path, [("S001", "甲", "周杰倫"), ("S002", "乙", "陳奕迅")], ready=["S001", "S002"])
    assert [r[0] for r in colab_app.library_rows(data, "陳奕迅")] == ["S002"]


def test_iframe_換成對外網址前綴(tmp_path, monkeypatch):
    data = make_library(tmp_path, [("S001", "甲", "乙")], ready=["S001"])
    page = tmp_path / "S001_web.html"
    page.write_text('<audio id="player" preload="auto" src="/gradio_api/file=x.m4a"></audio>', encoding="utf-8")
    monkeypatch.setattr(colab_app, "build_sheet", lambda song_id, data_dir: str(page))
    frame = html.unescape(colab_app.sheet_frame("S001", data, "https://a.example"))
    assert 'src="https://a.example/gradio_api/file=' in frame
    assert 'src="/gradio_api/file=' not in frame
    assert frame.startswith("<iframe")


def test_沒譜面資料時回提示(tmp_path):
    data = make_library(tmp_path, [("S001", "甲", "乙")])
    assert "尚未處理" in colab_app.sheet_frame("S001", data)
