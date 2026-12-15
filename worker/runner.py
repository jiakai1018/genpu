"""工作執行器：依工作種類跑現有流程，結束後一定清掉暫存音訊。"""
import os
import shutil
import tempfile
import traceback
from pathlib import Path

import library
import lyrics_processor
import pipeline
import sheet_builder
from worker import youtube
from worker.errors import JobError

STAGES = ["查詢影片資訊", "下載音訊", "分離人聲與伴奏", "歌詞", "和弦", "排版", "上傳"]


def audio_files(song_id, data_dir):
    """這首歌佔用磁碟的暫存音訊：audio/<id>.*（含 yt-dlp 的 .part）、separated/<id>_*、play/<id>.m4a。"""
    data_dir = Path(data_dir)
    found = []
    for pattern in (f"audio/{song_id}.*", f"separated/{song_id}_*", f"play/{song_id}.m4a"):
        found += sorted(data_dir.glob(pattern))
    return list(dict.fromkeys(found))


def _cleanup(song_id, data_dir, extra_dirs=()):
    for extra in extra_dirs:
        shutil.rmtree(extra, ignore_errors=True)
    for path in audio_files(song_id, data_dir):
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            traceback.print_exc()


def _search_text(title, artist, rows):
    lines = [sheet_builder.lyric_of(row) for row in rows if row.get("type") == "lyric"]
    return "\n".join([title or "", artist or ""] + [line for line in lines if line])


def _stage_of(text):
    """把 process_song 的進度文字對應到階段名稱。"""
    for key, stage in (("分離", "分離人聲與伴奏"), ("歌詞", "歌詞"), ("和弦", "和弦"), ("排版", "排版")):
        if key in text:
            return stage
    return None


class _Progress:
    """只往前報：同一階段不重複，也不倒退。"""

    def __init__(self, store, job):
        self.store, self.job, self.index = store, job, -1

    def to(self, stage):
        position = STAGES.index(stage)
        if position > self.index:
            self.index = position
            self.store.progress(self.job["id"], stage)

    def through(self, stage):
        for name in STAGES[:STAGES.index(stage) + 1]:
            self.to(name)

    def callback(self, value, desc=""):
        stage = _stage_of(desc)
        if stage:
            self.to(stage)


def _prepare_song(song_id, song, data_dir, audio_path, youtube_id=""):
    library.register_song(song_id, str(audio_path), song.get("title") or song_id, song.get("artist") or "",
                          youtube=youtube_id, yt_offset=0, data_dir=str(data_dir))


def _fetch_from_storage(store, song_id, data_dir):
    dest = Path(data_dir) / "audio" / f"{song_id}.m4a"
    dest.parent.mkdir(parents=True, exist_ok=True)
    return store.download_audio(song_id, dest)


def _sheet_fields(song_id, data_dir, title, artist):
    data, audio = sheet_builder.sheet_data(song_id, str(data_dir))
    fields = {"sheet": data, "search_text": _search_text(title, artist, data["rows"]), "status": "done"}
    return fields, data, audio


def _run_new(job, store, data_dir, song_id, prog, temp_dirs):
    song = store.get_song(song_id)
    params = job.get("params") or {}
    video_id = song.get("youtube_id")
    prog.to("查詢影片資訊")
    info = youtube.fetch_info(video_id)
    youtube.check_duration(info)
    title, artist = youtube.guess_title_artist(info, params.get("title") or "", params.get("artist") or "")
    prog.to("下載音訊")
    audio_dir = Path(data_dir) / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(data_dir) / "tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"job{job['id']}_", dir=tmp_root))
    temp_dirs.append(tmp_dir)
    path = youtube.download_audio(video_id, tmp_dir)
    path = _rename_to_song_id(path, song_id, audio_dir)
    library.register_song(song_id, str(path), title, artist, youtube=video_id, yt_offset=0, data_dir=str(data_dir))
    prog.to("分離人聲與伴奏")
    pipeline.process_song(song_id, auto_lyrics=True, progress=prog.callback)
    prog.through("排版")
    fields, _, audio = _sheet_fields(song_id, data_dir, title, artist)
    prog.to("上傳")
    play = sheet_builder.play_path(song_id, str(data_dir), audio)
    storage_path = store.upload_audio(song_id, Path(play))
    fields.update(title=title, artist=artist, duration_s=_duration(info), audio_path=storage_path, yt_offset=0)
    return fields


def _duration(info):
    value = info.get("duration")
    return int(round(value)) if value else None


def _rename_to_song_id(path, song_id, audio_dir):
    """下載檔以影片 ID 命名，放在暫存目錄；搬進 audio/ 並改成歌曲編號，清理和 audio_files() 才找得到。"""
    path = Path(path)
    target = Path(audio_dir) / (song_id + path.suffix)
    os.replace(path, target)
    return target


def _require_local(kind, song_id, data_dir):
    """重辨和弦／重新對齊要用先前存在本機的中介檔；缺了就在做任何事之前失敗，避免覆蓋好的譜。"""
    data_dir = Path(data_dir)
    lyrics = [data_dir / "lyrics" / f"{song_id}_words.json", data_dir / "lyrics" / f"{song_id}.srt"]
    chords = [data_dir / "chords" / f"{song_id}.csv"]
    if kind == "rechord":
        ok = any(p.exists() for p in lyrics)
    elif kind == "realign":
        ok = all(p.exists() for p in chords)
    else:
        ok = True
    if not ok:
        raise JobError("找不到這首歌先前的歌詞/和弦資料，請改用重新轉譜")


def _run_existing(job, store, data_dir, song_id, prog):
    kind = job["kind"]
    _require_local(kind, song_id, data_dir)
    song = store.get_song(song_id)
    params = job.get("params") or {}
    prog.to("下載音訊")
    path = _fetch_from_storage(store, song_id, data_dir)
    _prepare_song(song_id, song, data_dir, path, song.get("youtube_id") or "")
    title, artist = song.get("title") or "", song.get("artist") or ""
    if kind == "rechord":
        prog.to("和弦")
        pipeline.run_chords(song_id, params.get("method") or "deep", params.get("use_vote", False))
    elif kind == "realign":
        prog.to("歌詞")
        lyrics = params.get("lyrics") or None
        if not lyrics:
            lyrics, _ = pipeline.find_lyrics(song_id, title, artist)
        lyrics_processor.process_lyrics(song_id, lyrics, str(data_dir), params.get("model_size") or "medium")
    else:
        prog.to("分離人聲與伴奏")
        pipeline.process_song(song_id, auto_lyrics=True, progress=prog.callback)
    prog.through("排版")
    fields, _, _ = _sheet_fields(song_id, data_dir, title, artist)
    return fields


def run_job(job, store, data_dir):
    data_dir = Path(data_dir)
    song_id = str(job["song_id"])
    prog = _Progress(store, job)
    temp_dirs = []
    try:
        if job["kind"] == "new":
            fields = _run_new(job, store, data_dir, song_id, prog, temp_dirs)
        else:
            fields = _run_existing(job, store, data_dir, song_id, prog)
        store.finish(job, fields)
    except JobError as error:
        store.fail(job, str(error))
    except Exception as error:
        traceback.print_exc()
        store.fail(job, "處理失敗：" + type(error).__name__)
    finally:
        _cleanup(song_id, data_dir, temp_dirs)
