from genpu.lyrics.lyrics_fetcher import score


def item(name, duration, lyrics="一行歌詞"):
    return {"trackName": name, "artistName": "某人", "duration": duration, "plainLyrics": lyrics}


def test_歌名相同且長度接近就採用():
    assert score(item("小手拉大手", 246), "小手拉大手", "", 246) >= 4


def test_歌名相同但長度差一倍以上不採用():
    assert score(item("S006", 27), "S006", "", 210) < 3


def test_沒有音檔長度時不做長度檢查():
    assert score(item("S006", 27), "S006", "", None) >= 3


def test_這次沒找到歌詞時刪掉上次留下的錨點檔(tmp_path, monkeypatch):
    from genpu.core import pipeline
    lrc = tmp_path / "S002.lrc"
    lrc.write_text("[00:01.00]舊的", encoding="utf-8")
    monkeypatch.setattr(pipeline, "get_song", lambda *_: {"title": "S006", "artist": ""})
    monkeypatch.setattr(pipeline, "audio_duration", lambda *_: 210)
    monkeypatch.setattr(pipeline, "lrc_path", lambda *_: str(lrc))
    monkeypatch.setattr(pipeline, "fetch_lyrics_synced", lambda *_: (None, "LRCLIB 找不到這首歌", ""))
    assert pipeline.find_lyrics("S002") == (None, "LRCLIB 找不到這首歌")
    assert not lrc.exists()
