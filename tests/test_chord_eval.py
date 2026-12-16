"""測試工具與合成測試資料：用 repo 內附的辨識結果重算正確率，要和 results/*_summary.csv 紀錄一致。"""
import csv
import os

import pytest

from tools import evaluate_chords
from tools import make_test_set
from tools import run_chord_tests
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = [name for name, *_ in make_test_set.PROGRESSIONS]


def summary(method):
    with open(os.path.join(ROOT, "results", f"{method}_summary.csv"), encoding="utf-8-sig") as f:
        return list(csv.reader(f))[1:]


def test_answers_are_synthetic_only():
    names = sorted(f for f in os.listdir(os.path.join(ROOT, "answers")) if f != "keys.csv")
    assert names == sorted(f"{name}_bars.txt" for name in SYNTH)
    with open(os.path.join(ROOT, "answers", "keys.csv"), encoding="utf-8-sig") as f:
        assert [row["name"] for row in csv.DictReader(f)] == SYNTH


@pytest.mark.parametrize("method,total", [("deep", "98.0%"), ("template", "80.2%")])
def test_recorded_results_reproduce(method, total):
    rows = summary(method)
    assert [r[0] for r in rows[:-1]] == SYNTH
    seconds = weighted = 0.0
    for row in rows[:-1]:
        result = evaluate_chords.evaluate(os.path.join(ROOT, "results", method, f"{row[0]}.csv"),
                                          os.path.join(ROOT, "answers", f"{row[0]}_bars.txt"), verbose=False)
        assert f"{result['triad']:.0%}" == row[1]
        assert f"{result['root']:.0%}" == row[2]
        assert f"{result['with_bass']:.0%}" == row[3]
        seconds += result["seconds"]
        weighted += result["seconds"] * result["triad"]
    assert f"{weighted / seconds:.1%}" == rows[-1][1] == total


def test_run_chord_tests_skips_missing_audio(tmp_path, monkeypatch, capsys):
    (tmp_path / "answers").mkdir()
    (tmp_path / "answers" / "某首歌_bars.txt").write_text("bpm=120 offset=0 beats_per_bar=4\n| C |\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run_chord_tests.find_tests() == []
    assert "略過" in capsys.readouterr().out
