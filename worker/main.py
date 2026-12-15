"""幫手程式主迴圈：一次處理一個工作；Realtime 只負責叫醒，定時補掃才是保底。

執行：python -m worker.main（需要環境變數 SUPABASE_URL、SUPABASE_SERVICE_ROLE_KEY）
"""
import asyncio
import os
import threading
import time
import traceback
from pathlib import Path

from worker.runner import run_job
from worker.watchdog import run_with_watchdog

MAX_BACKOFF_S = 60
HEALTHY_S = 30


def serve(store, data_dir, wake, sweep_s=60, stop=None):
    """領工作 → 執行（有逐工作逾時保護，見 watchdog.py）→ 再領；沒工作就等 wake 或 sweep_s 秒（Realtime 斷線時靠這個補掃）。"""
    while stop is None or not stop.is_set():
        try:
            job = store.claim()
        except Exception:
            traceback.print_exc()
            job = None
        if job:
            try:
                run_with_watchdog(lambda j, st, d: run_job(j, st, d), job, store, data_dir)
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
    try:
        broken = asyncio.Event()

        def on_status(status, error=None):
            name = str(getattr(status, "name", status)).upper()
            if any(word in name for word in ("CLOSED", "ERROR", "TIMED_OUT")):
                broken.set()

        channel = client.channel("genpu-jobs")
        channel.on_postgres_changes("INSERT", lambda payload: wake.set(), table="jobs", schema="public")
        await channel.subscribe(on_status)
        wake.set()
        await broken.wait()
    finally:
        try:
            await client.remove_all_channels()
        except Exception:
            pass


def listen_realtime(url, key, wake, stop=None, listen_once=None, healthy_s=HEALTHY_S,
                    clock=time.monotonic, sleep=None):
    """斷線自動重連，間隔指數退避、最長 60 秒。連線撐過 healthy_s 秒才重設退避。
    會一直跑，要放在背景執行緒。listen_once、clock、sleep 可替換以便測試。"""
    listen_once = listen_once or (lambda: asyncio.run(_listen_once(url, key, wake)))
    sleep = sleep or (lambda d: stop.wait(d) if stop is not None else threading.Event().wait(d))
    delays = backoff_delays()
    while stop is None or not stop.is_set():
        started = clock()
        try:
            listen_once()
        except Exception as error:
            print(f"[realtime] 連線失敗：{type(error).__name__}")
        if clock() - started >= healthy_s:
            delays = backoff_delays()
        delay = next(delays)
        print(f"[realtime] {delay} 秒後重連")
        sleep(delay)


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
