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


def test_oom_evicts_cached_model_and_retries_small(fake_torch, monkeypatch):
    import lyrics_processor
    monkeypatch.setattr(lyrics_processor, "_MODELS", {"medium": ("stable", object())})
    loaded = []

    def fake_load(size):
        loaded.append(size)
        if size == "medium":
            raise FakeOOM()
        return ("stable", "small-model")

    def fake_load_model(size):
        if size not in lyrics_processor._MODELS:
            lyrics_processor._MODELS[size] = fake_load(size)
        return lyrics_processor._MODELS[size]

    def fake_run(size):
        fake_load_model(size)
        if size == "medium":
            raise FakeOOM()
        return size

    assert whisper_opts.with_size_fallback(fake_run, "medium", on_fallback=lyrics_processor.evict_model) == "small"
    assert "medium" not in lyrics_processor._MODELS
    assert fake_torch == [True]


def test_align_fallback_chain(capsys):
    import lyrics_processor as lp

    class Strict:
        def __init__(self, reject):
            self.reject, self.calls = reject, []

        def align(self, path, text, **kw):
            self.calls.append(sorted(kw))
            if any(k in self.reject for k in kw):
                raise TypeError("unexpected kwarg")
            return "result"

    fp32 = {"fp16": False}
    m = Strict({"original_split"})
    assert lp.align_with_fallbacks(m, "v", "t", fp32) == "result"
    assert m.calls[-1] == ["fp16", "language"]

    m = Strict({"original_split", "fp16"})
    assert lp.align_with_fallbacks(m, "v", "t", fp32) == "result"
    assert m.calls[-1] == ["language"] and len(m.calls) == 3
    assert "fp16" in capsys.readouterr().out
