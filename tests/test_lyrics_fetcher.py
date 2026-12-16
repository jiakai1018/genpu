from lyrics_fetcher import score


def item(name, duration, lyrics="一行歌詞"):
    return {"trackName": name, "artistName": "某人", "duration": duration, "plainLyrics": lyrics}


def test_歌名相同且長度接近就採用():
    assert score(item("小手拉大手", 246), "小手拉大手", "", 246) >= 4


def test_歌名相同但長度差一倍以上不採用():
    assert score(item("S006", 27), "S006", "", 210) < 3


def test_沒有音檔長度時不做長度檢查():
    assert score(item("S006", 27), "S006", "", None) >= 3
