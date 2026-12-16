"""
lyrics_fetcher.py — 上網找正確歌詞（F3 補強）：從 LRCLIB 開放歌詞資料庫（https://lrclib.net）取得歌詞文字

    fetch_lyrics(title, artist="", duration=None) → (歌詞文字, 說明) 或 (None, 找不到的原因)

文字交給 lyrics_processor 對你上傳的音檔重新對齊；LRCLIB 的「同步歌詞」時間（syncedLyrics）
另外存成 data/lyrics/S001.lrc，對齊後當作錨點修正對錯的句子（見 lrc_anchor.py）。
同步歌詞是對某個特定錄音版本的，翻唱或不同版本可能對不上，所以只在大部分句子都吻合時才採用。
LRCLIB 免費、不需要金鑰，官方建議在 User-Agent 註明是哪個程式。
"""

import re

import requests

from genpu.lyrics.lyrics_processor import clean_user_lyrics, to_traditional

API = "https://lrclib.net/api/search"
USER_AGENT = "ntu-chord-sheet-course-project/1.0 (student project)"
TIMEOUT = 15

COVER_WORDS = ("翻唱", "cover", "Cover", "COVER", "live", "Live", "LIVE", "版")


_T2S = None


def to_simplified(text):
    """繁轉簡（LRCLIB 備援搜尋用）；未安裝 OpenCC 時原樣回傳。"""
    global _T2S
    if _T2S is None:
        try:
            import opencc
            try:
                _T2S = opencc.OpenCC("tw2s")
            except Exception:
                _T2S = opencc.OpenCC("t2s")
        except ImportError:
            _T2S = False
    return _T2S.convert(text) if _T2S and text else (text or "")


def simplify_artist(artist):
    """「黃志宏翻唱」「梁靜茹 Live」這類寫法：去掉翻唱、cover 等字，留下人名。"""
    text = artist or ""
    for word in COVER_WORDS:
        text = text.replace(word, " ")
    return re.sub(r"[()（）\[\]【】/／,，&＆]+", " ", text).strip()


def search(params):
    response = requests.get(API, params=params, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json() or []


def strip_timestamps(synced):
    lines = []
    for line in synced.splitlines():
        text = re.sub(r"\[\d+:\d+(?:[.:]\d+)?\]", "", line).strip()
        if text:
            lines.append(text)
    return "\n".join(lines)


def lyrics_text(item):
    plain = (item.get("plainLyrics") or "").strip()
    if plain:
        return plain
    return strip_timestamps(item.get("syncedLyrics") or "")


def normalise(text):
    return re.sub(r"\s+", "", to_traditional(text or "").lower())


def score(item, title, artist, duration):
    """越像越高分：歌名相同、歌手相同、長度接近、有歌詞。"""
    if item.get("instrumental") or not lyrics_text(item):
        return -1
    value = 0.0
    name, wanted = normalise(item.get("trackName")), normalise(title)
    if name == wanted:
        value += 3
    elif wanted and (wanted in name or name in wanted):
        value += 1.5
    singer = normalise(item.get("artistName"))
    for person in [normalise(p) for p in re.split(r"\s+", artist) if p]:
        if person and (person in singer or singer in person):
            value += 2
            break
    if duration and item.get("duration"):
        ratio = float(item["duration"]) / duration
        if ratio < 0.5 or ratio > 2:
            return -1                           # 長度差一倍以上一定不是同一首，歌名再像也不採用
        gap = abs(float(item["duration"]) - duration)
        value += 1 if gap < 5 else 0.5 if gap < 20 else 0
    if item.get("syncedLyrics"):
        value += 0.2
    return value


def fetch_lyrics(title, artist="", duration=None):
    """依序用「歌名＋歌手」「只用歌名」「關鍵字」搜尋，挑最像的一筆。回傳 (歌詞, 說明)。"""
    text, note, _ = fetch_lyrics_synced(title, artist, duration)
    return text, note


def fetch_lyrics_synced(title, artist="", duration=None):
    """和 fetch_lyrics 一樣，另外回傳同步歌詞原文（LRC 格式，沒有就是空字串）。"""
    if not title or not title.strip():
        return None, "沒有歌名，無法搜尋", ""
    title = title.strip()
    person = simplify_artist(artist)
    attempts = []
    if person:
        attempts.append({"track_name": title, "artist_name": person})
    attempts.append({"track_name": title})
    attempts.append({"q": f"{title} {person}".strip()})

    # 若 LRCLIB 收錄為簡體歌名／歌手名，補一組簡體備援搜尋
    s_title, s_person = to_simplified(title), to_simplified(person)
    if (s_title, s_person) != (title, person):
        if s_person:
            attempts.append({"track_name": s_title, "artist_name": s_person})
        if s_title != title:
            attempts.append({"track_name": s_title})
        attempts.append({"q": f"{s_title} {s_person}".strip()})

    candidates, errors = {}, []
    for params in attempts:
        try:
            for item in search(params):
                candidates[item.get("id")] = item
        except (requests.RequestException, ValueError) as error:
            errors.append(f"{type(error).__name__}")
        ranked = sorted(candidates.values(), key=lambda it: score(it, title, person, duration), reverse=True)
        if ranked and score(ranked[0], title, person, duration) >= 4:
            break

    ranked = sorted(candidates.values(), key=lambda it: score(it, title, person, duration), reverse=True)
    if not ranked or score(ranked[0], title, person, duration) < 3:
        reason = "LRCLIB 找不到這首歌" if not errors else f"連不到 LRCLIB（{', '.join(errors)}）"
        return None, reason, ""
    best = ranked[0]
    note = f"LRCLIB：{best.get('trackName')} - {best.get('artistName')}"
    if best.get("duration"):
        note += f"（{int(best['duration']) // 60}:{int(best['duration']) % 60:02d}）"
    synced = best.get("syncedLyrics") or ""
    if synced:
        note += "，含同步時間"
    cleaned = clean_user_lyrics(lyrics_text(best), title=title, artist=person or best.get("artistName", ""))
    if best.get("trackName") or best.get("artistName"):
        cleaned = clean_user_lyrics(
            "\n".join(cleaned),
            title=best.get("trackName") or title,
            artist=best.get("artistName") or person,
        )
    return "\n".join(cleaned), note, synced
