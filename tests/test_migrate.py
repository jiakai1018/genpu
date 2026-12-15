"""migrate_to_supabase 測試：用假的 supabase client 與 store，不連網。"""
import csv
from pathlib import Path

import pytest

import library
import migrate_to_supabase as mig
import sheet_builder


class FakeQuery:
    def __init__(self, db, name):
        self.db, self.name = db, name
        self.op, self.payload, self.filters = "select", None, []

    def select(self, *_):
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def is_(self, key, value):
        self.filters.append((key, None if value == "null" else value))
        return self

    def execute(self):
        rows = self.db.setdefault(self.name, [])
        match = [r for r in rows if all(r.get(k) == v for k, v in self.filters)]
        if self.op == "insert":
            row = {"id": f"uuid-{len(rows) + 1}", **self.payload}
            rows.append(row)
            self.db.setdefault("log", []).append(("insert", dict(self.payload)))
            return type("R", (), {"data": [row]})
        if self.op == "update":
            for r in match:
                r.update(self.payload)
            self.db.setdefault("log", []).append(("update", dict(self.payload)))
            return type("R", (), {"data": match})
        return type("R", (), {"data": [dict(r) for r in match]})


class FakeClient:
    def __init__(self):
        self.db = {}

    def table(self, name):
        return FakeQuery(self.db, name)

    @property
    def songs(self):
        return self.db.get("songs", [])


class FakeStore:
    def __init__(self):
        self.uploads = []

    def upload_audio(self, song_id, path):
        self.uploads.append((song_id, Path(path)))
        return f"{song_id}.m4a"


@pytest.fixture
def env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with open(data_dir / "songs.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=library.FIELDS)
        w.writeheader()
        w.writerow({"song_id": "S001", "title": "晴天", "artist": "周杰倫", "audio_path": "audio/S001.mp3",
                    "youtube": "abcdefghijk", "yt_offset": "1.5"})
        w.writerow({"song_id": "S002", "title": "無名", "artist": "某人", "audio_path": "audio/S002.mp3"})

    def fake_sheet_data(song_id, d):
        return {"song_id": song_id, "rows": [{"type": "lyric", "words": []}]}, str(data_dir / f"{song_id}.mp3")

    monkeypatch.setattr(sheet_builder, "sheet_data", fake_sheet_data)
    monkeypatch.setattr(sheet_builder, "play_path", lambda sid, d, a: str(data_dir / f"{sid}.m4a"))
    monkeypatch.setattr(sheet_builder, "lyric_of", lambda row: "你好世界")
    return data_dir, FakeClient(), FakeStore()


def test_migrate_rows_and_upload(env):
    data_dir, client, store = env
    results = mig.migrate(data_dir, client, store)
    assert len(results) == 2 and results[0].startswith("S001 晴天：已新增")
    s1, s2 = client.songs
    assert s1["youtube_id"] == "abcdefghijk" and s1["yt_offset"] == 1.5 and s1["status"] == "done"
    assert s1["sheet"] and "你好世界" in s1["search_text"] and "晴天" in s1["search_text"]
    assert s1["submitted_by"] is None
    assert s2["youtube_id"] is None
    assert [u[0] for u in store.uploads] == [s1["id"], s2["id"]]
    assert s1["audio_path"] == f"{s1['id']}.m4a"


def test_sheet_song_id_is_db_uuid(env):
    """sheet.song_id 要等於 songs.id（uuid），網頁的離線快取以它為鍵；不能留著本機的 S001。"""
    data_dir, client, store = env
    mig.migrate(data_dir, client, store)
    for row in client.songs:
        assert row["sheet"]["song_id"] == row["id"]
        assert not row["id"].startswith("S0")
    client.songs[0]["sheet"]["song_id"] = "S001"
    mig.migrate(data_dir, client, store, force=True)
    assert client.songs[0]["sheet"]["song_id"] == client.songs[0]["id"]


def test_dry_run_does_nothing(env):
    data_dir, client, store = env
    results = mig.migrate(data_dir, client, store, dry_run=True)
    assert results == ["S001 晴天：試跑，將新增", "S002 無名：試跑，將新增"]
    assert client.songs == [] and store.uploads == []


def test_rerun_does_not_duplicate(env):
    data_dir, client, store = env
    mig.migrate(data_dir, client, store)
    mig.migrate(data_dir, client, store)
    assert len(client.songs) == 2


class FailOnceStore(FakeStore):
    def __init__(self):
        super().__init__()
        self.failed = False

    def upload_audio(self, song_id, path):
        if not self.failed:
            self.failed = True
            raise RuntimeError("網路中斷")
        return super().upload_audio(song_id, path)


def test_one_failure_does_not_abort(env):
    data_dir, client, _ = env
    store = FailOnceStore()
    results = mig.migrate(data_dir, client, store)
    assert "失敗" in results[0] and "網路中斷" in results[0]
    assert "已新增" in results[1]


def test_rerun_leaves_existing_row_untouched(env):
    data_dir, client, store = env
    mig.migrate(data_dir, client, store)
    client.songs[0].update(submitted_by="user-1", yt_offset=9.0)
    results = mig.migrate(data_dir, client, store)
    assert all("略過" in r for r in results)
    assert client.songs[0]["submitted_by"] == "user-1" and client.songs[0]["yt_offset"] == 9.0
    assert len(store.uploads) == 2


def test_rerun_repairs_missing_audio_path_once(env):
    data_dir, client, _ = env
    failing = FailOnceStore()
    mig.migrate(data_dir, client, failing)
    assert client.songs[0].get("audio_path") is None
    store = FakeStore()
    results = mig.migrate(data_dir, client, store)
    assert "已修復" in results[0] and "略過" in results[1]
    assert [u[0] for u in store.uploads] == [client.songs[0]["id"]]
    assert client.songs[0]["audio_path"] == f"{client.songs[0]['id']}.m4a"


def test_force_overwrites_but_keeps_submitted_by(env):
    data_dir, client, store = env
    mig.migrate(data_dir, client, store)
    client.songs[0].update(submitted_by="user-1", yt_offset=9.0, title="舊名")
    results = mig.migrate(data_dir, client, store, force=True)
    assert "已更新（force）" in results[0]
    assert client.songs[0]["submitted_by"] == "user-1"
    assert client.songs[0]["yt_offset"] == 1.5 and client.songs[0]["title"] == "晴天"
    assert all("submitted_by" not in p for op, p in client.db["log"] if op == "update")


def test_duplicate_local_youtube_second_skipped(env):
    data_dir, client, store = env
    with open(data_dir / "songs.csv", "a", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(["S003", "晴天重複", "周杰倫", "", "audio/S003.mp3", "", "abcdefghijk", "7"])
    results = mig.migrate(data_dir, client, store)
    assert results[2] == "S003 晴天重複：重複（與 S001 相同），已略過"
    assert len(client.songs) == 2 and client.songs[0]["title"] == "晴天"
    assert client.songs[0]["yt_offset"] == 1.5
    assert len(store.uploads) == 2


def test_dry_run_reports_duplicate_and_existing(env):
    data_dir, client, store = env
    mig.migrate(data_dir, client, store)
    with open(data_dir / "songs.csv", "a", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(["S003", "無名", "某人", "", "audio/S003.mp3", "", "", ""])
    n = len(client.db["log"])
    results = mig.migrate(data_dir, client, store, dry_run=True)
    assert results[0].endswith("試跑，已存在將略過")
    assert results[2] == "S003 無名：重複（與 S002 相同），已略過"
    assert len(client.db["log"]) == n
