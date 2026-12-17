"""F1 上傳驗證（TC1／TC2）：直接測 library.add_song，不使用假函式。"""
import os

import pytest

from genpu.core import library


def make_audio(tmp_path, name="歌.mp3"):
    path = tmp_path / name
    path.write_bytes(b"fake-audio")
    return str(path)


def test_TC1正常上傳時清單多一列且音檔複製到曲庫(tmp_path):
    data = str(tmp_path / "data")
    song_id = library.add_song(make_audio(tmp_path), " 新歌 ", "某人", data)
    songs = library.list_songs(data)
    assert song_id == "S001" and len(songs) == 1
    assert (songs[0]["title"], songs[0]["artist"]) == ("新歌", "某人")
    with open(os.path.join(data, songs[0]["audio_path"]), "rb") as f:
        assert f.read() == b"fake-audio"


def test_TC1連續上傳時編號遞增(tmp_path):
    data = str(tmp_path / "data")
    audio = make_audio(tmp_path)
    assert [library.add_song(audio, title, "", data) for title in ("甲", "乙")] == ["S001", "S002"]
    assert len(library.list_songs(data)) == 2


@pytest.mark.parametrize("name, title, message", [
    ("筆記.txt", "歌", "不支援"),
    ("歌.mp3", "   ", "請填歌名"),
    (None, "歌", "找不到上傳的音檔"),
])
def test_TC2不合法上傳會擋下且清單與音檔不變(tmp_path, name, title, message):
    data = str(tmp_path / "data")
    library.add_song(make_audio(tmp_path, "原有.mp3"), "原有", "", data)
    before = library.list_songs(data)
    path = make_audio(tmp_path, name) if name else str(tmp_path / "不存在.mp3")
    with pytest.raises(ValueError, match=message):
        library.add_song(path, title, "", data)
    assert library.list_songs(data) == before
    assert os.listdir(os.path.join(data, "audio")) == ["S001.mp3"]


def test_TC2超過大小上限會擋下(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "MAX_MB", 0)
    data = str(tmp_path / "data")
    with pytest.raises(ValueError, match="檔案超過"):
        library.add_song(make_audio(tmp_path), "歌", "", data)
    assert library.list_songs(data) == []
