import sys
import types

import pytest

import whisper_opts


class FakeOOM(Exception):
    pass


@pytest.fixture
def fake_torch(monkeypatch):
    """注入假的 torch：with_size_fallback 會從 sys.modules 取 torch.cuda.OutOfMemoryError。"""
    cleared = []
    cuda = types.SimpleNamespace(OutOfMemoryError=FakeOOM, empty_cache=lambda: cleared.append(True))
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=cuda))
    return cleared


def test_transcribe_kwargs_fp32():
    assert whisper_opts.transcribe_kwargs()["fp16"] is False


def test_fallback_to_small_on_oom(fake_torch):
    calls = []

    def fn(size):
        calls.append(size)
        if size == "medium":
            raise FakeOOM()
        return f"ok-{size}"

    assert whisper_opts.with_size_fallback(fn, "medium") == "ok-small"
    assert calls == ["medium", "small"]
    assert fake_torch == [True]


def test_no_fallback_for_other_errors(fake_torch):
    def fn(size):
        raise ValueError("bad")

    with pytest.raises(ValueError):
        whisper_opts.with_size_fallback(fn, "medium")


def test_no_fallback_when_size_not_medium(fake_torch):
    calls = []

    def fn(size):
        calls.append(size)
        raise FakeOOM()

    with pytest.raises(FakeOOM):
        whisper_opts.with_size_fallback(fn, "small")
    assert calls == ["small"]


def test_works_without_torch(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    assert whisper_opts.with_size_fallback(lambda s: s, "medium") == "medium"
    with pytest.raises(ValueError):
        whisper_opts.with_size_fallback(lambda s: (_ for _ in ()).throw(ValueError()), "medium")
