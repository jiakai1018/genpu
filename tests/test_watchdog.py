from pathlib import Path

from worker import watchdog


class FakeTimer:
    def __init__(self, interval, fn):
        self.interval, self.fn = interval, fn
        self.started = self.cancelled = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


class FakeStore:
    def __init__(self, fail_raises=False):
        self.calls, self.fail_raises = [], fail_raises

    def progress(self, job_id, text):
        self.calls.append(("progress", text))

    def finish(self, job, fields):
        self.calls.append(("finish",))

    def fail(self, job, message):
        self.calls.append(("fail", message))
        if self.fail_raises:
            raise RuntimeError("db down")


JOB = {"id": 7, "song_id": "S001", "kind": "new"}


def setup(fail_raises=False, run=None):
    timers, exits, cleaned = [], [], []

    def make_timer(interval, fn):
        timers.append(FakeTimer(interval, fn))
        return timers[-1]

    store = FakeStore(fail_raises)
    kwargs = dict(timeout_s=10, exit_fn=lambda: exits.append(1), timer_factory=make_timer,
                  cleanup=lambda job, data_dir: cleaned.append(job["id"]))
    return store, timers, exits, cleaned, kwargs


def test_timeout_fails_once_cleans_and_exits(tmp_path):
    store, timers, exits, cleaned, kwargs = setup()

    def run(job, guarded, data_dir):
        timers[0].fn()
        guarded.fail(job, "late")
        guarded.finish(job, {})

    watchdog.run_with_watchdog(run, JOB, store, tmp_path, **kwargs)
    assert store.calls == [("fail", watchdog.timeout_message(10))]
    assert exits == [1] and cleaned == [7]
    assert timers[0].interval == 10 and timers[0].started


def test_normal_completion_cancels_without_exit(tmp_path):
    store, timers, exits, cleaned, kwargs = setup()
    watchdog.run_with_watchdog(lambda job, s, d: s.finish(job, {}), JOB, store, tmp_path, **kwargs)
    assert timers[0].cancelled and exits == [] and cleaned == []
    assert store.calls == [("finish",)]
    timers[0].fn()
    assert exits == [] and store.calls == [("finish",)]


def test_cancelled_even_when_run_raises(tmp_path):
    store, timers, exits, cleaned, kwargs = setup()

    def boom(job, s, d):
        raise ValueError("x")

    try:
        watchdog.run_with_watchdog(boom, JOB, store, tmp_path, **kwargs)
    except ValueError:
        pass
    assert timers[0].cancelled and exits == []


def test_fail_raising_still_exits(tmp_path):
    store, timers, exits, cleaned, kwargs = setup(fail_raises=True)
    watchdog.run_with_watchdog(lambda job, s, d: timers[0].fn(), JOB, store, tmp_path, **kwargs)
    assert exits == [1]


def test_cleanup_raising_still_exits(tmp_path):
    store, timers, exits, cleaned, kwargs = setup()
    kwargs["cleanup"] = lambda job, d: 1 / 0
    watchdog.run_with_watchdog(lambda job, s, d: timers[0].fn(), JOB, store, tmp_path, **kwargs)
    assert exits == [1]


def test_timeout_message_in_minutes():
    assert watchdog.timeout_message(1800) == "處理超過 30 分鐘，已中止"


def test_timeout_from_env(monkeypatch):
    for bad in ("abc", "0", "-5", "", "nan", "inf"):
        monkeypatch.setenv("GENPU_JOB_TIMEOUT_S", bad)
        assert watchdog.job_timeout_s() == 1800
    monkeypatch.delenv("GENPU_JOB_TIMEOUT_S")
    assert watchdog.job_timeout_s() == 1800
    monkeypatch.setenv("GENPU_JOB_TIMEOUT_S", "600")
    assert watchdog.job_timeout_s() == 600


def test_default_cleanup_removes_job_tmp(tmp_path):
    tmp = tmp_path / "tmp" / "job7_abc"
    tmp.mkdir(parents=True)
    other = tmp_path / "tmp" / "job70_x"
    other.mkdir()
    (tmp_path / "audio").mkdir()
    audio = tmp_path / "audio" / "S001.m4a"
    audio.write_text("x")
    watchdog.cleanup_job(JOB, tmp_path)
    assert not tmp.exists() and not audio.exists() and other.exists()


import threading


class BlockingStore(FakeStore):
    def __init__(self, block="finish"):
        super().__init__()
        self.block, self.entered, self.release = block, threading.Event(), threading.Event()

    def finish(self, job, fields):
        self.calls.append(("finish",))
        if self.block == "finish":
            self.entered.set()
            assert self.release.wait(5)

    def fail(self, job, message):
        self.calls.append(("fail", message))
        if self.block == "fail":
            self.entered.set()
            assert self.release.wait(5)


def _fire_during_write(block, write, tmp_path):
    store = BlockingStore(block)
    _, timers, exits, cleaned, kwargs = setup()
    result = {}

    def run(job, guarded, data_dir):
        write(job, guarded)

    worker = threading.Thread(
        target=watchdog.run_with_watchdog, args=(run, JOB, store, tmp_path), kwargs=kwargs)
    worker.start()
    assert store.entered.wait(5)
    timers[0].fn()
    result.update(exits=list(exits), calls=list(store.calls), cleaned=list(cleaned))
    store.release.set()
    worker.join(5)
    return result


def test_timeout_during_finish_exits_without_fail(tmp_path):
    result = _fire_during_write("finish", lambda job, g: g.finish(job, {}), tmp_path)
    assert result["exits"] == [1]
    assert result["calls"] == [("finish",)]


def test_timeout_during_fail_exits_without_second_fail(tmp_path):
    result = _fire_during_write("fail", lambda job, g: g.fail(job, "boom"), tmp_path)
    assert result["exits"] == [1]
    assert result["calls"] == [("fail", "boom")]


def test_failed_finish_does_not_block_later_fail(tmp_path):
    store, timers, exits, cleaned, kwargs = setup()

    class Flaky(FakeStore):
        def finish(self, job, fields):
            raise RuntimeError("net")

    store = Flaky()

    def run(job, g, d):
        try:
            g.finish(job, {})
        except RuntimeError:
            g.fail(job, "處理失敗")

    watchdog.run_with_watchdog(run, JOB, store, tmp_path, **kwargs)
    assert store.calls == [("fail", "處理失敗")] and exits == []
