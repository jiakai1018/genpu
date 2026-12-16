"""
chord_tools.py — 和弦名稱的共用工具（chord_recognition.py 與 evaluate_chords.py 都會用到）

和弦在程式裡用 (根音, 種類, 低音) 表示：
    根音、低音：0～11（C=0, C#/Db=1, …, B=11）
    種類：'maj' 'min' '7' 'maj7' 'min7' 'sus4' 'dim' …（見 QUALITY_SUFFIX）
    整個和弦是 None 代表無和弦（N）
"""

NOTE_TO_NUM = {
    "C": 0, "B#": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "F": 5, "E#": 5, "F#": 6, "Gb": 6, "G": 7,
    "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11,
}
SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

QUALITY_SUFFIX = {
    "maj": "", "min": "m", "7": "7", "maj7": "maj7", "min7": "m7",
    "6": "6", "min6": "m6", "9": "9", "add9": "add9", "sus4": "sus4", "sus2": "sus2",
    "dim": "dim", "dim7": "dim7", "hdim7": "m7-5", "aug": "aug", "minmaj7": "mM7",
}
QUALITY_INTERVALS = {
    "maj": (0, 4, 7), "min": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10), "6": (0, 4, 7, 9), "min6": (0, 3, 7, 9), "9": (0, 4, 7, 10, 2),
    "add9": (0, 4, 7, 2), "sus4": (0, 5, 7), "sus2": (0, 2, 7), "dim": (0, 3, 6),
    "dim7": (0, 3, 6, 9), "hdim7": (0, 3, 6, 10), "aug": (0, 4, 8), "minmaj7": (0, 3, 7, 11),
}
TRIAD_OF = {
    "maj": "maj", "min": "min", "7": "maj", "maj7": "maj", "min7": "min", "6": "maj",
    "min6": "min", "9": "maj", "add9": "maj", "minmaj7": "min",
    "sus4": None, "sus2": None, "dim": None, "dim7": None, "hdim7": None, "aug": None,
}
QUALITY_ALIASES = {
    "": "maj", "maj": "maj", "M": "maj", "5": "maj", "add2": "add9", "add9": "add9",
    "m": "min", "min": "min", "-": "min", "madd9": "min",
    "7": "7", "dom7": "7", "9": "9", "maj9": "maj7", "13": "7", "11": "7",
    "maj7": "maj7", "M7": "maj7", "△7": "maj7", "Δ7": "maj7", "△": "maj7",
    "m7": "min7", "min7": "min7", "-7": "min7", "m9": "min7", "min9": "min7", "m11": "min7",
    "6": "6", "maj6": "6", "m6": "min6", "min6": "min6",
    "sus4": "sus4", "sus": "sus4", "7sus4": "sus4", "sus2": "sus2",
    "dim": "dim", "o": "dim", "dim7": "dim7", "o7": "dim7",
    "hdim7": "hdim7", "m7-5": "hdim7", "m7b5": "hdim7", "ø": "hdim7", "ø7": "hdim7",
    "aug": "aug", "+": "aug", "minmaj7": "minmaj7", "mM7": "minmaj7", "mmaj7": "minmaj7",
}


def to_triad(chord):
    """(根音, 種類, 低音) → 化成大小三和弦；sus、dim、aug 這類回傳 None。"""
    if chord is None or TRIAD_OF.get(chord[1]) is None:
        return None
    return (chord[0], TRIAD_OF[chord[1]], chord[2])

BASS_DEGREE = {"1": 0, "b2": 1, "2": 2, "b3": 3, "3": 4, "4": 5, "b5": 6, "5": 7,
               "#5": 8, "b6": 8, "6": 9, "bb7": 9, "b7": 10, "7": 11}

FLAT_MAJOR_KEYS = {1, 3, 5, 8, 10}
FLAT_MINOR_KEYS = {0, 2, 3, 5, 7, 10}


def uses_flats(key):
    """key = (根音, 'major' 或 'minor')。回傳這個調該不該用降記號。"""
    if key is None:
        return False
    tonic, mode = key
    return tonic in (FLAT_MAJOR_KEYS if mode == "major" else FLAT_MINOR_KEYS)


def note_name(num, flats=False):
    return (FLAT_NAMES if flats else SHARP_NAMES)[num % 12]


def parse_chord(text):
    """
    把各種寫法讀成 (根音, 種類, 低音)。
    支援吉他譜寫法（Am、G/B、Bbmaj7、C#m7、D♭）與 Harte 寫法（A:min、C:maj/3、G:7）。
    無和弦或認不得的寫法回傳 None。
    """
    text = text.strip().replace("♭", "b").replace("♯", "#").replace("（", "(").replace("）", ")")
    if text in ("", "N", "N.C.", "NC", "X"):
        return None

    bass_text = None
    if "/" in text:
        text, bass_text = text.split("/", 1)

    if len(text) >= 2 and text[1] in "#b":
        root_text, rest = text[:2], text[2:]
    else:
        root_text, rest = text[:1], text[1:]
    if root_text not in NOTE_TO_NUM:
        return None
    root = NOTE_TO_NUM[root_text]
    rest = rest.lstrip(":").split("(")[0]
    if rest not in QUALITY_ALIASES:
        if rest.startswith("m") and not rest.startswith("maj"):
            rest = "m"
        else:
            return None
    quality = QUALITY_ALIASES[rest]

    bass = root
    if bass_text:
        bass_text = bass_text.strip()
        if bass_text in NOTE_TO_NUM:
            bass = NOTE_TO_NUM[bass_text]
        elif bass_text in BASS_DEGREE:
            bass = (root + BASS_DEGREE[bass_text]) % 12
    return (root, quality, bass)


def chord_name(chord, flats=False):
    """(根音, 種類, 低音) → 吉他譜寫法，例如 'G/B'、'Bbmaj7'、'N'。"""
    if chord is None:
        return "N"
    root, quality, bass = chord
    name = note_name(root, flats) + QUALITY_SUFFIX[quality]
    if bass != root:
        name += "/" + note_name(bass, flats)
    return name


def key_name(key):
    if key is None:
        return "unknown"
    tonic, mode = key
    return note_name(tonic, uses_flats(key)) + " " + mode


def parse_key(text):
    """'C major'、'Db major'、'C# minor'、'Am'、'C' → (根音, 'major'/'minor')"""
    text = text.strip().replace("♭", "b").replace("♯", "#")
    if not text:
        return None
    parts = text.split()
    if len(parts) == 2:
        root, mode = parts
        mode = "minor" if mode.lower().startswith("min") else "major"
    elif text.endswith("m") and text[:-1] in NOTE_TO_NUM:
        root, mode = text[:-1], "minor"
    else:
        root, mode = text, "major"
    if root not in NOTE_TO_NUM:
        return None
    return (NOTE_TO_NUM[root], mode)


MAJOR_KEY_WEIGHTS = {
    (0, "maj"): 1.0, (5, "maj"): 0.8, (7, "maj"): 0.8, (9, "min"): 0.7,
    (2, "min"): 0.6, (4, "min"): 0.5, (4, "maj"): 0.3, (10, "maj"): 0.2, (5, "min"): 0.2,
}
MINOR_KEY_WEIGHTS = {
    (0, "min"): 1.0, (5, "min"): 0.8, (7, "maj"): 0.8, (8, "maj"): 0.7,
    (3, "maj"): 0.6, (10, "maj"): 0.6, (7, "min"): 0.4, (5, "maj"): 0.2,
}


def key_from_chords(segments):
    """
    用和弦判斷調性（第二版的作法，取代平均 Chroma 比對調性輪廓）。
    segments：[(開始, 結束, 和弦), ...]，和弦是 parse_chord 的格式。
    每個調依「各和弦在這個調裡的級數」加權計分，再加上開頭、結尾和弦是主和弦的加分。
    回傳 (調, 信心值 0～1)。
    """
    durations = {}
    for start, end, chord in segments:
        if to_triad(chord) is None:
            continue
        triad = (chord[0], TRIAD_OF[chord[1]])
        durations[triad] = durations.get(triad, 0.0) + (end - start)
    if not durations:
        return None, 0.0

    real = [chord for _, _, chord in segments if to_triad(chord) is not None]
    first = (real[0][0], TRIAD_OF[real[0][1]])
    last = (real[-1][0], TRIAD_OF[real[-1][1]])
    total = sum(durations.values())

    scores = {}
    for tonic in range(12):
        for mode, weights in (("major", MAJOR_KEY_WEIGHTS), ("minor", MINOR_KEY_WEIGHTS)):
            score = 0.0
            for (root, quality), dur in durations.items():
                score += weights.get(((root - tonic) % 12, quality), -0.3) * dur
            tonic_chord = (tonic, "maj" if mode == "major" else "min")
            if first == tonic_chord:
                score += 0.15 * total
            if last == tonic_chord:
                score += 0.10 * total
            scores[(tonic, mode)] = score / total

    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best, best_score = ranked[0]
    gap = best_score - ranked[1][1]
    confidence = max(0.0, min(1.0, gap / 0.3))
    return best, confidence
