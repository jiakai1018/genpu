"""
library.py — 歌曲庫（F1）：上傳的音檔存到 data/audio/，清單寫在 data/songs.csv

songs.csv 欄位：song_id, title, artist, source, audio_path, license, youtube, yt_offset
（前 6 欄與報告約定相同；youtube＝YouTube 影片 ID，yt_offset＝影片比音檔晚幾秒開始唱）
"""

import csv
import json
import os
import re
import shutil

FIELDS = ["song_id", "title", "artist", "source", "audio_path", "license", "youtube", "yt_offset"]
AUDIO_TYPES = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac")
MAX_MB = 50


def songs_path(data_dir):
    return os.path.join(data_dir, "songs.csv")


def list_songs(data_dir="data"):
    path = songs_path(data_dir)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return [{field: (row.get(field) or "") for field in FIELDS} for row in csv.DictReader(f)]


def write_songs(songs, data_dir="data"):
    os.makedirs(data_dir, exist_ok=True)
    temporary = songs_path(data_dir) + ".tmp"
    with open(temporary, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for song in songs:
            writer.writerow({field: song.get(field, "") for field in FIELDS})
    os.replace(temporary, songs_path(data_dir))


def get_song(song_id, data_dir="data"):
    return next((song for song in list_songs(data_dir) if song["song_id"] == song_id), None)


def update_song(song_id, data_dir="data", **fields):
    songs = list_songs(data_dir)
    for song in songs:
        if song["song_id"] == song_id:
            song.update({k: ("" if v is None else str(v)) for k, v in fields.items() if k in FIELDS})
    write_songs(songs, data_dir)


def youtube_id(text):
    """從各種 YouTube 網址抓出 11 碼影片 ID：watch?v=、youtu.be/、shorts/、embed/，或直接貼 ID。"""
    text = (text or "").strip()
    match = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})", text)
    if match:
        return match.group(1)
    return text if re.fullmatch(r"[A-Za-z0-9_-]{11}", text) else ""


def add_song(file_path, title, artist="", data_dir="data", youtube=""):
    """檢查檔案 → 給新編號 → 複製到 data/audio/ → 寫進 songs.csv。回傳 song_id。"""
    if not title or not title.strip():
        raise ValueError("請填歌名")
    if not file_path or not os.path.exists(file_path):
        raise ValueError("找不到上傳的音檔")
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in AUDIO_TYPES:
        raise ValueError(f"不支援 {ext} 檔，請上傳 {'、'.join(AUDIO_TYPES)}")
    if os.path.getsize(file_path) > MAX_MB * 1024 * 1024:
        raise ValueError(f"檔案超過 {MAX_MB} MB")

    songs = list_songs(data_dir)
    numbers = [int(s["song_id"][1:]) for s in songs if s["song_id"][1:].isdigit()]
    song_id = f"S{(max(numbers) + 1) if numbers else 1:03d}"

    audio_dir = os.path.join(data_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    audio_path = os.path.join(audio_dir, song_id + ext)
    shutil.copy(file_path, audio_path)

    songs.append({"song_id": song_id, "title": title.strip(), "artist": (artist or "").strip() or "未填",
                  "source": "upload", "audio_path": os.path.relpath(audio_path, data_dir),
                  "license": "使用者上傳，僅供個人練習", "youtube": youtube_id(youtube), "yt_offset": ""})
    write_songs(songs, data_dir)
    return song_id


def delete_song(song_id, data_dir="data", backup_audio_dir=None):
    """安全移除一首歌：從 songs.csv 移出（先備份），並將所有相關檔案移入 data/_trash/（不直接永久刪除）。
    若提供 backup_audio_dir，移除前會先複製一份原始音檔到該資料夾。回傳回收區資料夾路徑。"""
    import time
    songs = list_songs(data_dir)
    target = next((s for s in songs if s["song_id"] == song_id), None)
    if target is None:
        raise KeyError(f"曲庫裡找不到 {song_id}")

    ts = int(time.time())
    if backup_audio_dir and target.get("audio_path"):
        src_audio = os.path.join(data_dir, target["audio_path"])
        if os.path.exists(src_audio):
            os.makedirs(backup_audio_dir, exist_ok=True)
            ext = os.path.splitext(src_audio)[1]
            safe_title = re.sub(r'[\\/:*?"<>|\r\n]+', "", (target.get("title") or "").strip())
            dst_name = f"{song_id}_{safe_title}{ext}" if safe_title else f"{song_id}{ext}"
            shutil.copy2(src_audio, os.path.join(backup_audio_dir, dst_name))

    csv_path = songs_path(data_dir)
    if os.path.exists(csv_path):
        shutil.copy2(csv_path, f"{csv_path}.bak_{ts}")

    trash_dir = os.path.join(data_dir, "_trash", f"{ts}_{song_id}")
    os.makedirs(trash_dir, exist_ok=True)
    pattern = re.compile(rf"^{re.escape(song_id)}([._].*)$")
    for sub in ("audio", "separated", "lyrics", "chords", "play", "final", "sheets", "pdf"):
        folder = os.path.join(data_dir, sub)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if pattern.match(name):
                dst_sub = os.path.join(trash_dir, sub)
                os.makedirs(dst_sub, exist_ok=True)
                shutil.move(os.path.join(folder, name), os.path.join(dst_sub, name))

    write_songs([s for s in songs if s["song_id"] != song_id], data_dir)
    return trash_dir


def song_summary(song, data_dir="data"):
    """歌曲庫卡片要用的資料：調性、和弦種類數、歌詞全文（搜尋用）、有沒有譜。"""
    song_id = song["song_id"]
    summary = {"key": "", "chords": 0, "lyrics": "", "ready": False}
    chords_path = os.path.join(data_dir, "chords", f"{song_id}.csv")
    if os.path.exists(chords_path):
        with open(chords_path, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        names = {r["chord"] for r in rows if r.get("chord") not in ("", "N")}
        summary["chords"] = len(names)
        summary["key"] = rows[0].get("key", "") if rows else ""
        summary["ready"] = True
    words_path = os.path.join(data_dir, "lyrics", f"{song_id}_words.json")
    if os.path.exists(words_path):
        with open(words_path, encoding="utf-8") as f:
            summary["lyrics"] = "\n".join(line.get("text", "") for line in json.load(f))
    return summary
