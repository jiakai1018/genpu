"""
pipeline.py — 處理流程（與 Gradio 無關，Colab 筆記本、命令列與舊版網站共用）

    process_song(song_id, ...)   完整流程：分離人聲 → 歌詞 → 和弦 → 排版
    run_chords(song_id, ...)     只重辨識和弦
    find_lyrics(song_id, ...)    上 LRCLIB 找歌詞

命令列：python pipeline.py --song S001 [--lyrics lyrics.txt]
"""
import argparse
import os
import traceback

from genpu.chords.chord_recognition import recognize_chords
from genpu.core.library import get_song
from genpu.lyrics.lyrics_fetcher import fetch_lyrics_synced
from genpu.lyrics import lyrics_processor
from genpu.lyrics.lyrics_processor import lrc_path, process_lyrics, separate
from genpu.sheet.sheet_builder import build_sheet

DATA_DIR = os.environ.get("SONG_DATA_DIR", "data")


def audio_duration(song_id):
    song = get_song(song_id, DATA_DIR)
    try:
        import soundfile as sf
        return sf.info(os.path.join(DATA_DIR, song["audio_path"])).duration
    except Exception:
        return None


def find_lyrics(song_id, title=None, artist=None):
    """用歌名、歌手上 LRCLIB 找歌詞。回傳 (歌詞, 說明)，找不到時歌詞是 None。
    有同步時間的話存成 data/lyrics/S001.lrc，對齊時當作錨點。"""
    song = get_song(song_id, DATA_DIR) or {}
    try:
        text, note, synced = fetch_lyrics_synced(title or song.get("title", ""),
                                                 artist if artist is not None else song.get("artist", ""),
                                                 audio_duration(song_id))
        path = lrc_path(song_id, DATA_DIR)
        if text and synced:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(synced)
        elif os.path.exists(path):
            os.remove(path)                     # 換了一份沒有時間的歌詞（或這次沒找到），舊的錨點不能再用
        return text, note
    except Exception as error:
        traceback.print_exc()
        return None, f"找歌詞時出錯：{type(error).__name__}"


def run_chords(song_id, method="deep", use_vote=False):
    """辨識和弦；深度學習模型失敗或沒有輸出時，自動改用模板法。回傳警告訊息清單。"""
    if method == "deep":
        try:
            recognize_chords(song_id, DATA_DIR, method="deep", use_vote=use_vote)
            return []
        except Exception as error:
            traceback.print_exc()
            reason = f"{type(error).__name__}: {error}"
            recognize_chords(song_id, DATA_DIR, method="template", mode="triad", use_vote=use_vote)
            return [f"深度學習和弦模型失敗，已改用模板法（{reason[:300]}）"]
    recognize_chords(song_id, DATA_DIR, method="template", mode="triad", use_vote=use_vote)
    return []


def process_song(song_id, lyrics_text=None, model_size="medium", method="deep", progress=None, auto_lyrics=True):
    """完整流程。歌詞失敗時仍然產生只有和弦的譜，並回傳訊息清單。"""
    def step(value, text):
        if progress is not None:
            progress(value, desc=text)
        print(f"[{song_id}] {text}")

    notes = []
    step(0.05, "分離人聲與伴奏（Demucs）…")
    separate(song_id, DATA_DIR)

    if auto_lyrics and not (lyrics_text and lyrics_text.strip()):
        step(0.3, "上網找歌詞（LRCLIB）…")
        found, note = find_lyrics(song_id)
        if found:
            lyrics_text = found
            notes.append(f"歌詞來源：{note}，已對齊到你的音檔")
        else:
            notes.append(f"{note}，改用 AI 聽寫歌詞（可能有錯字）")

    step(0.35, "辨識歌詞（Whisper）…" if not (lyrics_text and lyrics_text.strip()) else "把歌詞對齊到音檔…")
    try:
        process_lyrics(song_id, lyrics_text, DATA_DIR, model_size)
        if lyrics_processor.LAST_ANCHOR_NOTE:
            notes.append(lyrics_processor.LAST_ANCHOR_NOTE)
    except Exception as error:
        traceback.print_exc()
        notes.append(f"歌詞辨識失敗，先只顯示和弦：{type(error).__name__}: {error}")

    step(0.7, "辨識和弦、調性與小節…")
    notes += run_chords(song_id, method)

    step(0.92, "排版和弦譜…")
    path = build_sheet(song_id, DATA_DIR)
    step(1.0, "完成")
    return path, notes


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--song", required=True, help="直接處理這首（例如 S001）")
    parser.add_argument("--lyrics", help="正確歌詞文字檔")
    args = parser.parse_args(argv)
    text = open(args.lyrics, encoding="utf-8").read() if args.lyrics else None
    path, notes = process_song(args.song, text)
    print(path, *notes, sep="\n")


if __name__ == "__main__":
    main()
