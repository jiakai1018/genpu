"""
lrc_anchor.py — 用 LRCLIB 的「同步歌詞」時間當錨點，修正 AI 對齊錯的歌詞（F3 補強）

LRC 是人工對好的「每句開始時間」（像卡拉 OK 字幕的時間表），例如：
    [01:42.30] 還記得人潮把你推向了我
做法：
1. 先照原本的方法用 stable-ts 把歌詞對齊到你的音檔（每個字都有時間，通常很準）。
2. 把每一句配對到 LRC 裡同樣的那句（照順序、比對文字相似度）。
3. LRC 對應的錄音版本可能和你上傳的不一樣（開頭長度不同、翻唱、Live），
   所以先算出整體的時間差（再擬合一條直線，容許速度稍有不同）；大部分句子都對得上才採用 LRC。
4. 只修正「離 LRC 太遠」的句子（AI 對錯的，通常是間奏後第一句、拖長音、和聲疊唱），
   把整句移到 LRC 預測的位置；其他句子保留 AI 逐字的精細時間。

    parse_lrc(text) → [(秒數, 歌詞), ...]
    anchor_lines(lines, entries) → (修正後的 lines, 說明文字)
lines 的格式和 lyrics_processor 一樣：每句是一串 {"c": 字, "start": 秒, "end": 秒}。
"""
import re
import statistics
from difflib import SequenceMatcher

from genpu.lyrics.lyrics_processor import is_noise_lyric_line

LRC_TIME = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")
MATCH_RATIO = 0.6      # 文字相似度至少 60% 才算同一句
LOOKAHEAD = 6          # 往後找幾句 LRC
INLIER = 1.5           # 和整體時間差相差 1.5 秒內＝對得上
MIN_AGREE = 0.5        # 一般情況至少一半的句子對得上才相信這份 LRC
MIN_AGREE_LARGE = 0.3  # 若至少 5 句彼此高度一致（例：台語歌或局部崩潰），三成以上即採用
MIN_INLIERS_LARGE = 5
FIX_AFTER = 1.5        # 句子開頭離 LRC 預測超過 1.5 秒才修正
DEFAULT_CHAR_SEC = 0.28  # 崩潰壓縮句重新展開時的預設每字秒數


def parse_lrc(text, title="", artist=""):
    """解析 LRC 時間標記並過濾署名、製作名單與開頭歌名歌手標題行。"""
    raw_entries = []
    for raw in (text or "").splitlines():
        stamps = LRC_TIME.findall(raw)
        lyric = LRC_TIME.sub("", raw).strip()
        if not stamps or not lyric:
            continue
        for minutes, seconds in stamps:
            raw_entries.append((int(minutes) * 60 + float(seconds.replace(":", ".")), lyric))
    entries = []
    for t, lyric in sorted(raw_entries):
        if is_noise_lyric_line(lyric, title=title, artist=artist, at_head=(len(entries) == 0)):
            continue
        entries.append((t, lyric))
    return entries


def _plain(text):
    return re.sub(r"[\W_]+", "", text or "").lower()


def _line_text(chars):
    return "".join(ch["c"] for ch in chars)


def match_lines(lines, entries, convert=lambda s: s):
    """照順序把每一句配到 LRC 的一句。回傳 [(句子編號, LRC 時間), ...]。"""
    lrc = [(t, _plain(convert(text))) for t, text in entries]
    pairs, j = [], 0
    for i, chars in enumerate(lines):
        mine = _plain(_line_text(chars))
        if not mine:
            continue
        best, best_k = 0.0, None
        for k in range(j, min(len(lrc), j + LOOKAHEAD)):
            ratio = SequenceMatcher(None, mine, lrc[k][1]).ratio()
            if ratio > best:
                best, best_k = ratio, k
        if best_k is not None and best >= MATCH_RATIO:
            pairs.append((i, lrc[best_k][0]))
            j = best_k + 1
    return pairs


def fit(pairs, lines):
    """用 1D RANSAC 找出最大一致時間差群組，擬合「我的時間 ≈ a × LRC 時間 + b」。回傳 (a, b, 對得上的比例) 或 None。"""
    if len(pairs) < 4:
        return None
    # 忽略明顯崩潰壓縮的句子當基準，避免多句擠在同一秒干擾群組搜尋
    scored = [(i, t, lines[i][0]["start"] - t) for i, t in pairs]
    best_inliers = []
    for i0, _, g0 in scored:
        if _is_squeezed(lines[i0]):
            continue
        group = [(t, lines[i][0]["start"]) for i, t, g in scored if not _is_squeezed(lines[i]) and abs(g - g0) <= INLIER]
        if len(group) > len(best_inliers):
            best_inliers = group
    inliers = best_inliers
    agree = len(inliers) / len(pairs)
    enough = (agree >= MIN_AGREE and len(inliers) >= 3) or (agree >= MIN_AGREE_LARGE and len(inliers) >= MIN_INLIERS_LARGE)
    if not enough:
        return None
    xs, ys = [x for x, _ in inliers], [y for _, y in inliers]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    var = sum((x - mx) ** 2 for x in xs)
    a = sum((x - mx) * (y - my) for x, y in inliers) / var if var else 1.0
    if not 0.95 <= a <= 1.05:          # 速度差太多（可能不同版本）→ 只用平移
        a = 1.0
    b = my - a * mx
    return a, b, agree


def _is_squeezed(chars):
    """整句被 stable-ts 壓縮成極短不合理時間（例：12 字擠在 0.04 秒內）。"""
    if not chars:
        return False
    length = chars[-1]["end"] - chars[0]["start"]
    return length < max(0.25, len(chars) * 0.06)


def _spread_line(chars, start, end):
    """把整句各字均勻展開在 [start, end] 之間。"""
    n = max(len(chars), 1)
    step = max(end - start, 0.2) / n
    return [dict(ch, start=round(start + k * step, 3), end=round(start + (k + 1) * step, 3))
            for k, ch in enumerate(chars)]


def move_line(chars, new_start, limit):
    """把整句平移到 new_start；若原句被壓縮到極短則依字數均勻展開，並確保不撞到 limit。"""
    old_start, old_end = chars[0]["start"], chars[-1]["end"]
    length = max(old_end - old_start, 0.01)
    if _is_squeezed(chars):
        desired = max(0.5, len(chars) * DEFAULT_CHAR_SEC)
        if limit is not None:
            desired = min(desired, max(limit - 0.1 - new_start, 0.25))
        return _spread_line(chars, new_start, new_start + desired)
    new_end = new_start + length
    scale = 1.0
    if limit is not None and new_end > limit - 0.05:
        scale = max(limit - 0.05 - new_start, 0.2) / length
    return [dict(ch, start=round(new_start + (ch["start"] - old_start) * scale, 3),
                 end=round(new_start + (ch["end"] - old_start) * scale, 3)) for ch in chars]


def _next_limit(lines, targets, idx, target):
    """往後找第一個有效下界（優先用下一句的 LRC 預測時間，避免被同樣崩潰的下一句卡死）。"""
    for k in range(idx + 1, len(lines)):
        if k in targets and targets[k] > target + 0.25:
            return targets[k]
        if k not in targets and not _is_squeezed(lines[k]) and lines[k][0]["start"] > target + 0.25:
            return lines[k][0]["start"]
    return None


def _fix_unpaired_squeezed(lines, paired_indices):
    """未配對到 LRC、但時間落後前句或被壓縮亂序的句子，在前後兩句空檔中均勻內插展開。"""
    n = len(lines)
    i = 0
    while i < n:
        if i in paired_indices:
            i += 1
            continue
        prev_end = lines[i - 1][-1]["end"] if i > 0 else 0.0
        bad = (i > 0 and lines[i][0]["start"] < prev_end - 0.1) or _is_squeezed(lines[i])
        if not bad:
            i += 1
            continue
        j = i
        while j + 1 < n and (j + 1) not in paired_indices:
            if _is_squeezed(lines[j + 1]) or lines[j + 1][0]["start"] < prev_end - 0.1:
                j += 1
            else:
                break
        lo = prev_end + 0.05
        hi = lines[j + 1][0]["start"] - 0.05 if j + 1 < n else lo + sum(max(0.6, len(lines[k]) * DEFAULT_CHAR_SEC) for k in range(i, j + 1))
        if hi > lo + 0.2:
            weights = [max(len(lines[k]), 1) for k in range(i, j + 1)]
            total_w = sum(weights)
            cur = lo
            for k, w in zip(range(i, j + 1), weights):
                span = (hi - lo) * (w / total_w)
                lines[k] = _spread_line(lines[k], cur, cur + max(span - 0.05, 0.15))
                cur += span
        i = j + 1


def _trim_line_end(chars, max_end):
    """前句尾音被 AI 異常拖太長蓋過下一句時，將前句等比例收進 max_end 之內。"""
    start, end = chars[0]["start"], chars[-1]["end"]
    if end <= max_end or max_end <= start + 0.15:
        return chars
    scale = (max_end - start) / max(end - start, 0.01)
    return [dict(ch, start=round(start + (ch["start"] - start) * scale, 3),
                 end=round(start + (ch["end"] - start) * scale, 3)) for ch in chars]


def anchor_lines(lines, entries, convert=lambda s: s):
    if not lines or not entries:
        return lines, "沒有同步歌詞，略過錨點校正"
    pairs = match_lines(lines, entries, convert)
    model = fit(pairs, lines)
    if model is None:
        cleaned = [list(chars) for chars in lines]
        _fix_unpaired_squeezed(cleaned, set())
        return cleaned, f"同步歌詞和這個音檔對不上（{len(pairs)}/{len(lines)} 句配對），維持 AI 對齊"
    a, b, agree = model
    lines = [list(chars) for chars in lines]
    targets = {i: a * t + b for i, t in pairs}
    fixed = []
    for i, t in pairs:
        target = targets[i]
        cur_start = lines[i][0]["start"]
        prev_end = lines[i - 1][-1]["end"] if i > 0 else 0.0
        need_fix = abs(cur_start - target) > FIX_AFTER or _is_squeezed(lines[i]) or (i > 0 and cur_start < prev_end - 0.2)
        if not need_fix:
            continue
        limit = _next_limit(lines, targets, i, target)
        if limit is not None and target >= limit - 0.2:
            continue
        if i > 0 and target < prev_end - 0.05:
            # 若是前句尾音拖太長蓋到 target，先收短前句；若 target 比前句起點還早才跳過
            if target <= lines[i - 1][0]["start"] + 0.25:
                continue
            lines[i - 1] = _trim_line_end(lines[i - 1], target - 0.05)
        lines[i] = move_line(lines[i], target, limit)
        fixed.append(i + 1)
    _fix_unpaired_squeezed(lines, set(targets))
    note = (f"同步歌詞錨點：{len(pairs)}/{len(lines)} 句配對、{agree:.0%} 對得上（時間差 {b:+.1f} 秒）；"
            + (f"修正了第 {', '.join(map(str, fixed))} 句" if fixed else "AI 對齊都在誤差內，不用修正"))
    return lines, note


if __name__ == "__main__":
    # 小測試：第 3 句被 AI 對晚了 3.5 秒，LRC 把它拉回 20 秒；整份 LRC 比音檔早 2 秒
    def line(text, start):
        return [{"c": c, "start": start + k * 0.3, "end": start + k * 0.3 + 0.28} for k, c in enumerate(text)]
    demo = [line("還記得那場音樂會的煙火", 10), line("還記得那個涼涼的深秋", 15),
            line("還記得人潮把你推向了我", 23.5), line("遊樂園擁擠的正是時候", 25), line("一個夜晚堅持不睡的等候", 30)]
    lrc = "[00:08.00]還記得那場音樂會的煙火\n[00:13.00]還記得那個涼涼的深秋\n[00:18.00]還記得人潮把你推向了我\n" \
          "[00:23.00]遊樂園擁擠的正是時候\n[00:28.00]一個夜晚堅持不睡的等候"
    fixed, note = anchor_lines(demo, parse_lrc(lrc))
    print(note)
    print([round(l[0]["start"], 1) for l in fixed])
