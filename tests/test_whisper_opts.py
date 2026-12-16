import sys
import types

import pytest

from genpu.core import whisper_opts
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
    from genpu.lyrics import lyrics_processor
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


FP32 = {"fp16": False}


class RealLikeAlign:
    """模仿 stable-ts 2.19.1：簽名只有 original_split 與 **options，fp16 在內部才丟 TypeError。"""
    def __init__(self):
        self.calls = []

    def align(self, audio, text, language=None, *, original_split=False, **options):
        self.calls.append(dict(language=language, original_split=original_split, **options))
        if options:
            raise TypeError(f"got unexpected keyword argument(s): {', '.join(options)}")
        return "result"


def test_align_named_original_split_without_fp16():
    from genpu.lyrics import lyrics_processor as lp
    m = RealLikeAlign()
    assert lp.align_with_fallbacks(m, "v", "t", FP32) == "result"
    assert m.calls == [{"language": "zh", "original_split": True}]


def test_align_accepting_both_gets_both():
    from genpu.lyrics import lyrics_processor as lp
    seen = {}

    class Both:
        def align(self, audio, text, language=None, original_split=False, fp16=True):
            seen.update(language=language, original_split=original_split, fp16=fp16)
            return "result"

    assert lp.align_with_fallbacks(Both(), "v", "t", FP32) == "result"
    assert seen == {"language": "zh", "original_split": True, "fp16": False}


def test_align_accepting_neither():
    from genpu.lyrics import lyrics_processor as lp
    seen = []

    class Neither:
        def align(self, audio, text, language=None):
            seen.append(language)
            return "result"

    assert lp.align_with_fallbacks(Neither(), "v", "t", FP32) == "result"
    assert seen == ["zh"]


def test_align_message_fallback_drops_only_named_option(capsys):
    from genpu.lyrics import lyrics_processor as lp
    class Kw:
        def __init__(self):
            self.calls = []

        def align(self, audio, text, **kw):
            self.calls.append(sorted(kw))
            if "original_split" in kw:
                raise TypeError("align() got an unexpected keyword argument 'original_split'")
            return "result"

    m = Kw()
    assert lp.align_with_fallbacks(m, "v", "t", FP32) == "result"
    assert m.calls == [["language", "original_split"], ["language"]]


def test_align_unrelated_type_error_is_not_swallowed(capsys):
    from genpu.lyrics import lyrics_processor as lp
    class Broken:
        def align(self, audio, text, language=None, original_split=False):
            raise TypeError("unsupported operand type(s) for +: 'int' and 'NoneType'")

    with pytest.raises(TypeError, match="unsupported operand"):
        lp.align_with_fallbacks(Broken(), "v", "t", FP32)
    assert "unsupported operand" in capsys.readouterr().out
