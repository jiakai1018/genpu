import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_pipeline_does_not_import_gradio():
    result = subprocess.run(
        [sys.executable, "-c", "import genpu.core.pipeline, sys; assert 'gradio' not in sys.modules"],
        cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_pipeline_exports_interfaces():
    from genpu.core import pipeline
    for name in ("process_song", "run_chords", "find_lyrics", "audio_duration", "DATA_DIR"):
        assert hasattr(pipeline, name)


def test_sheet_data_no_longer_uses_ruby():
    from genpu.sheet import sheet_builder
    assert not hasattr(sheet_builder, "add_ruby")


def test_align_marks_gap_between_phrases():
    from genpu.sheet import sheet_builder
    chars = [{"c": c, "start": s, "end": s + 0.2} for c, s in zip("你好嗎我很好", [0, 0.3, 0.6, 1.5, 1.8, 2.1])]
    line = {"start": 0, "end": 2.3, "text": "你好嗎我很好", "chars": chars}
    cells = sheet_builder.align([line], [])[0]["cells"]
    assert [i for i, c in enumerate(cells) if c.get("sp")] == [3]
