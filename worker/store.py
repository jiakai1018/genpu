"""工作佇列與資料的存取層：Store 介面與 Supabase 實作。supabase 套件只在建立 SupabaseStore 時才載入。"""
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

BUCKET = "audio"


class Store(Protocol):
    def claim(self) -> dict | None: ...
    def progress(self, job_id, text: str) -> None: ...
    def get_song(self, song_id) -> dict: ...
    def download_audio(self, song_id, dest: Path) -> Path: ...
    def upload_audio(self, song_id, path: Path) -> str: ...
    def finish(self, job: dict, song_fields: dict) -> None: ...
    def fail(self, job: dict, message: str) -> None:
        """job 設為 failed 並寫入 error；new 工作同時把 song 設為 failed。
        其他種類且 song 已有 sheet 時，song 恢復成 done，不寫 songs.error。"""
        ...


def _now():
    return datetime.now(timezone.utc).isoformat()


class SupabaseStore:
    """用 service role key 連線；金鑰只從環境變數 SUPABASE_SERVICE_ROLE_KEY 讀，不寫進 log。"""

    def __init__(self, url=None, key=None):
        from supabase import create_client
        url = url or os.environ.get("SUPABASE_URL")
        key = key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        if not url or not key:
            raise RuntimeError("請設定環境變數 SUPABASE_URL 和 SUPABASE_SERVICE_ROLE_KEY")
        self.client = create_client(url, key)

    def claim(self):
        rows = self.client.rpc("claim_job").execute().data
        if isinstance(rows, dict):
            rows = [rows]
        return rows[0] if rows else None

    def progress(self, job_id, text):
        self.client.table("jobs").update({"progress": text}).eq("id", job_id).execute()

    def get_song(self, song_id):
        return self.client.table("songs").select("*").eq("id", str(song_id)).single().execute().data

    def download_audio(self, song_id, dest):
        data = self.client.storage.from_(BUCKET).download(f"{song_id}.m4a")
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest

    def upload_audio(self, song_id, path):
        name = f"{song_id}.m4a"
        self.client.storage.from_(BUCKET).upload(
            name, Path(path).read_bytes(), {"content-type": "audio/mp4", "upsert": "true"})
        return name

    def finish(self, job, song_fields):
        self.client.table("songs").update({**song_fields, "status": "done", "error": None}) \
            .eq("id", str(job["song_id"])).execute()
        self.client.table("jobs").update({"status": "done", "progress": None, "finished_at": _now()}) \
            .eq("id", job["id"]).execute()

    def fail(self, job, message):
        self.client.table("jobs").update({"status": "failed", "error": message, "finished_at": _now()}) \
            .eq("id", job["id"]).execute()
        songs = self.client.table("songs")
        if job.get("kind") != "new":
            # 重辨和弦、重新對齊失敗：已經有譜就保留，歌曲恢復成 done，錯誤只記在工作上
            row = songs.select("sheet").eq("id", str(job["song_id"])).single().execute().data
            if row and row.get("sheet") is not None:
                songs.update({"status": "done"}).eq("id", str(job["song_id"])).execute()
                return
        songs.update({"status": "failed", "error": message}).eq("id", str(job["song_id"])).execute()
