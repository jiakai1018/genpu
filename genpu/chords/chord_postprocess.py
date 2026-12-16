"""
chord_postprocess.py — 和弦辨識的後處理：對齊拍點、找小節、用重複段落投票修正

    postprocess(audio_path, segments) → (新的 segments, 節拍資訊 dict)

1. 拍點：librosa 拍點偵測。若和弦平均維持 6 拍以上，代表偵測到的是八分音符，改用隔一拍。
2. 強拍（每小節第一拍）：流行歌幾乎都在小節開頭換和弦，所以試 4 種「哪一拍是第一拍」，
   選換和弦時間最常落在第一拍的那種（4/4 拍）。
3. 對齊：每一拍取「佔最久的和弦」，換和弦時間因此對齊到拍點，短於一拍的碎片自然消失。
4. 投票（預設關閉，實測 7 首平均只進步 0.2 個百分點，在誤差範圍內）：把每 4 小節當一個視窗，和後面每個視窗比對；和弦有 75% 以上相同就視為同一段音樂的重複，
   同一位置的拍子互相投票：
     - 有過半數的和弦 → 少數的改成多數，但先檢查這一拍自己的聲音：
       如果它自己的 Chroma 明顯比較像原本的和弦（差距超過 VOTE_MARGIN），就保留（避免把刻意的變化改掉）
     - 平手（例如主歌只唱兩次、兩次不一樣）→ 把所有重複拍子的 Chroma 加總再判斷，同樣做自身檢查
"""

import numpy as np

from genpu.chords.chord_tools import QUALITY_INTERVALS, TRIAD_OF

SR = 22050
HOP = 512
WINDOW_BARS = 4
MATCH_RATIO = 0.875      # 實測：0.75 會把不同段落誤認為重複（6 首平均從 92.0% 掉到 88～90%）
VOTE_MARGIN = -0.02      # 改和弦前，這一拍自己的聲音要「至少一樣像」新和弦
BEATS_PER_BAR = 4


def triad(chord):
    if chord is None or TRIAD_OF.get(chord[1]) is None:
        return None
    return (chord[0], TRIAD_OF[chord[1]])


def template(chord):
    vector = np.zeros(12)
    if chord is None:
        return vector
    for interval in QUALITY_INTERVALS[chord[1]]:
        vector[(chord[0] + interval) % 12] += 1.0
    vector[chord[0]] += 0.3
    return vector / np.linalg.norm(vector)


def fit_score(chroma, chord):
    """這一拍的聲音像不像這個和弦（Chroma 與和弦模板的餘弦相似度）。N 一律 0 分。"""
    if chord is None:
        return 0.0
    norm = np.linalg.norm(chroma)
    return float(template(chord) @ chroma / norm) if norm > 0 else 0.0


def bar_guess(segments):
    """從「換和弦的間隔」估計一小節多長：把換和弦時間做成脈衝序列，自相關最強的週期（1.2～5 秒）。"""
    changes = change_times(segments)
    if len(changes) < 6:
        return None
    step = 0.02
    train = np.zeros(int(changes[-1] / step) + 10)
    for t in changes:
        train[int(t / step)] = 1.0
    train = np.convolve(train, np.exp(-0.5 * (np.arange(-10, 11) / 4.0) ** 2), mode="same")
    corr = np.correlate(train, train, mode="full")[len(train) - 1:]
    lags = np.arange(len(corr)) * step
    mask = (lags >= 1.2) & (lags <= 5.0)
    if not mask.any():
        return None
    return float(lags[mask][np.argmax(corr[mask])])


def analyse(path, segments=None):
    import librosa

    y, sr = librosa.load(path, sr=SR, mono=True)
    harmonic, percussive = librosa.effects.hpss(y)
    tempo, beats = librosa.beat.beat_track(y=percussive + 0.5 * harmonic, sr=sr, hop_length=HOP, units="time")
    cqt = np.abs(librosa.cqt(harmonic, sr=sr, hop_length=HOP, fmin=librosa.midi_to_hz(48), n_bins=48))
    chroma = np.zeros((12, cqt.shape[1]))
    for b in range(48):
        chroma[b % 12] += np.log1p(cqt[b])
    times = librosa.frames_to_time(np.arange(cqt.shape[1]), sr=sr, hop_length=HOP)
    return np.asarray(beats, dtype=float), chroma, times, len(y) / sr, float(np.atleast_1d(tempo)[0])


def chord_at(segments, t):
    for start, end, chord in segments:
        if start <= t < end:
            return chord
    return None


def label_beats(segments, grid):
    """每一拍取佔最久的和弦。"""
    labels = []
    for a, b in zip(grid[:-1], grid[1:]):
        cover = {}
        for start, end, chord in segments:
            overlap = min(b, end) - max(a, start)
            if overlap > 0:
                cover[chord] = cover.get(chord, 0) + overlap
        labels.append(max(cover, key=cover.get) if cover else None)
    return labels


def change_times(segments):
    times, previous = [], "start"
    for start, _, chord in segments:
        if triad(chord) != triad(previous) and chord is not None:
            times.append(start)
        previous = chord
    return times


def choose_bars(beats, segments):
    """
    找小節：試「一小節＝2、4、8 個偵測到的拍點」與每種起點，
    分數＝（落在小節開頭的換和弦比例）×（有換和弦的小節比例）。
    小節切太短 → 很多小節沒換和弦（第二項變小）；切太長 → 很多換和弦落在小節中間（第一項變小）。
    回傳每小節開頭的時間。
    """
    changes = change_times(segments)
    if len(beats) < 8 or len(changes) < 4:
        return beats[::BEATS_PER_BAR]
    best, best_score = None, -1.0
    for size in (2, 4, 8):
        for phase in range(size):
            downbeats = beats[phase::size]
            if len(downbeats) < 4:
                continue
            period = float(np.median(np.diff(downbeats)))
            if not 1.2 <= period <= 5.0:
                continue
            tolerance = 0.12 * period
            on_start = [t for t in changes if np.min(np.abs(downbeats - t)) <= tolerance]
            precision = len(on_start) / len(changes)
            first, last = changes[0], changes[-1]
            inside = downbeats[(downbeats >= first - tolerance) & (downbeats <= last + tolerance)]
            covered = sum(1 for d in inside if np.min(np.abs(np.asarray(changes) - d)) <= tolerance)
            coverage = covered / max(1, len(inside))
            score = precision * coverage
            if score > best_score:
                best, best_score = downbeats, score
    return best


def quarter_grid(downbeats, duration):
    """把每個小節平均切成 4 拍（投票用的單位）。"""
    grid = []
    for a, b in zip(downbeats[:-1], downbeats[1:]):
        grid += list(np.linspace(a, b, BEATS_PER_BAR + 1)[:-1])
    grid.append(downbeats[-1])
    return np.asarray(grid, dtype=float)


def hits(grid, times):
    if len(grid) == 0:
        return 0
    period = float(np.median(np.diff(grid))) if len(grid) > 1 else 1.0
    tolerance = 0.25 * period
    return sum(1 for t in times if np.min(np.abs(grid - t)) <= tolerance)


def beat_chroma(chroma, times, grid):
    out = []
    for a, b in zip(grid[:-1], grid[1:]):
        mask = (times >= a) & (times < b)
        out.append(chroma[:, mask].mean(axis=1) if mask.any() else np.zeros(12))
    return out


def vote(labels, chromas, first_beat):
    """用重複段落投票。labels 是每一拍的和弦；first_beat 是第一個強拍在 labels 裡的位置。"""
    n = len(labels)
    window = WINDOW_BARS * BEATS_PER_BAR
    starts = list(range(first_beat, n - window + 1, BEATS_PER_BAR))
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    keys = [triad(c) for c in labels]
    for a_index, a in enumerate(starts):
        for b in starts[a_index + WINDOW_BARS:]:
            pairs = [(keys[a + k], keys[b + k]) for k in range(window)]
            known = [(x, y) for x, y in pairs if x is not None or y is not None]
            if len(known) < window * 0.75:
                continue
            same = sum(1 for x, y in known if x == y and x is not None)
            if same >= MATCH_RATIO * window:
                for k in range(window):
                    parent[find(a + k)] = find(b + k)

    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    fixed = list(labels)
    changes = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        tally = {}
        for i in members:
            if keys[i] is not None:
                tally[keys[i]] = tally.get(keys[i], 0) + 1
        if not tally:
            continue
        ranked = sorted(tally.items(), key=lambda kv: -kv[1])
        if ranked[0][1] * 2 > len(members):
            winner = ranked[0][0]
        else:
            pooled = sum(chromas[i] for i in members)
            candidates = [k for k, v in ranked if v == ranked[0][1]]
            winner = max(candidates, key=lambda k: fit_score(pooled, (k[0], k[1], k[0])))
        full = [labels[i] for i in members if keys[i] == winner]
        replacement = max(set(full), key=full.count)
        for i in members:
            if keys[i] == winner:
                continue
            own = chromas[i]
            if fit_score(own, replacement) >= fit_score(own, labels[i]) - VOTE_MARGIN:
                fixed[i] = replacement
                changes += 1
    return fixed, changes


def rebuild(labels, grid, segments, duration):
    out = []
    head = [(s, min(e, grid[0]), c) for s, e, c in segments if s < grid[0]]
    out += [seg for seg in head if seg[1] - seg[0] > 0.05]
    for chord, a, b in zip(labels, grid[:-1], grid[1:]):
        if out and out[-1][2] == chord and abs(out[-1][1] - a) < 1e-6:
            out[-1] = (out[-1][0], b, chord)
        else:
            out.append((float(a), float(b), chord))
    tail = [(max(s, grid[-1]), e, c) for s, e, c in segments if e > grid[-1]]
    for seg in tail:
        if seg[1] - seg[0] > 0.05:
            if out and out[-1][2] == seg[2]:
                out[-1] = (out[-1][0], seg[1], seg[2])
            else:
                out.append(seg)
    return out


def overwrite(segments, grid, before, after):
    """只把投票改掉的拍子覆蓋回原本的和弦序列，其他地方保留模型原本的換和弦時間。"""
    out = list(segments)
    for i, (old, new) in enumerate(zip(before, after)):
        if old == new:
            continue
        a, b = float(grid[i]), float(grid[i + 1])
        piece = []
        for s, e, c in out:
            if e <= a or s >= b:
                piece.append((s, e, c))
                continue
            if s < a:
                piece.append((s, a, c))
            if e > b:
                piece.append((b, e, c))
        piece.append((a, b, new))
        out = sorted(piece)
    merged = []
    for s, e, c in out:
        if merged and merged[-1][2] == c and abs(merged[-1][1] - s) < 1e-6:
            merged[-1] = (merged[-1][0], e, c)
        else:
            merged.append((s, e, c))
    return merged


def postprocess(path, segments, use_vote=False, snap=False):
    beats, chroma, times, duration, tempo = analyse(path, segments)
    if len(beats) < 8 or not segments:
        return segments, {"beats": [], "downbeats": [], "bpm": tempo, "changes": 0}
    downbeats = np.asarray(choose_bars(beats, segments), dtype=float)
    grid = quarter_grid(downbeats, duration)
    phase = 0
    labels = label_beats(segments, grid)
    voted = 0
    fixed = labels
    if use_vote:
        fixed, voted = vote(labels, beat_chroma(chroma, times, grid), phase)
    new_segments = rebuild(fixed, grid, segments, duration) if snap else overwrite(segments, grid, labels, fixed)
    bar = float(np.median(np.diff(downbeats)))
    info = {"beats": [round(float(b), 3) for b in grid],
            "downbeats": [round(float(b), 3) for b in downbeats],
            "bar_seconds": round(bar, 3), "bpm": round(60.0 * BEATS_PER_BAR / bar, 1), "changes": voted}
    return new_segments, info
