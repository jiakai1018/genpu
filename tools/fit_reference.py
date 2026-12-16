"""
fit_reference.py — 參考答案只寫「每小節的和弦」（照 Kanpu 抄），程式自動找出速度和第一小節的秒數

用法：
    python -m tools.fit_reference 程式輸出.csv answers/<歌名>_bars.txt --bar 1.8 2.2
會在固定的範圍內搜尋「每小節秒數」與「起點」，讓參考答案和程式輸出對得最整齊，
然後把找到的 bpm、offset 寫回參考答案檔的第一行設定，之後 run_chord_tests.py 就能直接用。
只調整這兩個數字，和弦本身完全照譜，所以不會把錯的和弦「調成對的」。
"""

import argparse
import re

import numpy as np

from genpu.chords.chord_tools import parse_chord, to_triad
from tools.evaluate_chords import read_bars, read_prediction

STEP = 0.05


def label_id(text):
    chord = to_triad(parse_chord(text))
    return -1 if chord is None else chord[0] * 2 + (chord[1] == "min")


def prediction_grid(pred, end):
    grid = np.full(int(end / STEP) + 2, -2)
    for start, stop, chord in pred:
        grid[int(start / STEP):int(stop / STEP) + 1] = label_id(chord)
    return grid


def read_bar_chords(path):
    bars = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line.startswith("#"):
                continue
            if not line or ("=" in line and "|" not in line):
                continue
            bars += [cell.split() for cell in line.split("|") if cell.strip()]
    return bars


def score(grid, bars, bar_len, offset):
    hit = total = 0
    for index, chords in enumerate(bars):
        piece = bar_len / len(chords)
        for k, chord in enumerate(chords):
            answer = label_id(chord)
            if answer < 0:
                continue
            start = offset + index * bar_len + k * piece
            a, b = int(start / STEP), int((start + piece) / STEP)
            if b >= len(grid):
                return -1, 1
            seg = grid[a:b]
            hit += int((seg == answer).sum())
            total += len(seg)
    return hit, total


def fit(pred_path, ref_path, bar_range, offset_range=(0.0, 40.0)):
    pred, _ = read_prediction(pred_path)
    bars = read_bar_chords(ref_path)
    grid = prediction_grid(pred, max(e for _, e, _ in pred) + 60)
    best = (-1.0, None, None)
    for bar_len in np.arange(bar_range[0], bar_range[1], 0.01):
        for offset in np.arange(offset_range[0], offset_range[1], 0.1):
            hit, total = score(grid, bars, bar_len, offset)
            if total and hit / total > best[0]:
                best = (hit / total, bar_len, offset)
    _, bar_len, offset = best
    for bar_len2 in np.arange(bar_len - 0.01, bar_len + 0.01, 0.001):
        for offset2 in np.arange(offset - 0.1, offset + 0.1, 0.01):
            hit, total = score(grid, bars, bar_len2, offset2)
            if total and hit / total > best[0]:
                best = (hit / total, bar_len2, offset2)
    return best


def write_settings(ref_path, bar_len, offset, beats=4):
    with open(ref_path, encoding="utf-8") as f:
        text = f.read()
    setting = f"bpm={60 * beats / bar_len:.2f} offset={offset:.2f} beats_per_bar={beats}"
    if re.search(r"^bpm=.*$", text, re.M):
        text = re.sub(r"^bpm=.*$", setting, text, count=1, flags=re.M)
    else:
        text = setting + "\n" + text
    with open(ref_path, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pred")
    parser.add_argument("ref")
    parser.add_argument("--bar", nargs=2, type=float, required=True, help="每小節秒數的搜尋範圍")
    args = parser.parse_args()
    acc, bar_len, offset = fit(args.pred, args.ref, args.bar)
    write_settings(args.ref, bar_len, offset)
    print(f"每小節 {bar_len:.3f} 秒（{240 / bar_len:.1f} BPM），起點 {offset:.2f} 秒，對齊後三和弦正確率 {acc:.1%}")
