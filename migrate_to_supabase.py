"""把既有曲目（data/songs.csv 與各階段快取）搬到 Supabase。

在 Colab 的用法：
1. 掛載 Google Drive：
       from google.colab import drive
       drive.mount('/content/drive')
2. 指定資料資料夾（放 songs.csv、audio/ 等的 data 目錄）：
       import os
       os.environ['SONG_DATA_DIR'] = '/content/drive/MyDrive/<資料夾>/data'
3. 從 Colab 密鑰讀取 service role key（不要寫進程式或筆記本內容）：
       from google.colab import userdata
       os.environ['SUPABASE_SERVICE_ROLE_KEY'] = userdata.get('SUPABASE_SERVICE_ROLE_KEY')
       os.environ['SUPABASE_URL'] = userdata.get('SUPABASE_URL')
4. 先用 --dry-run 跑一次確認清單（不寫入、不上傳）：
       !python migrate_to_supabase.py --dry-run
   確認無誤後再執行：
       !python migrate_to_supabase.py

重跑不會重複新增，也不會改動既有列（加 --force 才覆寫內容，但不動 submitted_by）：有 YouTube ID 的以 youtube_id 判斷，沒有的以 title＋artist 判斷。
"""
import argparse
import os
import uuid as uuidlib
from pathlib import Path

import library
import sheet_builder


def _key_of(song):
    """判斷「同一首」的鍵：有 YouTube ID 用它，否則用 title＋artist。"""
    if song["youtube"]:
        return ("youtube", song["youtube"])
    return ("title_artist", song["title"], song["artist"])


def _find_existing(client, song):
    """回傳已存在的那一列（含 id、audio_path），沒有則 None。"""
    query = client.table("songs").select("id, audio_path")
    if song["youtube"]:
        query = query.eq("youtube_id", song["youtube"])
    else:
        query = query.eq("title", song["title"]).eq("artist", song["artist"])
    rows = query.execute().data or []
    return rows[0] if rows else None


def _upload(data_dir, client, store, song, uuid, data_audio):
    """上傳播放用音檔（以 songs.id 命名）並寫回 audio_path；回傳是否有上傳。"""
    if not data_audio:
        return False
    play = sheet_builder.play_path(song["song_id"], str(data_dir), data_audio)
    path = store.upload_audio(uuid, Path(play))
    client.table("songs").update({"audio_path": path}).eq("id", uuid).execute()
    return True


def _migrate_one(data_dir, client, store, song, force):
    sid, label = song["song_id"], f"{song['song_id']} {song['title']}"
    existing = _find_existing(client, song)
    if existing and not force:
        if existing.get("audio_path"):
            return f"{label}：已存在，略過"
        data, audio = sheet_builder.sheet_data(sid, str(data_dir))
        if _upload(data_dir, client, store, song, existing["id"], audio):
            return f"{label}：已修復（補上音檔）"
        return f"{label}：已存在，略過（沒有音檔可補）"
    data, audio = sheet_builder.sheet_data(sid, str(data_dir))
    fields = {
        "title": song["title"],
        "artist": song["artist"],
        "yt_offset": float(song["yt_offset"] or 0),
        "status": "done",
        "sheet": data,
        "search_text": sheet_builder.search_text_of(song["title"], song["artist"], data["rows"]),
    }
    # sheet.song_id 改成資料庫的 uuid（網頁的離線快取以它為鍵），新歌因此在本機先產生 id
    uuid = existing["id"] if existing else str(uuidlib.uuid4())
    data["song_id"] = uuid
    if existing:
        client.table("songs").update(fields).eq("id", uuid).execute()
        verb = "已更新（force）"
    else:
        row = {**fields, "id": uuid, "youtube_id": song["youtube"] or None, "submitted_by": None}
        uuid = client.table("songs").insert(row).execute().data[0]["id"]
        verb = "已新增"
    if not _upload(data_dir, client, store, song, uuid, audio):
        verb += "（沒有音檔）"
    return f"{label}：{verb}"


def migrate(data_dir, client, store, dry_run=False, force=False):
    """搬移所有曲目，回傳每首歌的處理結果；單首失敗不會中斷。

    既有的列預設不動（只在缺 audio_path 時補上傳）；force 才會覆寫內容，
    但永遠不碰 submitted_by。同一次執行內鍵重複的歌只處理第一首。
    """
    data_dir = Path(data_dir)
    results, seen = [], {}
    for song in library.list_songs(str(data_dir)):
        label = f"{song['song_id']} {song['title']}"
        key = _key_of(song)
        if key in seen:
            results.append(f"{label}：重複（與 {seen[key]} 相同），已略過")
            continue
        seen[key] = song["song_id"]
        try:
            if dry_run:
                existing = _find_existing(client, song)
                if not existing:
                    results.append(f"{label}：試跑，將新增")
                elif force:
                    results.append(f"{label}：試跑，將更新（force）")
                elif not existing.get("audio_path"):
                    results.append(f"{label}：試跑，將補上音檔")
                else:
                    results.append(f"{label}：試跑，已存在將略過")
                continue
            results.append(_migrate_one(data_dir, client, store, song, force))
        except Exception as e:
            reason = (str(e) or type(e).__name__).splitlines()[0][:80]
            results.append(f"{label}：失敗 — {reason}")
    return results


def main():
    parser = argparse.ArgumentParser(description="把既有曲目搬到 Supabase")
    parser.add_argument("--dry-run", action="store_true", help="只列出清單，不寫入也不上傳")
    parser.add_argument("--force", action="store_true", help="覆寫既有列的內容（永遠不動 submitted_by）")
    args = parser.parse_args()
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise SystemExit("請設定環境變數 SUPABASE_URL 與 SUPABASE_SERVICE_ROLE_KEY")
    from worker.store import SupabaseStore
    store = SupabaseStore(url, key)
    client = store.client
    data_dir = os.environ.get("SONG_DATA_DIR", "data")
    for line in migrate(data_dir, client, store, dry_run=args.dry_run, force=args.force):
        print(line)


if __name__ == "__main__":
    main()
