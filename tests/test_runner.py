"""run_job 的測試：FakeStore 加上 monkeypatch 過的 pipeline 與 youtube，不需要重型套件。"""
from pathlib import Path

import pytest

import library
import lyrics_processor
import pipeline
import sheet_builder
from worker import runner, youtube
from worker.errors import JobError

SONG = "11111111-2222-3333-4444-555555555555"


class FakeStore:
    def __init__(self, song=None):
        self.song = song or {"id": SONG, "youtube_id": "abcdefghijk", "title": "", "artist": "", "status": "queued"}
        self.progress_log, self.uploads, self.downloads = [], [], []
        self.finished = self.failed = None

    def progress(self, job_id, text):
        self.progress_log.append(text)

    def get_song(self, song_id):
        return self.song

    def download_audio(self, song_id, dest):
        self.downloads.append(song_id)
        Path(dest).write_bytes(b"audio")
        return Path(dest)

    def upload_audio(self, song_id, path):
        self.uploads.append((song_id, Path(path)))
        return f"{song_id}.m4a"

    def finish(self, job, song_fields):
        self.finished = song_fields

    def fail(self, job, message):
        self.failed = message


@pytest.fixture
def env(tmp_path, monkeypatch):
    calls = {"yt_download": 0, "chords": [], "lyrics": [], "process": 0}

    def yt_download(video_id, out_dir):
        calls["yt_download"] += 1
        path = Path(out_dir) / f"{video_id}.webm"
        path.write_bytes(b"x")
        Path(out_dir, f"{video_id}.webm.part").write_bytes(b"y")
        return path

    def process_song(song_id, *a, **kw):
        calls["process"] += 1
        d = tmp_path
        (d / "separated").mkdir(exist_ok=True)
        (d / "separated" / f"{song_id}_vocals.wav").write_bytes(b"v")
        (d / "play").mkdir(exist_ok=True)
        (d / "play" / f"{song_id}.m4a").write_bytes(b"p")
        cb = kw.get("progress")
        if cb:
            cb(0.05, desc="分離人聲與伴奏（Demucs）…")
        return "x.html", []

    monkeypatch.setattr(youtube, "fetch_info", lambda vid: {"duration": 180, "title": "歌名", "uploader": "歌手"})
    monkeypatch.setattr(youtube, "download_audio", yt_download)
    monkeypatch.setattr(pipeline, "process_song", process_song)
    monkeypatch.setattr(pipeline, "run_chords", lambda sid, method="deep", use_vote=False: calls["chords"].append((method, use_vote)) or [])
    monkeypatch.setattr(pipeline, "find_lyrics", lambda sid, t=None, a=None: ("找到的歌詞", "LRCLIB"))
    monkeypatch.setattr(lyrics_processor, "process_lyrics", lambda *a: calls["lyrics"].append(a))
    data = {"rows": [{"type": "lyric", "cells": [{"c": "你好"}, {"c": "世界"}]}, {"type": "bar", "cells": []}]}
    monkeypatch.setattr(sheet_builder, "sheet_data", lambda sid, d: (data, str(tmp_path / "play" / f"{sid}.m4a")))
    monkeypatch.setattr(sheet_builder, "play_path", lambda sid, d, audio: audio)
    return tmp_path, calls


def job(kind="new", **params):
    return {"id": 7, "song_id": SONG, "kind": kind, "params": params}


def test_new_job_success(env):
    tmp, calls = env
    store = FakeStore()
    runner.run_job(job(), store, tmp)
    assert store.failed is None
    f = store.finished
    assert f["status"] == "done" and f["yt_offset"] == 0
    assert "你好世界" in f["search_text"] and "歌名" in f["search_text"]
    assert f["duration_s"] == 180 and f["audio_path"] == f"{SONG}.m4a"
    assert len(store.uploads) == 1
    assert runner.audio_files(SONG, tmp) == []
    assert library.get_song(SONG, str(tmp))["youtube"] == "abcdefghijk"


def test_new_job_failure_cleans_audio(env, monkeypatch):
    tmp, _ = env

    def boom(song_id, *a, **kw):
        (tmp / "separated").mkdir(exist_ok=True)
        (tmp / "separated" / f"{song_id}_vocals.wav").write_bytes(b"v")
        raise RuntimeError("x")

    monkeypatch.setattr(pipeline, "process_song", boom)
    store = FakeStore()
    runner.run_job(job(), store, tmp)
    assert store.failed == "處理失敗：RuntimeError"
    assert store.finished is None
    assert runner.audio_files(SONG, tmp) == []


def test_too_long(env, monkeypatch):
    tmp, calls = env
    monkeypatch.setattr(youtube, "fetch_info", lambda vid: {"duration": 601})
    store = FakeStore()
    runner.run_job(job(), store, tmp)
    assert store.failed == "影片超過 10 分鐘，請換一個版本"
    assert calls["yt_download"] == 0


def test_new_job_user_hints_win_over_guess(env):
    """submit_song 寫的是 title_hint／artist_hint；使用者填的歌名歌手要優先，finish 不能蓋成猜測值。"""
    tmp, _ = env
    store = FakeStore()
    runner.run_job(job(title_hint="我填的歌名", artist_hint="我填的歌手"), store, tmp)
    assert store.failed is None
    f = store.finished
    assert f["title"] == "我填的歌名" and f["artist"] == "我填的歌手"
    assert f["search_text"].startswith("我填的歌名\n我填的歌手\n")
    assert library.get_song(SONG, str(tmp))["title"] == "我填的歌名"


def test_new_job_null_hints_fall_back_to_guess(env):
    tmp, _ = env
    store = FakeStore()
    runner.run_job(job(title_hint=None, artist_hint=None), store, tmp)
    assert store.finished["title"] == "歌名" and store.finished["artist"] == "歌手"


def _local_data(tmp):
    (tmp / "lyrics").mkdir(exist_ok=True)
    (tmp / "lyrics" / f"{SONG}_words.json").write_text("[]")
    (tmp / "chords").mkdir(exist_ok=True)
    (tmp / "chords" / f"{SONG}.csv").write_text("x")


def test_rechord_uses_storage_audio(env):
    tmp, calls = env
    _local_data(tmp)
    store = FakeStore({"id": SONG, "youtube_id": None, "title": "T", "artist": "A"})
    runner.run_job(job("rechord", method="deep", use_vote=True), store, tmp)
    assert calls["yt_download"] == 0 and store.downloads == [SONG]
    assert calls["chords"] == [("deep", True)]
    assert store.uploads == []
    assert store.finished["status"] == "done"
    assert runner.audio_files(SONG, tmp) == []


def test_realign_finds_lyrics_when_empty(env):
    tmp, calls = env
    _local_data(tmp)
    store = FakeStore({"id": SONG, "youtube_id": None, "title": "T", "artist": "A"})
    runner.run_job(job("realign", lyrics="", model_size=""), store, tmp)
    assert calls["lyrics"] == [(SONG, "找到的歌詞", str(tmp), "medium")]
    assert store.finished["status"] == "done"


def test_reprocess_runs_full_without_youtube(env):
    tmp, calls = env
    store = FakeStore({"id": SONG, "youtube_id": "abcdefghijk", "title": "T", "artist": "A"})
    runner.run_job(job("reprocess"), store, tmp)
    assert calls["process"] == 1 and calls["yt_download"] == 0 and store.downloads == [SONG]


def test_progress_order(env):
    tmp, _ = env
    store = FakeStore()
    runner.run_job(job(), store, tmp)
    assert store.progress_log == ["查詢影片資訊", "下載音訊", "分離人聲與伴奏", "歌詞", "和弦", "排版", "上傳"]


def test_audio_files_matches_part_files(tmp_path):
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / f"{SONG}.webm.part").write_bytes(b"")
    (tmp_path / "audio" / f"{SONG}.f251.webm.part").write_bytes(b"")
    (tmp_path / "audio" / "other.mp3").write_bytes(b"")
    assert len(runner.audio_files(SONG, tmp_path)) == 2


def test_jobs_error_message_passthrough(env, monkeypatch):
    tmp, _ = env
    monkeypatch.setattr(youtube, "download_audio", lambda *a: (_ for _ in ()).throw(JobError("下載失敗：x")))
    store = FakeStore()
    runner.run_job(job(), store, tmp)
    assert store.failed == "下載失敗：x"


def _poison_finish(store):
    def boom(*a, **k):
        raise AssertionError("finish 不該被呼叫")
    store.finish = boom


def test_partial_download_cleaned_on_failure(env, monkeypatch):
    tmp, _ = env

    def partial_then_raise(video_id, out_dir):
        Path(out_dir, f"{video_id}.webm.part").write_bytes(b"y")
        Path(out_dir, f"{video_id}.f251.webm").write_bytes(b"y")
        raise RuntimeError("斷線")

    monkeypatch.setattr(youtube, "download_audio", partial_then_raise)
    store = FakeStore()
    runner.run_job(job(), store, tmp)
    assert store.failed == "處理失敗：RuntimeError"
    assert [p for p in tmp.rglob("*") if p.is_file()] == []
    assert runner.audio_files(SONG, tmp) == []


def test_rechord_missing_lyrics_fails_without_overwrite(env):
    tmp, calls = env
    (tmp / "chords").mkdir()
    (tmp / "chords" / f"{SONG}.csv").write_text("x")
    store = FakeStore({"id": SONG, "youtube_id": None, "title": "T", "artist": "A"})
    _poison_finish(store)
    runner.run_job(job("rechord", method="deep"), store, tmp)
    assert store.failed == "找不到這首歌先前的歌詞/和弦資料，請改用重新轉譜"
    assert store.downloads == [] and calls["chords"] == []


def test_realign_missing_chords_fails_without_overwrite(env):
    tmp, calls = env
    (tmp / "lyrics").mkdir()
    (tmp / "lyrics" / f"{SONG}_words.json").write_text("[]")
    store = FakeStore({"id": SONG, "youtube_id": None, "title": "T", "artist": "A"})
    _poison_finish(store)
    runner.run_job(job("realign", lyrics="歌詞"), store, tmp)
    assert store.failed == "找不到這首歌先前的歌詞/和弦資料，請改用重新轉譜"
    assert store.downloads == [] and calls["lyrics"] == []
