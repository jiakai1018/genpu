"""
chord_recognition.py — F4 和弦與調性辨識（第二版）｜負責人：陳佳楷

對外函式（組內約定的介面）：
    recognize_chords(song_id, data_dir="data", method="deep", mode="full")
        讀 data/separated/S001_accomp.wav（沒有分軌檔就讀 data/audio/S001.*）
        寫 data/chords/S001.csv，欄位：song_id, start, end, chord, key（秒）

    recognize_file(audio_path, method="deep", mode="full")
        直接辨識任一個音檔，回傳 (segments, key, info)，測試時用。

兩種辨識方法：
    method="deep"      深度學習模型 lv-chordia（ISMIR 2019，MIT 授權，權重包在套件裡）
                       pip install lv-chordia；可辨識七和弦、sus、dim 與轉位。預設用這個
    method="template"  第二版模板比對（只需要 librosa，不需要 torch），當備案與對照組

模板法第二版相對第一版的改進（對應「和弦辨識測試紀錄」的發現）：
    1. 跟著拍點切和弦：每一拍取中位數，再用 Viterbi 平滑，減少一小節內亂跳
    2. 和弦只看中高頻（C3 以上），低音另外偵測 → 可以輸出 G/B、C/E 這類轉位和弦
    3. 先做 HPSS 去掉鼓的打擊聲
    4. 用和弦判斷調性（第一版用平均 Chroma，小調和七和弦多的歌容易錯）
    5. 依調性決定寫升記號或降記號（Db 調寫 Db、Bb，不寫 C#、A#）
    6. mode="full" 時加入 7、maj7、m7 模板
    7. 模板裡也放進泛音（每個和弦音的第 2～6 泛音），減少 C↔Em、G↔Bm 互認
    8. 低音用「最低而且夠響的局部峰值」，避免低頻洩漏到相鄰半音

命令列用法：
    python chord_recognition.py S001
    python chord_recognition.py --file test_audio/syn1_basic.wav --out results/syn1.csv
    python chord_recognition.py S001 --method template
"""

import argparse
import csv
import glob
import os

import numpy as np

from genpu.chords.chord_tools import (QUALITY_INTERVALS, chord_name, key_from_chords, key_name,
                         parse_chord, to_triad, uses_flats)

SR = 22050
HOP = 512
FMIN_MIDI = 24          # C1
N_BINS = 72             # C1～B6
BASS_BINS = range(4, 40)      # E1～D#4，在這個範圍找「最低而且夠響的音」當低音
TREBLE_BINS = range(24, 72)   # C3 以上，用來判斷和弦本身

HARMONIC_SEMITONES = [0, 12, 19, 24, 28, 31]   # 第 1～6 泛音離基音幾個半音
HARMONIC_DECAY = 0.4    # 模板也放進泛音：每高一個泛音強度乘 0.6（解決 C↔Em、G↔Bm 互認）
P_STAY = 0.6            # Viterbi：下一拍維持同一個和弦的機率
SEVENTH_PENALTY = 0.93  # 七和弦模板打折，避免三和弦被硬認成七和弦
BASS_ROOT_BONUS = 0.12  # 低音剛好是根音時加分（分辨 Em 和 G 這種共用兩音的和弦）
SILENCE_RATIO = 0.06    # 能量低於整首 95 百分位的這個比例 → 視為無和弦 N
BASS_THRESHOLD = 0.45   # 低音＝能量超過這個範圍最大值 45% 的最低音
SLASH_SHARE = 0.6       # 一段和弦裡，低音有六成以上的拍都是同一個非根音的和弦音，才寫成轉位


def build_templates(mode):
    qualities = ["maj", "min"] if mode == "triad" else ["maj", "min", "7", "maj7", "min7"]
    chords, templates = [], []
    for root in range(12):
        for quality in qualities:
            vector = np.zeros(12)
            for interval in QUALITY_INTERVALS[quality]:
                for harmonic, semitones in enumerate(HARMONIC_SEMITONES):
                    vector[(root + interval + semitones) % 12] += HARMONIC_DECAY ** harmonic
            vector[root] += 0.2
            vector /= np.linalg.norm(vector)
            chords.append((root, quality))
            templates.append(vector)
    return chords, np.array(templates)


def fold_to_chroma(spectrum, bins):
    chroma = np.zeros((12, spectrum.shape[1]))
    for b in bins:
        chroma[(FMIN_MIDI + b) % 12] += spectrum[b]
    return chroma


def lowest_notes(bass_spectrum):
    """每一拍找最低而且夠響的音，回傳 12×拍數 的 one-hot 矩陣（那一拍的低音音級＝1）。"""
    result = np.zeros((12, bass_spectrum.shape[1]))
    for beat in range(bass_spectrum.shape[1]):
        column = bass_spectrum[:, beat]
        if column.max() <= 1e-6:
            continue
        padded = np.concatenate([[0.0], column, [0.0]])
        peaks = (column >= padded[:-2]) & (column >= padded[2:])
        loud = np.nonzero(peaks & (column >= BASS_THRESHOLD * column.max()))[0]
        if len(loud):
            result[(FMIN_MIDI + BASS_BINS[0] + loud[0]) % 12, beat] = 1.0
    return result


def analyse_audio(path):
    import librosa

    y, sr = librosa.load(path, sr=SR, mono=True)
    tuning = librosa.estimate_tuning(y=y, sr=sr)
    y_harmonic, y_percussive = librosa.effects.hpss(y)

    tempo, beat_frames = librosa.beat.beat_track(y=y_percussive + 0.5 * y_harmonic, sr=sr, hop_length=HOP)
    cqt = np.abs(librosa.cqt(y_harmonic, sr=sr, hop_length=HOP,
                             fmin=librosa.midi_to_hz(FMIN_MIDI), n_bins=N_BINS,
                             bins_per_octave=12, tuning=tuning))
    cqt = np.log1p(cqt)

    n_frames = cqt.shape[1]
    beat_frames = np.unique(np.clip(beat_frames, 0, n_frames))
    if len(beat_frames) < 4:
        beat_frames = np.arange(0, n_frames, int(0.5 * sr / HOP))
    boundaries = np.concatenate([[0], beat_frames, [n_frames]])
    boundaries = np.unique(boundaries)

    treble = librosa.util.sync(fold_to_chroma(cqt, TREBLE_BINS), boundaries, aggregate=np.median, pad=False)
    bass = lowest_notes(librosa.util.sync(cqt[list(BASS_BINS)], boundaries, aggregate=np.median, pad=False))
    times = librosa.frames_to_time(boundaries, sr=sr, hop_length=HOP)

    info = {"tuning": float(tuning), "tempo": float(np.atleast_1d(tempo)[0]), "duration": len(y) / sr}
    return treble, bass, times, info


def decode(treble, bass, mode):
    import librosa

    chords, templates = build_templates(mode)
    energy = treble.sum(axis=0)
    silent = energy < SILENCE_RATIO * (np.percentile(energy, 95) + 1e-9)

    treble_norm = treble / (np.linalg.norm(treble, axis=0, keepdims=True) + 1e-9)
    bass_norm = bass

    scores = templates @ treble_norm
    for i, (root, quality) in enumerate(chords):
        if quality not in ("maj", "min"):
            scores[i] *= SEVENTH_PENALTY
        scores[i] += BASS_ROOT_BONUS * bass_norm[root]

    n_states = len(chords) + 1
    full = np.vstack([scores, np.full((1, scores.shape[1]), 0.0)])
    full[-1, silent] = 10.0
    full[:-1, silent] = -10.0
    probs = np.exp(full * 25.0)
    probs /= probs.sum(axis=0, keepdims=True)

    transition = librosa.sequence.transition_loop(n_states, P_STAY)
    path = librosa.sequence.viterbi_discriminative(probs, transition)
    labels = [None if s == len(chords) else chords[s] for s in path]
    return labels, bass


def add_bass_notes(segments, bass, times):
    """每段和弦看低音最強的音級；如果是和弦的三音、五音或七音而且夠明顯，就寫成轉位。"""
    result = []
    for start, end, chord, beat_range in segments:
        if chord is None:
            result.append((start, end, None))
            continue
        root, quality = chord
        profile = bass[:, beat_range[0]:beat_range[1]].mean(axis=1)
        lowest = int(np.argmax(profile))
        tones = {(root + i) % 12 for i in QUALITY_INTERVALS[quality]}
        clear = profile[lowest] >= SLASH_SHARE
        bass_note = lowest if (lowest != root and lowest in tones and clear) else root
        result.append((start, end, (root, quality, bass_note)))
    return result


def merge_beats(labels, times):
    segments = []
    start_index = 0
    for i in range(1, len(labels) + 1):
        if i == len(labels) or labels[i] != labels[start_index]:
            segments.append((float(times[start_index]), float(times[i]), labels[start_index], (start_index, i)))
            start_index = i
    return segments


def recognize_with_template(path, mode="triad"):
    treble, bass, times, info = analyse_audio(path)
    labels, bass = decode(treble, bass, mode)
    segments = add_bass_notes(merge_beats(labels, times), bass, times)
    return segments, info


def recognize_with_deep(path, mode="full"):
    """
    深度學習模型 lv-chordia（Jiang et al., ISMIR 2019 大詞彙和弦辨識，MIT 授權）。
    預訓練權重直接包在 PyPI 套件裡：pip install lv-chordia
    mode="triad" 時把七和弦等化成大小三和弦，但保留轉位；mode="full" 保留七和弦、sus、dim。
    """
    import importlib.util
    import json
    import subprocess
    import sys
    if importlib.util.find_spec("lv_chordia") is None:
        raise ImportError("深度學習模型需要先安裝：pip install lv-chordia")

    # 在獨立的程序裡用 CPU 執行。
    # lv-chordia 只在 sys.prefix/share/lv-chordia/cache_data 找模型權重；Colab 的 pip 把權重裝在 /usr/local 底下，
    # 而 sys.prefix 是 /usr → 找不到權重時它不會報錯，而是用「隨機參數」跑，整首輸出 N。
    # 所以這裡自己找到權重資料夾，再告訴 lv-chordia。
    script = r"""
import glob, json, os, site, sys, sysconfig, warnings
warnings.simplefilter('ignore')
roots = [sys.prefix, sys.base_prefix, '/usr/local', '/usr', site.getuserbase(), sysconfig.get_paths()['data']]
roots += [os.path.dirname(os.path.dirname(os.path.dirname(p))) for p in site.getsitepackages()]
found = None
for root in roots:
    path = os.path.join(root, 'share', 'lv-chordia', 'cache_data')
    if glob.glob(os.path.join(path, '*.sdict')):
        found = path
        break
if found is None:
    hits = glob.glob('/usr/**/lv-chordia/cache_data', recursive=True)
    found = hits[0] if hits else None
if found is None:
    sys.exit('找不到 lv-chordia 的模型權重（*.sdict），請重新 pip install lv-chordia')
from lv_chordia.chord_recognition import chord_recognition
for name, module in list(sys.modules.items()):
    if name.startswith('lv_chordia') and hasattr(module, 'CACHE_DATA_PATH'):
        module.CACHE_DATA_PATH = found
r = chord_recognition(audio_path=sys.argv[1], chord_dict_name='submission')
print('@@RESULT@@' + json.dumps(r))
"""
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="")
    done = subprocess.run([sys.executable, "-c", script, os.path.abspath(path)],
                          capture_output=True, text=True, env=env)
    marker = [line for line in done.stdout.splitlines() if line.startswith("@@RESULT@@")]
    if done.returncode != 0 or not marker:
        tail = " / ".join((done.stderr or done.stdout).strip().splitlines()[-4:])
        raise RuntimeError(f"lv-chordia 執行失敗：{tail}")
    raw = json.loads(marker[-1][len("@@RESULT@@"):])

    segments = []
    for item in raw:
        chord = parse_chord(item["chord"])
        if chord is not None and mode == "triad":
            chord = to_triad(chord) or chord
        start, end = float(item["start_time"]), float(item["end_time"])
        if segments and segments[-1][2] == chord:
            segments[-1] = (segments[-1][0], end, chord)
        else:
            segments.append((start, end, chord))
    segments = [seg for seg in segments if seg[1] - seg[0] >= 0.05]
    if not any(chord is not None for _, _, chord in segments):
        detail = done.stderr.strip().splitlines()[-4:]
        raise RuntimeError(f"lv-chordia 沒有輸出任何和弦（原始輸出前 3 筆：{raw[:3]!r}；訊息：{' / '.join(detail)}）")
    return segments, {}


def recognize_file(audio_path, method="deep", mode="full"):
    """辨識一個音檔。回傳 (segments, key)；segments = [(開始秒, 結束秒, 和弦), ...]。"""
    if method == "template":
        segments, info = recognize_with_template(audio_path, mode)
    elif method == "deep":
        segments, info = recognize_with_deep(audio_path, mode)
    else:
        raise ValueError("method 只能是 'deep' 或 'template'")

    key, confidence = key_from_chords(segments)
    info["key_confidence"] = confidence
    return segments, key, info


def write_csv(song_id, segments, key, out_path):
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    flats = uses_flats(key)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["song_id", "start", "end", "chord", "key"])
        for start, end, chord in segments:
            writer.writerow([song_id, f"{start:.2f}", f"{end:.2f}", chord_name(chord, flats), key_name(key)])


def find_input(song_id, data_dir, method="template"):
    """深度學習模型用原始混音（它是用含人聲的完整歌曲訓練的，實測〈小手拉大手〉原曲 86.7% > 伴奏 82.6%）；
    模板法用分軌後的伴奏（人聲會干擾 Chroma）。"""
    originals = glob.glob(os.path.join(data_dir, "audio", f"{song_id}.*"))
    if method == "deep" and originals:
        return originals[0]
    for ext in (".mp3", ".wav"):
        accomp = os.path.join(data_dir, "separated", f"{song_id}_accomp{ext}")
        if os.path.exists(accomp):
            return accomp
    if originals:
        print(f"[提醒] 找不到分軌後的伴奏 {accomp}，改用原始音檔（人聲可能干擾和弦）")
        return originals[0]
    raise FileNotFoundError(f"找不到 {song_id} 的音檔：{accomp} 或 {data_dir}/audio/{song_id}.*")


def recognize_chords(song_id, data_dir="data", method="deep", mode="full", use_vote=False):
    """
    組內約定的介面：辨識 song_id 的和弦，寫出 data/chords/<song_id>.csv 並回傳路徑。
    另外找出小節線，存成 data/chords/<song_id>_beats.json（和弦譜畫小節線用）。
    use_vote=True 時用重複段落投票修正和弦（實測平均只進步 0.2 個百分點，預設關閉）。
    """
    audio_path = find_input(song_id, data_dir, method)
    segments, key, info = recognize_file(audio_path, method, mode)
    out_path = os.path.join(data_dir, "chords", f"{song_id}.csv")
    try:
        import json
        from genpu.chords.chord_postprocess import postprocess
        originals = glob.glob(os.path.join(data_dir, "audio", f"{song_id}.*"))
        segments, beat_info = postprocess(originals[0] if originals else audio_path, segments, use_vote=use_vote)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(os.path.join(data_dir, "chords", f"{song_id}_beats.json"), "w", encoding="utf-8") as f:
            json.dump(beat_info, f)
        print(f"[小節] {song_id}：每小節約 {beat_info.get('bar_seconds', 0):.2f} 秒（{beat_info.get('bpm', 0):.0f} BPM）"
              + (f"，投票修正 {beat_info['changes']} 拍" if use_vote else ""))
    except Exception as error:
        print(f"[小節] {song_id} 找不到小節線：{type(error).__name__}: {error}")
    write_csv(song_id, segments, key, out_path)

    print(f"[和弦] {song_id}：調性 {key_name(key)}（信心 {info['key_confidence']:.0%}），"
          f"{sum(1 for s in segments if s[2] is not None)} 段和弦，已存到 {out_path}")
    if "tempo" in info:
        print(f"       速度約 {info['tempo']:.0f} BPM，音準偏移 {info['tuning']:+.2f} 半音")
    return out_path


def main():
    parser = argparse.ArgumentParser(description="和弦與調性辨識")
    parser.add_argument("song_id", nargs="?", help="例如 S001")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--file", help="直接辨識這個音檔（測試用）")
    parser.add_argument("--out", help="搭配 --file：輸出 CSV 路徑")
    parser.add_argument("--method", default="deep", choices=["deep", "template"])
    parser.add_argument("--mode", default="full", choices=["triad", "full"],
                        help="triad＝只有大小三和弦；full＝加上 7、maj7、m7")
    args = parser.parse_args()

    if args.file:
        segments, key, info = recognize_file(args.file, args.method, args.mode)
        name = os.path.splitext(os.path.basename(args.file))[0]
        out = args.out or os.path.join("results", f"{name}.csv")
        write_csv(name, segments, key, out)
        flats = uses_flats(key)
        print(f"調性：{key_name(key)}（信心 {info['key_confidence']:.0%}）  已存到 {out}")
        print(" ".join(chord_name(c, flats) for _, _, c in segments[:24]))
    elif args.song_id:
        recognize_chords(args.song_id, args.data_dir, args.method, args.mode)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
