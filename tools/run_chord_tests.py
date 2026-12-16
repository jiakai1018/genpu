"""
run_chord_tests.py — 一次跑完所有測試歌，產生 TC6 正確率表

做的事：
    1. 找出 answers/ 裡每一份參考答案（<名稱>_bars.txt 或 <名稱>_ref.csv）
    2. 在 test_audio/ 找同名音檔（wav、mp3、m4a、flac）
    3. 用 chord_recognition 辨識，結果存到 results/<方法>/<名稱>.csv
    4. 跟參考答案比對，印出表格，並存成 results/<方法>_summary.csv
    調性正確答案寫在 answers/keys.csv（name,key），留空代表不計調性。

用法：
    python -m tools.make_test_set          # 第一次先產生合成測試組
    python -m tools.run_chord_tests              # 深度學習模型 lv-chordia（預設）
    python -m tools.run_chord_tests --method template # 第二版模板法（對照組）
    python -m tools.run_chord_tests --only syn8 # 只跑名稱含「syn8」的

repo 只附合成測試組的答案；真實歌曲的答案與音檔不在 repo 內（著作權），
自己放進 answers/、test_audio/ 才會一起跑，找不到同名音檔的答案會略過。
"""

import argparse
import csv
import glob
import os

from genpu.chords.chord_recognition import recognize_file, write_csv
from genpu.chords.chord_tools import key_name, parse_key
from tools.evaluate_chords import evaluate

AUDIO_TYPES = (".wav", ".mp3", ".m4a", ".flac")


def find_tests(only=None):
    tests = []
    for path in sorted(glob.glob(os.path.join("answers", "*_bars.txt")) +
                       glob.glob(os.path.join("answers", "*_ref.csv"))):
        name = os.path.basename(path).rsplit("_", 1)[0]
        if only and only not in name:
            continue
        audio = next((os.path.join("test_audio", name + ext) for ext in AUDIO_TYPES
                      if os.path.exists(os.path.join("test_audio", name + ext))), None)
        if audio is None:
            print(f"[略過] {name}：test_audio/ 裡找不到同名音檔")
            continue
        tests.append((name, audio, path))
    return tests


def read_keys():
    path = os.path.join("answers", "keys.csv")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig") as f:
        return {row["name"]: row["key"] for row in csv.DictReader(f)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", default="deep", choices=["deep", "template"])
    parser.add_argument("--mode", default="full", choices=["triad", "full"])
    parser.add_argument("--only", help="只跑名稱含這段文字的測試")
    args = parser.parse_args()

    keys = read_keys()
    tests = find_tests(args.only)
    if not tests:
        print("沒有可以跑的測試。先執行 python -m tools.make_test_set，或把音檔放進 test_audio/、答案放進 answers/")
        return

    out_dir = os.path.join("results", args.method)
    rows = []
    for name, audio, answer in tests:
        segments, key, info = recognize_file(audio, args.method, args.mode)
        pred_path = os.path.join(out_dir, f"{name}.csv")
        write_csv(name, segments, key, pred_path)
        result = evaluate(pred_path, answer, verbose=False)

        expected = parse_key(keys.get(name, ""))
        if expected is None:
            key_mark = "—"
        else:
            key_mark = "✓" if expected == key else "✗"
        errors = "；".join(f"{pair} {count / 10:.0f}s" for pair, count in result["top_errors"][:2])
        rows.append([name, f"{result['triad']:.0%}", f"{result['root']:.0%}", f"{result['with_bass']:.0%}",
                     keys.get(name, "") or "（不計）", key_name(key), key_mark, errors, result["seconds"],
                     result["triad"]])
        print(f"{name:<18} 三和弦 {result['triad']:>4.0%}  根音 {result['root']:>4.0%}  "
              f"含轉位 {result['with_bass']:>4.0%}  調性 {key_name(key):<9} {key_mark}  {errors}")

    seconds = sum(r[8] for r in rows)
    weighted = sum(r[8] * r[9] for r in rows) / seconds
    judged = [r for r in rows if r[6] != "—"]
    key_correct = sum(1 for r in judged if r[6] == "✓")
    print("-" * 60)
    print(f"全部 {len(rows)} 首（{seconds:.0f} 秒）：三和弦正確率 {weighted:.1%}；調性 {key_correct}/{len(judged)} 正確")
    print("TC6 標準：大小三和弦逐拍正確率 60% 以上 →", "通過" if weighted >= 0.6 else "未通過")

    os.makedirs("results", exist_ok=True)
    summary = os.path.join("results", f"{args.method}_summary.csv")
    with open(summary, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["名稱", "三和弦正確", "根音正確", "含轉位正確", "正確調性", "程式調性", "調性", "主要錯誤"])
        for row in rows:
            writer.writerow(row[:8])
        writer.writerow(["合計（依時間加權）", f"{weighted:.1%}", "", "", "", "", f"{key_correct}/{len(judged)}", ""])
    print(f"表格已存到 {summary}（可以用 Excel／Google 試算表打開貼進報告）")


if __name__ == "__main__":
    main()
