import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_pipeline_does_not_import_gradio():
    result = subprocess.run(
        [sys.executable, "-c", "import pipeline, sys; assert 'gradio' not in sys.modules"],
        cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_pipeline_exports_interfaces():
    import pipeline
    for name in ("process_song", "run_chords", "find_lyrics", "audio_duration", "DATA_DIR"):
        assert hasattr(pipeline, name)


def test_sheet_data_no_longer_uses_ruby():
    import sheet_builder
    assert not hasattr(sheet_builder, "add_ruby")
