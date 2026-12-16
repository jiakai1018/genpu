"""
evaluate_chords.py — 計算和弦辨識正確率（TC6）

用法：
    python -m tools.evaluate_chords 程式輸出.csv 參考答案

參考答案有兩種寫法，擇一即可（和弦一律寫「實際音高」，有 Capo 要先換算）：

  1. 秒數格式 answers/S001_ref.csv
        start,end,chord
        0.00,2.00,C
        2.00,4.00,G/B

  2. 小節格式 answers/S001_bars.txt（比較好標，速度固定的流行歌建議用這個）
        bpm=120 offset=1.25 beats_per_bar=4
        | N | C | G/B | Am7 Em | F | C/E | Dm7 G7 |
     offset＝第一個「|」後那一小節開始的秒數（用 Audacity 或播放器找第一拍）
     一小節內寫兩個和弦就平分（Am7 Em ＝ 各兩拍），N 表示沒有和弦（前奏只有人聲等）
     「#」開頭的行是註解；可以分很多行寫

三個分數（每 0.1 秒比一次，依時間加權，相當於逐拍比較）：
    三和弦：化成大小三和弦後相同（答案 Am7，程式寫 Am 算對；G/B 寫 G 也算對）
    根音：根音相同（Am 寫成 A 算對）
    含轉位：三和弦相同而且低音也相同（G/B 一定要寫 G/B）
答案是 N、減和弦、sus、aug 的時間不列入計算（這版本來就不辨識這些）。
"""

import csv
import os
import re
import sys

from genpu.chords.chord_tools import chord_name, parse_chord, to_triad

STEP = 0.1


def read_prediction(path):
    segments = []
    key = ""
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            segments.append((float(row["start"]), float(row["end"]), row["chord"]))
            key = row.get("key", key) or key
    return segments, key


def read_reference(path):
    if path.endswith(".txt"):
        return read_bars(path)
    segments = []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            segments.append((float(row["start"]), float(row["end"]), row["chord"]))
    return segments


def read_bars(path):
    settings = {"bpm": 120.0, "offset": 0.0, "beats_per_bar": 4.0}
    bars = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line.startswith("#"):
                continue
            if not line:
                continue
            if "=" in line and "|" not in line:
                for name, value in re.findall(r"(\w+)\s*=\s*([\d.]+)", line):
                    settings[name] = float(value)
                continue
            for cell in line.split("|"):
                cell = cell.strip()
                if cell:
                    bars.append(cell.split())

    bar_seconds = settings["beats_per_bar"] * 60.0 / settings["bpm"]
    segments = []
    time = settings["offset"]
    for chords in bars:
        piece = bar_seconds / len(chords)
        for chord in chords:
            segments.append((time, time + piece, chord))
            time += piece
    return segments


def chord_at(segments, t):
    for start, end, chord in segments:
        if start <= t < end:
            return chord
    return "N"


def short(chord):
    return chord_name(chord) if chord is not None else "N"


def evaluate(pred_path, ref_path, verbose=True):
    pred, pred_key = read_prediction(pred_path)
    ref = read_reference(ref_path)
    start_time = min(s for s, _, _ in ref)
    end_time = max(e for _, e, _ in ref)

    total = triad_ok = root_ok = bass_ok = 0
    confusions = {}
    t = start_time
    while t < end_time:
        answer = to_triad(parse_chord(chord_at(ref, t)))
        if answer is not None:
            guess = to_triad(parse_chord(chord_at(pred, t)))
            total += 1
            same_root = guess is not None and guess[0] == answer[0]
            same_triad = same_root and guess[1] == answer[1]
            root_ok += same_root
            triad_ok += same_triad
            bass_ok += same_triad and guess[2] == answer[2]
            if not same_triad:
                pair = short(answer) + " → " + short(guess)
                confusions[pair] = confusions.get(pair, 0) + 1
        t = round(t + STEP, 3)

    if total == 0:
        raise ValueError(f"{ref_path} 裡沒有可比較的和弦")

    result = {
        "seconds": total * STEP,
        "triad": triad_ok / total,
        "root": root_ok / total,
        "with_bass": bass_ok / total,
        "pred_key": pred_key,
        "top_errors": sorted(confusions.items(), key=lambda kv: -kv[1])[:5],
    }
    if verbose:
        print(f"比較時間：{result['seconds']:.1f} 秒")
        print(f"三和弦正確：{result['triad']:.1%}")
        print(f"根音正確：{result['root']:.1%}")
        print(f"含轉位正確：{result['with_bass']:.1%}")
        print(f"程式判斷調性：{pred_key}")
        if result["top_errors"]:
            print("最常見的錯誤（答案 → 程式）：")
            for pair, count in result["top_errors"]:
                print(f"  {pair}：{count * STEP:.1f} 秒")
    return result


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    if not os.path.exists(sys.argv[1]) or not os.path.exists(sys.argv[2]):
        print("找不到檔案，請確認路徑")
        sys.exit(1)
    evaluate(sys.argv[1], sys.argv[2])
