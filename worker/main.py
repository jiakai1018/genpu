"""幫手程式主迴圈：一次處理一個工作；Realtime 只負責叫醒，定時補掃才是保底。

執行：python -m worker.main（需要環境變數 SUPABASE_URL、SUPABASE_SERVICE_ROLE_KEY）
"""
import asyncio
import os
import threading
import traceback
from pathlib import Path

from worker.runner import run_job

MAX_BACKOFF_S = 60


def serve(store, data_dir, wake, sweep_s=60, stop=None):
    """領工作 → 執行 → 再領；沒工作就等 wake 或 sweep_s 秒（Realtime 斷線時靠這個補掃）。"""
    while stop is None or not stop.is_set():
        try:
            job = store.claim()
        except Exception:
            traceback.print_exc()
            job = None
        if job:
            try:
                run_job(job, store, data_dir)
            except Exception:
                traceback.print_exc()
            continue
        wake.wait(sweep_s)
        wake.clear()


def backoff_delays(cap=MAX_BACKOFF_S):
    """指數退避：1, 2, 4, … 最長 cap 秒。"""
    delay = 1
    while True:
        yield min(delay, cap)
        delay *= 2


async def _listen_once(url, key, wake):
    """訂閱 jobs 的 INSERT 事件，直到連線中斷（回傳）或出錯（拋例外）。"""
    from supabase import acreate_client
    client = await acreate_client(url, key)
    broken = asyncio.Event()

    def on_status(status, error=None):
        name = str(getattr(status, "name", status)).upper()
        if any(word in name for word in ("CLOSED", "ERROR", "TIMED_OUT")):
            broken.set()

    channel = client.channel("genpu-jobs")
    channel.on_postgres_changes("INSERT", lambda payload: wake.set(), table="jobs", schema="public")
    await channel.subscribe(on_status)
    wake.set()
    try:
        await broken.wait()
    finally:
        try:
            await client.remove_all_channels()
        except Exception:
            pass


def listen_realtime(url, key, wake, stop=None):
    """斷線自動重連，間隔指數退避、最長 60 秒。會一直跑，要放在背景執行緒。"""
    delays = backoff_delays()
    while stop is None or not stop.is_set():
        try:
            asyncio.run(_listen_once(url, key, wake))
            delays = backoff_delays()
        except Exception as error:
            print(f"[realtime] 連線失敗：{type(error).__name__}")
        delay = next(delays)
        print(f"[realtime] {delay} 秒後重連")
        if stop is not None:
            stop.wait(delay)
        else:
            threading.Event().wait(delay)


def main():
    import pipeline
    from worker.store import SupabaseStore
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    wake = threading.Event()
    threading.Thread(target=listen_realtime, args=(url, key, wake), daemon=True).start()
    print("[worker] 開始等工作")
    serve(SupabaseStore(url, key), Path(pipeline.DATA_DIR), wake)


if __name__ == "__main__":
    main()
