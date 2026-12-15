"""worker.youtube 的測試：網址解析、標題清理、長度檢查、下載錯誤轉換。"""
import pytest

from worker.errors import JobError
from worker import youtube

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("text", [
    "https://youtu.be/dQw4w9WgXcQ?t=30",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
    "https://youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/watch?feature=share&v=dQw4w9WgXcQ&t=30s",
    "dQw4w9WgXcQ",
])
def test_parse_video_id(text):
    assert youtube.parse_video_id(text) == VID


@pytest.mark.parametrize("text", ["hello", "", None])
def test_parse_video_id_invalid(text):
    assert youtube.parse_video_id(text) is None


@pytest.mark.parametrize("raw,expected", [
    ("周杰倫 Jay Chou【晴天】Official MV", "晴天"),
    ("告五人 Accusefive [愛人錯過 Lyric Video]", "愛人錯過"),
    ("小手拉大手 (Official Music Video)", "小手拉大手"),
    ("晴天", "晴天"),
    ("", ""),
    ("  七里香  ", "七里香"),
    ("七里香 動態歌詞", "七里香"),
    ("周杰倫 Jay Chou 七里香 Official MV", "七里香"),
    ("Official MV", "Official MV"),
    ("【Official MV】", "【Official MV】"),
    ("(Lyrics)", "(Lyrics)"),
    ("【高音質】【動態歌詞】晴天", "晴天"),
    ("【HD】晴天【4K】", "晴天"),
    ("晴天 ft. 某人 (Official Video)", "晴天 ft. 某人"),
    ("晴天 feat. 某人", "晴天 feat. 某人"),
])
def test_clean_title(raw, expected):
    assert youtube.clean_title(raw) == expected


def test_check_duration():
    with pytest.raises(JobError, match="影片超過 10 分鐘，請換一個版本"):
        youtube.check_duration({"duration": 601})
    youtube.check_duration({"duration": 600})


@pytest.mark.parametrize("info", [
    {"duration": 180, "is_live": True},
    {"duration": 180, "live_status": "is_live"},
    {"duration": 180, "live_status": "is_upcoming"},
    {"duration": 180, "live_status": "post_live"},
    {},
    {"duration": None},
    {"duration": 0},
])
def test_check_duration_rejects_live_or_unknown(info):
    """直播或沒有長度的影片會繞過 10 分鐘上限並卡住工作者，一律拒絕。"""
    with pytest.raises(JobError, match="無法確認影片長度"):
        youtube.check_duration(info)


def test_check_duration_allows_finished_live_recording():
    youtube.check_duration({"duration": 300, "live_status": "was_live", "is_live": False})


def test_guess_title_artist_priority():
    info = {"title": "周杰倫 Jay Chou【晴天】Official MV", "track": "Sunny", "artist": "Jay", "uploader": "up"}
    assert youtube.guess_title_artist(info, "我的歌", "我") == ("我的歌", "我")
    assert youtube.guess_title_artist(info, None, None) == ("Sunny", "Jay")
    assert youtube.guess_title_artist({"title": "晴天【Official MV】", "uploader": "up"}, None, None) == ("晴天", "up")
    assert youtube.guess_title_artist({"title": "晴天"}, "", "") == ("晴天", "")


def _fake_ydl(error=None, info=None):
    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            if error:
                raise error
            return info

        def prepare_filename(self, info):
            return info["_filename"]
    FakeYDL.last_opts = []
    orig = FakeYDL.__init__

    def init(self, opts):
        FakeYDL.last_opts.append(opts)
        orig(self, opts)
    FakeYDL.__init__ = init
    return FakeYDL


@pytest.mark.parametrize("msg,expected", [
    ("ERROR: Sign in to confirm you're not a bot", "YouTube 要求登入驗證，請稍後再試"),
    ("ERROR: Private video. Sign in", "影片無法播放（私人或已下架）"),
    ("ERROR: Video unavailable", "影片無法播放（私人或已下架）"),
    ("ERROR: boom\nsecond line", "下載失敗：ERROR: boom"),
])
def test_download_audio_errors(monkeypatch, tmp_path, msg, expected):
    import yt_dlp
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _fake_ydl(error=yt_dlp.utils.DownloadError(msg)))
    with pytest.raises(JobError) as e:
        youtube.download_audio(VID, tmp_path)
    assert str(e.value) == expected


def test_download_audio_returns_path(monkeypatch, tmp_path):
    import yt_dlp
    f = tmp_path / "x.webm"
    f.write_bytes(b"a")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _fake_ydl(info={"_filename": str(f)}))
    assert youtube.download_audio(VID, tmp_path) == f


def test_download_audio_opts(monkeypatch, tmp_path):
    import yt_dlp
    f = tmp_path / "x.webm"
    f.write_bytes(b"a")
    fake = _fake_ydl(info={"_filename": str(f)})
    monkeypatch.setattr(yt_dlp, "YoutubeDL", fake)
    youtube.download_audio(VID, tmp_path)
    opts = fake.last_opts[0]
    assert opts["noplaylist"] is True
    assert opts["format"] == "bestaudio/best"
    assert opts["socket_timeout"] == 30
