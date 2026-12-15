"""YouTube 工具：解析影片 ID、查資訊與長度、清理標題、下載音訊。"""
import re
from pathlib import Path

import library
from worker.errors import JobError

# 標題裡要拿掉的宣傳字樣
_NOISE = re.compile(
    r"official\s*(?:music\s*video|lyric\s*video|audio|video|mv)?|lyrics?\s*video|lyrics?|music\s*video"
    r"|\bmv\b|動態歌詞|歌詞版|高音質|高畫質|官方(?:完整)?版?|\bhd\b|\b4k\b",
    re.I,
)
_BRACKETS = re.compile(r"[【\[]([^】\]]*)[】\]]")
_PARENS = re.compile(r"[(（][^)）]*[)）]")
# 開頭「中文名 英文名」的歌手名稱，後面還要有歌名
_FEAT = re.compile(r"\b(?:ft|feat|featuring)\b\.?", re.I)
_ARTIST_PREFIX = re.compile(r"^[一-鿿·]+\s+[A-Za-z][A-Za-z.\-']*(?:\s+[A-Za-z][A-Za-z.\-']*)*\s+(?=\S)")


def parse_video_id(text):
    """從網址或 11 碼 ID 取出影片 ID；解析不到回傳 None。"""
    return library.youtube_id(text) or None


def fetch_info(video_id):
    """不下載，只查影片資訊。"""
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)


_LIVE_STATUSES = ("is_live", "is_upcoming", "post_live")


def check_duration(info, limit_s=600):
    """直播、尚未結束處理的直播或查不到長度就拋出 JobError（否則會繞過上限並卡住工作者）；超過上限也拋出。"""
    duration = info.get("duration")
    if info.get("is_live") or info.get("live_status") in _LIVE_STATUSES or not duration or duration <= 0:
        raise JobError("無法確認影片長度（可能是直播），請換一個影片")
    if duration > limit_s:
        raise JobError("影片超過 10 分鐘，請換一個版本")


def _strip_noise(text):
    text = _PARENS.sub(lambda m: "" if _NOISE.search(m.group(0)) else m.group(0), text)
    return re.sub(r"\s+", " ", _NOISE.sub("", text)).strip(" -|·　")


def clean_title(raw):
    """把影片標題清成歌名：優先取【】／[] 內的文字，否則去掉宣傳字樣與開頭的歌手名。"""
    raw = (raw or "").strip()
    for inner in _BRACKETS.findall(raw):
        cleaned = _strip_noise(inner)
        if cleaned:
            return cleaned
    text = _strip_noise(_BRACKETS.sub(" ", raw))
    if not _FEAT.search(text):
        text = _ARTIST_PREFIX.sub("", text).strip()
    return text or raw


def guess_title_artist(info, title_hint, artist_hint):
    """歌名與歌手：使用者提示優先，其次 yt-dlp 的 track/artist，最後由標題與上傳者推測。"""
    title = title_hint or info.get("track") or clean_title(info.get("title", ""))
    artist = artist_hint or info.get("artist") or info.get("uploader", "") or ""
    return title, artist


def download_audio(video_id, out_dir):
    """下載最佳音訊到 out_dir，回傳實際檔案路徑。"""
    import yt_dlp
    out_dir = Path(out_dir)
    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "socket_timeout": 30,
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
            path = Path(ydl.prepare_filename(info))
    except yt_dlp.utils.DownloadError as e:
        msg = str(e)
        if "Sign in to confirm" in msg:
            raise JobError("YouTube 要求登入驗證，請稍後再試") from e
        if "Private video" in msg or "Video unavailable" in msg:
            raise JobError("影片無法播放（私人或已下架）") from e
        raise JobError("下載失敗：" + (msg.splitlines() or [""])[0]) from e
    if not path.exists():
        found = sorted(out_dir.glob(f"{video_id}.*"))
        if not found:
            raise JobError("下載失敗：找不到下載的檔案")
        path = found[0]
    return path
