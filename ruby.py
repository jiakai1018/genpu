"""
ruby.py — 幫歌詞每個字加上注音和拼音（額外功能，網頁設定裡「注音／拼音」預設不顯示）

    add_ruby(rows)：在每一句歌詞的每個字（cell）加上 "zy"（注音）和 "py"（拼音）

用 pypinyin 的詞語資料判斷多音字（例如「還記得」的還讀 ㄏㄞˊ）。
pypinyin 的詞庫以簡體為主，所以整句先用 OpenCC 轉簡體再查（字數不變時才用，確保一個字對一個音）。
多音字偶爾還是會錯（例如「唱著」的著），網頁上有註明。沒安裝 pypinyin 時直接略過，不影響其他功能。
"""
try:
    from pypinyin import Style, pinyin
except ImportError:  # 沒安裝就不加注音
    pinyin = None

try:
    import opencc
    _T2S = opencc.OpenCC("t2s")
except Exception:
    _T2S = None


def _is_han(ch):
    return "一" <= ch <= "鿿" or "㐀" <= ch <= "䶿"


def readings(text):
    """回傳 [(注音, 拼音), ...]，和 text 一樣長；不是中文字的位置是 ("", "")。"""
    if not text or pinyin is None:
        return [("", "")] * len(text or "")
    lookup = text
    if _T2S is not None:
        simplified = _T2S.convert(text)
        if len(simplified) == len(text):
            lookup = simplified
    zhuyin = pinyin(lookup, style=Style.BOPOMOFO, errors=lambda chars: [[""] for _ in chars])
    tone = pinyin(lookup, style=Style.TONE, errors=lambda chars: [[""] for _ in chars])
    if len(zhuyin) != len(text) or len(tone) != len(text):  # 保險：對不上就逐字查
        zhuyin = [pinyin(ch, style=Style.BOPOMOFO)[0] if _is_han(ch) else [""] for ch in lookup]
        tone = [pinyin(ch, style=Style.TONE)[0] if _is_han(ch) else [""] for ch in lookup]
    out = []
    for ch, z, p in zip(text, zhuyin, tone):
        out.append((z[0], p[0]) if _is_han(ch) else ("", ""))
    return out


def add_ruby(rows):
    """rows 是 sheet_builder.align() 的結果；只處理歌詞列（有 cells 的列）。"""
    if pinyin is None:
        return rows
    for row in rows:
        cells = row.get("cells")
        if not cells:
            continue
        text = "".join((cell.get("c") or " ")[:1] for cell in cells)
        for cell, (zy, py) in zip(cells, readings(text)):
            if zy:
                cell["zy"], cell["py"] = zy, py
    return rows


if __name__ == "__main__":
    print(readings("還記得人潮把你推向了我"))
