"""
make_test_set.py — 產生合成吉他測試組（Karplus-Strong 撥弦，照真實吉他按法刷弦）

執行後產生：
    test_audio/syn*.wav          合成音檔（120 BPM，每小節 4 拍＝2 秒）
    answers/syn*_bars.txt        參考答案（小節格式，見 evaluate_chords.py 說明）
    answers/keys.csv             每首的正確調性

python -m tools.make_test_set
"""

import csv
import os

import numpy as np
import soundfile as sf
from scipy.signal import lfilter

SR = 44100
BPM = 120
OPEN_STRINGS = [40, 45, 50, 55, 59, 64]   # E2 A2 D3 G3 B3 E4（MIDI）

VOICINGS = {
    "C": "x32010", "G": "320003", "Am": "x02210", "F": "133211", "Em": "022000",
    "D": "xx0232", "Dm": "xx0231", "E": "022100", "A": "x02220", "Bm": "x24432",
    "Cm": "x35543", "Fm": "133111", "Bb": "x13331", "G/B": "x20003", "C/E": "032010",
    "Cmaj7": "x32000", "Am7": "x02010", "G7": "320001", "Dm7": "xx0211",
    "E7": "020100", "A7": "x02020", "C7": "x32310", "Gm": "355333", "Eb": "x68886",
}

PROGRESSIONS = [
    ("syn1_basic", "C G Am F", "C major", "基本大調三和弦"),
    ("syn2_em_start", "Em C G D", "G major", "小和弦開頭的大調"),
    ("syn3_minor", "Am Dm E Am", "A minor", "小調（含和聲小調的 V）"),
    ("syn4_no_key", "Cm Dm Em Dm", "", "無明確調性（不計調性）"),
    ("syn5_seventh", "Cmaj7 Am7 Dm7 G7", "C major", "七和弦"),
    ("syn6_slash", "G G/B C C/E", "G major", "轉位和弦"),
    ("syn7_flat_key", "F Bb C Dm", "F major", "降記號調（F 調）"),
    ("syn8_4m", "C G Am F Fm C", "C major", "4 接 4m（調外和弦不能被刪掉）"),
    ("syn9_root_down", "C G/B Am Em F C/E Dm G", "C major", "根音下行（卡農式）"),
]


def pluck(freq, seconds, rng, brightness=0.5):
    delay = max(2, int(round(SR / freq - 0.5)))
    length = int(seconds * SR)
    burst = rng.uniform(-1, 1, delay)
    burst = lfilter([brightness, 1 - brightness], [1], burst)
    y = np.zeros(length + delay + 1)
    y[1:delay + 1] = burst
    for start in range(delay + 1, len(y), delay):
        stop = min(start + delay, len(y))
        n = stop - start
        y[start:stop] = 0.4985 * (y[start - delay:start - delay + n] + y[start - delay - 1:start - delay - 1 + n])
    return y[1:length + 1]


def strum(shape, seconds, rng, down=True):
    out = np.zeros(int(seconds * SR))
    strings = [(i, fret) for i, fret in enumerate(shape) if fret != "x"]
    if not down:
        strings = strings[::-1]
    for order, (i, fret) in enumerate(strings):
        midi = OPEN_STRINGS[i] + int(fret)
        freq = 440.0 * 2 ** ((midi - 69) / 12)
        offset = int(order * 0.012 * SR)
        note = pluck(freq, seconds, rng) * (0.9 if i < 3 else 0.7)
        out[offset:] += note[: len(out) - offset]
    return out


def render(chords, rng, bars_repeat=2):
    beat = 60.0 / BPM
    pattern = [(0, True), (1, True), (1.5, False), (2, True), (3, True), (3.5, False)]
    bar_len = int(4 * beat * SR)
    total = len(chords) * bars_repeat
    audio = np.zeros(total * bar_len + SR)
    for bar in range(total):
        shape = VOICINGS[chords[bar % len(chords)]]
        for index, (position, down) in enumerate(pattern):
            start = bar * bar_len + int(position * beat * SR)
            next_position = pattern[index + 1][0] if index + 1 < len(pattern) else 4
            seconds = (next_position - position) * beat + 0.08
            hit = strum(shape, seconds, rng, down) * (1.0 if down else 0.6)
            fade = np.ones(len(hit))
            fade[-int(0.08 * SR):] = np.linspace(1, 0, int(0.08 * SR))
            audio[start:start + len(hit)] += hit * fade
    return audio / (np.abs(audio).max() + 1e-9) * 0.8


def main():
    os.makedirs("test_audio", exist_ok=True)
    os.makedirs("answers", exist_ok=True)
    rng = np.random.default_rng(7)
    keys = []
    for name, progression, key, purpose in PROGRESSIONS:
        chords = progression.split()
        audio = render(chords, rng)
        sf.write(os.path.join("test_audio", f"{name}.wav"), audio, SR)
        with open(os.path.join("answers", f"{name}_bars.txt"), "w", encoding="utf-8") as f:
            f.write(f"# {purpose}\n")
            f.write(f"bpm={BPM} offset=0 beats_per_bar=4\n")
            f.write("| " + " | ".join(chords + chords) + " |\n")
        keys.append((name, key))
        print(f"已產生 {name}：{progression}")

    path = os.path.join("answers", "keys.csv")
    existing = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            existing = {row["name"]: row["key"] for row in csv.DictReader(f)}
    existing.update(dict(keys))
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["name", "key"])
        for name, key in existing.items():
            writer.writerow([name, key])


if __name__ == "__main__":
    main()
