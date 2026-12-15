"""逐工作的 wall-clock 逾時保護。

Demucs、Whisper、yt-dlp 若卡在 C 擴充裡，Python 沒辦法從外面中斷；幫手程式又一次只做一個工作，
卡住就會讓整個佇列停擺（資料庫的 60 分鐘放回佇列也等不到 claim_job）。
逾時時：把工作標成失敗、盡力清暫存、結束整個程序，由 Windows 排程重新啟動。
"""
import glob
import math
import os
import sys
import threading
import traceback
from pathlib import Path

from worker import runner

DEFAULT_TIMEOUT_S = 1800
ENV_NAME = "GENPU_JOB_TIMEOUT_S"


def job_timeout_s():
    """讀環境變數；無法解析、非有限數或 <= 0 都退回預設 1800 秒。"""
    try:
        value = float(os.environ.get(ENV_NAME, ""))
    except ValueError:
        return DEFAULT_TIMEOUT_S
    if not math.isfinite(value) or value <= 0:
        return DEFAULT_TIMEOUT_S
    return value


def timeout_message(timeout_s):
    minutes = timeout_s / 60
    text = str(int(minutes)) if minutes == int(minutes) else f"{minutes:.1f}"
    return f"處理超過 {text} 分鐘，已中止"


def cleanup_job(job, data_dir):
    """盡力清掉這個工作的暫存：tmp/job<id>_* 與這首歌的音訊中介檔。"""
    import shutil
    data_dir = Path(data_dir)
    for path in glob.glob(str(data_dir / "tmp" / f"job{glob.escape(str(job['id']))}_*")):
        shutil.rmtree(path, ignore_errors=True)
    runner._cleanup(str(job["song_id"]), data_dir)


def exit_process():
    """沖掉輸出後立刻結束（不跑 finally／atexit，才能無視卡住的執行緒）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    os._exit(1)


class _GuardedStore:
    """包住 Store：逾時後主執行緒的寫入一律忽略。
    用同一把鎖決定誰寫：finish/fail 只有「呼叫成功回傳」才算收尾（settled）；
    呼叫進行中（writing）逾時，由主執行緒的寫入保有工作狀態，看門狗不再寫，只負責結束程序。"""

    def __init__(self, store):
        self._store = store
        self._lock = threading.Lock()
        self.timed_out = False
        self.settled = False
        self.writing = False

    def claim_timeout(self):
        """回傳 None（已收尾，什麼都不做）、"exit"（主執行緒寫入中，只結束程序）、"fail"（由看門狗標記失敗並結束）。"""
        with self._lock:
            if self.settled:
                return None
            self.timed_out = True
            return "exit" if self.writing else "fail"

    def _write(self, call):
        with self._lock:
            if self.timed_out or self.settled or self.writing:
                return
            self.writing = True
        try:
            call()
        except BaseException:
            with self._lock:
                self.writing = False
            raise
        with self._lock:
            self.writing = False
            self.settled = True

    def finish(self, job, fields):
        self._write(lambda: self._store.finish(job, fields))

    def fail(self, job, message):
        self._write(lambda: self._store.fail(job, message))

    def progress(self, job_id, text):
        if not self.timed_out:
            self._store.progress(job_id, text)

    def __getattr__(self, name):
        return getattr(self._store, name)


def run_with_watchdog(run, job, store, data_dir, timeout_s=None, exit_fn=exit_process,
                      timer_factory=None, cleanup=cleanup_job):
    """在逾時保護下執行 run(job, store, data_dir)；run 結束（含例外）就取消計時。
    timer_factory(秒數, 函式) 與 exit_fn、cleanup 可替換以便測試。"""
    timeout_s = job_timeout_s() if timeout_s is None else timeout_s
    if timer_factory is None:
        def timer_factory(interval, fn):
            timer = threading.Timer(interval, fn)
            timer.daemon = True
            return timer
    guarded = _GuardedStore(store)

    def on_timeout():
        action = guarded.claim_timeout()
        if action is None:
            return
        try:
            print(f"[watchdog] 工作 {job.get('id')} 超過 {timeout_s} 秒，中止程序")
            if action == "fail":
                try:
                    store.fail(job, timeout_message(timeout_s))
                except Exception:
                    traceback.print_exc()
            try:
                cleanup(job, data_dir)
            except Exception:
                traceback.print_exc()
        finally:
            exit_fn()

    timer = timer_factory(timeout_s, on_timeout)
    timer.start()
    try:
        run(job, guarded, data_dir)
    finally:
        timer.cancel()
