import subprocess
import sys
import threading
import time

from worker import main
from worker.store import Store


class QueueStore:
    def __init__(self, jobs, empty_first=0):
        self.jobs, self.empty_first = list(jobs), empty_first

    def claim(self):
        if self.empty_first:
            self.empty_first -= 1
            return None
        return self.jobs.pop(0) if self.jobs else None


def test_serve_processes_one_at_a_time(monkeypatch, tmp_path):
    log, active = [], []

    def fake_run(job, store, data_dir):
        active.append(job["id"])
        assert len(active) == 1
        log.append(("start", job["id"]))
        time.sleep(0.05)
        log.append(("end", job["id"]))
        active.pop()

    monkeypatch.setattr(main, "run_job", fake_run)
    stop = threading.Event()
    store = QueueStore([{"id": 1}, {"id": 2}])
    t = threading.Thread(target=main.serve, args=(store, tmp_path, threading.Event(), 0.05, stop))
    t.start()
    time.sleep(0.4)
    stop.set()
    t.join(2)
    assert log == [("start", 1), ("end", 1), ("start", 2), ("end", 2)]


def test_serve_sweeps_without_wake(monkeypatch, tmp_path):
    done = threading.Event()
    monkeypatch.setattr(main, "run_job", lambda job, store, d: done.set())
    stop = threading.Event()
    store = QueueStore([{"id": 1}], empty_first=1)
    t = threading.Thread(target=main.serve, args=(store, tmp_path, threading.Event(), 0.05, stop))
    t.start()
    assert done.wait(0.5)
    stop.set()
    t.join(2)


def test_serve_survives_run_job_exception(monkeypatch, tmp_path):
    seen = []

    def fake_run(job, store, d):
        seen.append(job["id"])
        if job["id"] == 1:
            raise RuntimeError("x")

    monkeypatch.setattr(main, "run_job", fake_run)
    stop = threading.Event()
    t = threading.Thread(target=main.serve, args=(QueueStore([{"id": 1}, {"id": 2}]), tmp_path, threading.Event(), 0.05, stop))
    t.start()
    time.sleep(0.3)
    stop.set()
    t.join(2)
    assert seen == [1, 2]


def test_backoff_capped_at_60():
    gen = main.backoff_delays()
    values = [next(gen) for _ in range(10)]
    assert values[:4] == [1, 2, 4, 8] and max(values) == 60


def test_main_importable_without_supabase():
    code = "import sys, worker.main, worker.store; assert 'supabase' not in sys.modules"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       cwd=__import__("os").path.dirname(__import__("os").path.dirname(__file__)))
    assert r.returncode == 0, r.stderr


def _run_listener(outcomes, healthy_s=30):
    """outcomes：每次連線撐多少秒（None 表示丟例外）。回傳每次重連前的等待秒數。"""
    now = [0.0]
    delays, it = [], iter(outcomes)

    def listen_once():
        length = next(it, "end")
        if length == "end":
            raise StopIteration
        if length is None:
            raise ConnectionError("x")
        now[0] += length

    def sleep(d):
        delays.append(d)
        if len(delays) >= len(outcomes):
            stop.set()

    stop = threading.Event()
    main.listen_realtime("u", "k", None, stop, listen_once=listen_once, healthy_s=healthy_s,
                         clock=lambda: now[0], sleep=sleep)
    return delays


def test_listen_backoff_grows_on_rapid_failures_and_caps():
    delays = _run_listener([0.1] * 4 + [None] * 5)
    assert delays == [1, 2, 4, 8, 16, 32, 60, 60, 60]


def test_listen_backoff_resets_after_healthy_session():
    delays = _run_listener([0.1, 0.1, 0.1, 100, 0.1])
    assert delays == [1, 2, 4, 1, 2]
