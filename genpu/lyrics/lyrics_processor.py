"""
lyrics_processor.py — F2 人聲分軌、F3 歌詞與時間戳記、F7 貼上正確歌詞重新對齊｜負責人：陳佳楷

對外函式（組內約定的介面）：
    process_lyrics(song_id, lyrics_text=None, data_dir="data", model_size="medium")
        1. 分軌：data/audio/S001.* → data/separated/S001_vocals.wav、S001_accomp.wav
        2. 沒給 lyrics_text：Whisper 從人聲辨識歌詞＋時間
           有給 lyrics_text（F7）：用使用者貼的正確歌詞，只對齊時間（stable-ts）
        3. 簡體轉繁體（OpenCC）
        4. 寫出 data/lyrics/S001.srt（一句一段）與 data/lyrics/S001_words.json（每個字的時間，排和弦譜用）

需要的套件（Colab 用 GPU 執行）：
    pip install demucs stable-ts opencc-python-reimplemented
沒裝 demucs 時會直接用原始音檔辨識（人聲會被伴奏干擾，錯字比較多）。

命令列用法：
    python lyrics_processor.py S001
    python lyrics_processor.py S001 --lyrics 正確歌詞.txt
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

from genpu.core.whisper_opts import transcribe_kwargs, with_size_fallback

MAX_LINE_CHARS = 18       # 一句超過這麼多字，就在停頓最長的地方切開
LINE_GAP_SPLIT = 0.6      # 字和字之間停頓超過這麼多秒，也切成新的一句
INITIAL_PROMPT = "以下是一首華語流行歌曲的歌詞，使用繁體中文。"

_MODELS = {}


def find_audio(song_id, data_dir):
    matches = glob.glob(os.path.join(data_dir, "audio", f"{song_id}.*"))
    if not matches:
        raise FileNotFoundError(f"找不到 {data_dir}/audio/{song_id}.*")
    return matches[0]


def stem_path(song_id, kind, data_dir="data"):
    """找分軌檔（kind＝vocals 或 accomp）：新版存 mp3，舊版是 wav。找不到回傳 None。"""
    for ext in (".mp3", ".wav"):
        path = os.path.join(data_dir, "separated", f"{song_id}_{kind}{ext}")
        if os.path.exists(path):
            return path
    return None


def to_mp3(wav_path):
    """WAV（4 分鐘約 43 MB）轉成 mp3（約 4 MB），成功才刪掉 WAV。回傳新路徑。"""
    mp3_path = os.path.splitext(wav_path)[0] + ".mp3"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_path, "-b:a", "160k", mp3_path], check=True)
        if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0:
            os.remove(wav_path)
            return mp3_path
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return wav_path


def compact_storage(data_dir="data"):
    """節省雲端硬碟：把舊的分軌 WAV 轉成 mp3、刪掉舊版存在雲端的離線 HTML（現在改放暫存區）。"""
    saved = 0
    for wav in glob.glob(os.path.join(data_dir, "separated", "*.wav")):
        before = os.path.getsize(wav)
        new = to_mp3(wav)
        if new != wav:
            saved += before - os.path.getsize(new)
    for html_file in glob.glob(os.path.join(data_dir, "sheets", "S*.html")):
        if not html_file.endswith("_web.html"):
            saved += os.path.getsize(html_file)
            os.remove(html_file)
    if saved:
        print(f"[空間] 已幫雲端硬碟騰出 {saved / 1024 / 1024:.0f} MB")
    return saved


def separate(song_id, data_dir="data"):
    """F2：用 Demucs 分出人聲與伴奏，存成 mp3（省空間）。已經分過就直接回傳。"""
    out_dir = os.path.join(data_dir, "separated")
    vocals, accomp = stem_path(song_id, "vocals", data_dir), stem_path(song_id, "accomp", data_dir)
    if vocals and accomp:
        return vocals, accomp

    os.makedirs(out_dir, exist_ok=True)
    vocals = os.path.join(out_dir, f"{song_id}_vocals.wav")
    accomp = os.path.join(out_dir, f"{song_id}_accomp.wav")
    audio = find_audio(song_id, data_dir)
    with tempfile.TemporaryDirectory() as tmp:
        command = [sys.executable, "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs", "-o", tmp, audio]
        try:
            subprocess.run(command, check=True, capture_output=True, text=True)
            stem = os.path.splitext(os.path.basename(audio))[0]
            shutil.move(os.path.join(tmp, "htdemucs", stem, "vocals.wav"), vocals)
            shutil.move(os.path.join(tmp, "htdemucs", stem, "no_vocals.wav"), accomp)
            print(f"[分軌] {song_id} 完成")
        except (subprocess.CalledProcessError, FileNotFoundError) as error:
            detail = getattr(error, "stderr", "") or str(error)
            print(f"[分軌] Demucs 無法執行，改用原始音檔（{detail.strip().splitlines()[-1] if detail.strip() else error}）")
            convert_to_wav(audio, vocals)
            shutil.copy(vocals, accomp)
    return to_mp3(vocals), to_mp3(accomp)


def convert_to_wav(source, target):
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", source, "-ac", "2", "-ar", "44100", target],
                       check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        import librosa
        import soundfile as sf
        y, sr = librosa.load(source, sr=44100, mono=False)
        sf.write(target, y.T if y.ndim > 1 else y, sr)


def to_traditional(text):
    """簡轉繁。用逐字轉換（s2tw），字數不會變，每個字的時間才對得上。"""
    global _CONVERTER
    if _CONVERTER is None:
        try:
            import opencc
            try:
                _CONVERTER = opencc.OpenCC("s2tw")
            except Exception:
                _CONVERTER = opencc.OpenCC("s2tw.json")
        except ImportError:
            print("[歌詞] 沒有安裝 OpenCC，略過簡轉繁（pip install opencc-python-reimplemented）")
            _CONVERTER = False
    if not _CONVERTER:
        return text
    converted = _CONVERTER.convert(text)
    for wrong, right in TAIWAN_FIXES.items():
        converted = converted.replace(wrong, right)
    return converted


_CONVERTER = None
TAIWAN_FIXES = {"臺": "台", "纔": "才", "祕": "秘", "牀": "床", "爲": "為", "着": "著"}


def evict_model(model_size):
    """記憶體不足後把快取的模型丟掉，否則它的權重還佔著顯示卡，下次呼叫也會重用壞掉的狀態。"""
    _MODELS.pop(model_size, None)


def _align_kwargs(align, fp32):
    """依 align 的簽名決定要帶哪些參數，不靠 try/except 亂猜。
    - original_split：簽名有這個名字（或有 **kwargs）才帶；它讓對齊後的行照原歌詞斷句。
    - fp16：只有簽名「明確列出」才帶。stable-ts 2.19.1 的 align 只有 **options，fp16 會在內部被
      AllOptions 當成多餘參數丟 TypeError，所以不能因為有 **kwargs 就帶。
    簽名讀不到時：先不帶 fp16、保留 original_split。"""
    import inspect
    options = {"language": "zh"}
    try:
        params = inspect.signature(align).parameters
    except (TypeError, ValueError):
        options["original_split"] = True
        return options
    has_var = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    if "original_split" in params or has_var:
        options["original_split"] = True
    if "fp16" in params:
        options.update(fp32)
    return options


def align_with_fallbacks(model, vocals_path, text, fp32):
    """stable-ts 的 align。先用簽名挑參數（_align_kwargs）；若仍因「某個我們帶的選用參數」被拒絕
    （TypeError 訊息點名該參數），只丟掉那個參數重試。其他原因的 TypeError 一律完整記錄後原樣拋出，
    不當成簽名問題吞掉。
    歷史問題：以前第一次呼叫帶 fp16 失敗，就誤以為是 original_split 不被接受而丟掉它，
    結果歌詞沒有照原文斷句（Colab 實測 0/10 句對得上 LRCLIB）。"""
    options = _align_kwargs(model.align, fp32)
    while True:
        try:
            return model.align(vocals_path, text, **options)
        except TypeError as error:
            message = str(error)
            culprits = [k for k in ("fp16", "original_split") if k in options and k in message]
            if not culprits:
                print(f"[對齊] align 發生 TypeError（不是參數簽名問題，不重試）：{message}")
                raise
            print(f"[對齊] align 不接受 {'、'.join(culprits)}，丟掉後重試：{message}")
            for key in culprits:
                del options[key]


def load_model(model_size):
    if model_size not in _MODELS:
        try:
            import stable_whisper
            _MODELS[model_size] = ("stable", stable_whisper.load_model(model_size))
        except ImportError:
            import whisper
            _MODELS[model_size] = ("whisper", whisper.load_model(model_size))
    return _MODELS[model_size]


def words_from_result(result):
    """把 stable-ts 或 whisper 的結果統一成 [{'start','end','words':[{'w','start','end'}]}]。"""
    segments = result.segments if hasattr(result, "segments") else result["segments"]
    lines = []
    for segment in segments:
        words = segment.words if hasattr(segment, "words") else segment.get("words", [])
        items = []
        for word in words or []:
            text = word.word if hasattr(word, "word") else word["word"]
            start = word.start if hasattr(word, "start") else word["start"]
            end = word.end if hasattr(word, "end") else word["end"]
            if text.strip():
                items.append({"w": text.strip(), "start": float(start), "end": float(end)})
        if not items:
            text = segment.text if hasattr(segment, "text") else segment["text"]
            start = segment.start if hasattr(segment, "start") else segment["start"]
            end = segment.end if hasattr(segment, "end") else segment["end"]
            if text.strip():
                items.append({"w": text.strip(), "start": float(start), "end": float(end)})
        if items:
            lines.append(items)
    return lines


def is_punctuation(text):
    """標點與符號（含 Whisper 常出現的全形、小型分號「﹔」）一律不算歌詞字。"""
    return all(unicodedata.category(ch)[0] in "PSZ" for ch in text)


def split_characters(words):
    """一個「詞」可能有好幾個中文字：平均分配時間給每個字。英文單字保持一整個。"""
    chars = []
    for word in words:
        text = to_traditional(word["w"])
        pieces = re.findall(r"[A-Za-z0-9']+|[^\sA-Za-z0-9']", text)
        if not pieces:
            continue
        step = (word["end"] - word["start"]) / len(pieces)
        for i, piece in enumerate(pieces):
            if is_punctuation(piece):
                continue
            chars.append({"c": piece, "start": round(word["start"] + i * step, 3),
                          "end": round(word["start"] + (i + 1) * step, 3)})
    return chars


def split_long_lines(lines):
    """Whisper 有時候把好幾句合成一段：在停頓最長的地方切開，直到每句不超過 MAX_LINE_CHARS 字。"""
    result = []
    for chars in lines:
        result.extend(split_line(chars))
    return result


def split_line(chars):
    if len(chars) < 2:
        return [chars] if chars else []
    gaps = [(chars[i + 1]["start"] - chars[i]["end"], i) for i in range(len(chars) - 1)]
    if len(chars) > MAX_LINE_CHARS:
        middle = [g for g in gaps if 3 <= g[1] < len(chars) - 4] or gaps
        cut = max(middle)[1]
    else:
        biggest = max(gaps)
        if biggest[0] <= LINE_GAP_SPLIT:
            return [chars]
        cut = biggest[1]
    return split_line(chars[:cut + 1]) + split_line(chars[cut + 1:])


CREDIT_WORDS = ("作詞", "作曲", "編曲", "詞", "曲", "演唱", "原唱", "製作", "監製", "和聲", "合聲", "吉他", "鋼琴",
                "貝斯", "鼓", "弦樂", "混音", "母帶", "錄音", "配唱", "OP", "SP", "Lyric", "Lyrics", "Composer",
                "Arrange", "Produce", "Mix", "Master", "Vocal", "Guitar", "Piano", "Bass", "Drum", "Record")
NOISE_PATTERNS = (
    re.compile(r"\blrc\s*(generated|made|produced)?\s*by\b", re.I),
    re.compile(r"^(produced|made|arranged|composed|written|lyrics?)\s+by\b", re.I),
    re.compile(r"(歌詞提供|動態歌詞|魔鏡歌詞網|轉載來自|mojim|qq音樂|網易雲音樂|kkbox|此歌曲為沒有填詞|純音樂\s*[,，]?\s*請欣賞)", re.I),
)
HEAD_NOISE_PATTERNS = (
    re.compile(r"(主題曲|片頭曲|片尾曲|插曲|推廣曲|宣傳曲|原聲帶|\bost\b)", re.I),
)


VARIANT_MAP = str.maketrans("傑臺裏爲着麼峯羣", "杰台裡為著么峰群")


def _norm_key(text):
    """轉繁、正規化常見異體字並移除空白與標點，方便比對標題／歌手雜訊行。"""
    s = to_traditional(text or "").translate(VARIANT_MAP).lower()
    return "".join(ch for ch in s if not is_punctuation(ch) and not ch.isspace())


def is_noise_lyric_line(line, title="", artist="", at_head=False):
    """判斷一行是否為 LRC 署名、製作名單，或「歌手 - 歌名」這類非歌詞標題行。"""
    text = to_traditional((line or "").strip())
    if not text:
        return True
    if re.match(r"^[\[【(（].*[\]】)）]$", text):
        return True
    if any(pat.search(text) for pat in NOISE_PATTERNS):
        return True
    if at_head and any(pat.search(text) for pat in HEAD_NOISE_PATTERNS):
        return True
    head = re.match(r"^([^：:]{1,16})[：:]", text)
    if head and any(word.lower() in head.group(1).lower() for word in CREDIT_WORDS):
        return True

    key = _norm_key(text)
    if not key:
        return True
    title_key = _norm_key(title)
    artist_key = _norm_key(artist)
    # 單獨只有歌手名，或是「歌手＋歌名／歌名＋歌手」組合行（不論位置皆非歌詞）
    if artist_key and key == artist_key:
        return True
    if title_key and artist_key and key in (title_key + artist_key, artist_key + title_key):
        return True
    # 尚未進入正式歌詞前的開頭單獨歌名行（例：《晴天》）；副歌裡唱到歌名則保留不刪
    if at_head and title_key and key == title_key:
        return True
    return False


def clean_user_lyrics(text, title="", artist=""):
    """貼上或從網路找到的歌詞：簡轉繁，去掉空行、[副歌]、作詞作曲、LRC 署名與開頭歌名歌手行，一行一句。"""
    lines = []
    for raw in (text or "").splitlines():
        line = to_traditional(raw.strip())
        if not line:
            continue
        if is_noise_lyric_line(line, title=title, artist=artist, at_head=(len(lines) == 0)):
            continue
        cleaned = re.sub(r"[\[【(（][^\]】)）]*[\]】)）]", "", line).strip()
        if not cleaned or is_punctuation(cleaned):
            continue
        if is_noise_lyric_line(cleaned, title=title, artist=artist, at_head=(len(lines) == 0)):
            continue
        lines.append(cleaned)
    return lines


def transcribe(vocals_path, model_size="medium", lyrics_lines=None):
    """載入模型並轉錄／對齊。medium 遇到顯示卡記憶體不足時退回 small（whisper_opts）。"""
    return with_size_fallback(lambda size: _transcribe(vocals_path, size, lyrics_lines), model_size,
                              on_fallback=evict_model)


def _transcribe(vocals_path, model_size, lyrics_lines):
    kind, model = load_model(model_size)
    fp32 = transcribe_kwargs()
    if lyrics_lines:
        if kind != "stable":
            raise ImportError("貼歌詞重新對齊（F7）需要 stable-ts：pip install stable-ts")
        text = "\n".join(lyrics_lines)
        result = align_with_fallbacks(model, vocals_path, text, fp32)
        lines = [split_characters(words) for words in words_from_result(result)]
        return [line for line in lines if line]

    options = dict(language="zh", initial_prompt=INITIAL_PROMPT, condition_on_previous_text=False, **fp32)
    if kind == "stable":
        result = model.transcribe(vocals_path, **options)
    else:
        result = model.transcribe(vocals_path, word_timestamps=True, **options)
    lines = [split_characters(words) for words in words_from_result(result)]
    return split_long_lines([line for line in lines if line])


def srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def line_text(chars):
    text = ""
    for i, ch in enumerate(chars):
        if i and re.match(r"[A-Za-z0-9]", ch["c"][0]) and re.match(r"[A-Za-z0-9']", chars[i - 1]["c"][-1]):
            text += " "
        text += ch["c"]
    return text


def write_outputs(song_id, lines, data_dir):
    out_dir = os.path.join(data_dir, "lyrics")
    os.makedirs(out_dir, exist_ok=True)
    srt_path = os.path.join(out_dir, f"{song_id}.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, chars in enumerate(lines, 1):
            f.write(f"{i}\n{srt_time(chars[0]['start'])} --> {srt_time(chars[-1]['end'])}\n{line_text(chars)}\n\n")

    json_path = os.path.join(out_dir, f"{song_id}_words.json")
    data = [{"start": chars[0]["start"], "end": chars[-1]["end"], "text": line_text(chars), "chars": chars}
            for chars in lines]
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return srt_path


LAST_ANCHOR_NOTE = ""


def lrc_path(song_id, data_dir="data"):
    return os.path.join(data_dir, "lyrics", f"{song_id}.lrc")


def apply_lrc_anchor(song_id, lines, data_dir="data", title="", artist=""):
    """有 LRCLIB 同步歌詞（data/lyrics/S001.lrc）時，用它修正對錯的句子。"""
    global LAST_ANCHOR_NOTE
    LAST_ANCHOR_NOTE = ""
    path = lrc_path(song_id, data_dir)
    if not os.path.exists(path):
        return lines
    from genpu.lyrics.lrc_anchor import anchor_lines, parse_lrc
    with open(path, encoding="utf-8") as f:
        entries = parse_lrc(f.read(), title=title, artist=artist)
    lines, LAST_ANCHOR_NOTE = anchor_lines(lines, entries, convert=to_traditional)
    print(f"[歌詞] {LAST_ANCHOR_NOTE}")
    return lines


def process_lyrics(song_id, lyrics_text=None, data_dir="data", model_size="medium"):
    """組內約定的介面。回傳 SRT 路徑。"""
    from genpu.core.library import get_song
    song = get_song(song_id, data_dir) or {}
    title, artist = song.get("title", ""), song.get("artist", "")
    vocals, _ = separate(song_id, data_dir)
    user_lines = clean_user_lyrics(lyrics_text, title=title, artist=artist) if lyrics_text and lyrics_text.strip() else None
    lines = transcribe(vocals, model_size, user_lines)
    lines = apply_lrc_anchor(song_id, lines, data_dir, title=title, artist=artist)
    srt_path = write_outputs(song_id, lines, data_dir)
    mode = "對齊使用者歌詞" if user_lines else "Whisper 辨識"
    print(f"[歌詞] {song_id}：{mode}，共 {len(lines)} 句，已存到 {srt_path}")
    return srt_path


def read_srt(path):
    """讀 SRT（給沒有 _words.json 的舊資料用）：回傳和 _words.json 一樣的格式，每個字平均分配時間。"""
    with open(path, encoding="utf-8-sig") as f:
        blocks = re.split(r"\n\s*\n", f.read().strip())
    lines = []
    for block in blocks:
        rows = block.strip().splitlines()
        if len(rows) < 3:
            continue
        match = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", rows[1])
        if not match:
            continue
        v = [int(x) for x in match.groups()]
        start = v[0] * 3600 + v[1] * 60 + v[2] + v[3] / 1000
        end = v[4] * 3600 + v[5] * 60 + v[6] + v[7] / 1000
        chars = split_characters([{"w": " ".join(rows[2:]), "start": start, "end": end}])
        if chars:
            lines.append({"start": start, "end": end, "text": line_text(chars), "chars": chars})
    return lines


def main():
    parser = argparse.ArgumentParser(description="分軌＋歌詞辨識")
    parser.add_argument("song_id")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--lyrics", help="正確歌詞的文字檔（F7）")
    parser.add_argument("--model", default="medium", help="tiny / base / small / medium / large-v3")
    args = parser.parse_args()
    text = open(args.lyrics, encoding="utf-8").read() if args.lyrics else None
    process_lyrics(args.song_id, text, args.data_dir, args.model)


if __name__ == "__main__":
    main()
