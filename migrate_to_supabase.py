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

重跑不會重複新增：有 YouTube ID 的以 youtube_id 判斷，沒有的以 title＋artist 判斷。
"""
import argparse
import os
from pathlib import Path

import library
import sheet_builder


def _find_existing(client, song):
    """回傳已存在的 songs.id（沒有則 None）。"""
    query = client.table("songs").select("id")
    if song["youtube"]:
        query = query.eq("youtube_id", song["youtube"])
    else:
        query = query.eq("title", song["title"]).eq("artist", song["artist"])
    rows = query.execute().data or []
    return rows[0]["id"] if rows else None


def _migrate_one(data_dir, client, store, song):
    sid = song["song_id"]
    data, audio = sheet_builder.sheet_data(sid, str(data_dir))
    row = {
        "youtube_id": song["youtube"] or None,
        "title": song["title"],
        "artist": song["artist"],
        "yt_offset": float(song["yt_offset"] or 0),
        "status": "done",
        "sheet": data,
        "search_text": sheet_builder.search_text_of(song["title"], song["artist"], data["rows"]),
        "submitted_by": None,
    }
    uuid = _find_existing(client, song)
    if uuid:
        client.table("songs").update(row).eq("id", uuid).execute()
    else:
        uuid = client.table("songs").insert(row).execute().data[0]["id"]
    if not audio:
        return f"{sid} {song['title']}：已搬移（沒有音檔）"
    play = sheet_builder.play_path(sid, str(data_dir), audio)
    path = store.upload_audio(uuid, Path(play))
    client.table("songs").update({"audio_path": path}).eq("id", uuid).execute()
    return f"{sid} {song['title']}：已搬移"


def migrate(data_dir, client, store, dry_run=False):
    """搬移所有曲目，回傳每首歌的處理結果；單首失敗不會中斷。"""
    data_dir = Path(data_dir)
    results = []
    for song in library.list_songs(str(data_dir)):
        if dry_run:
            results.append(f"{song['song_id']} {song['title']}：試跑（未寫入）")
            continue
        try:
            results.append(_migrate_one(data_dir, client, store, song))
        except Exception as e:
            reason = (str(e) or type(e).__name__).splitlines()[0][:80]
            results.append(f"{song['song_id']} {song['title']}：失敗 — {reason}")
    return results


def main():
    parser = argparse.ArgumentParser(description="把既有曲目搬到 Supabase")
    parser.add_argument("--dry-run", action="store_true", help="只列出清單，不寫入也不上傳")
    args = parser.parse_args()
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise SystemExit("請設定環境變數 SUPABASE_URL 與 SUPABASE_SERVICE_ROLE_KEY")
    from worker.store import SupabaseStore
    store = SupabaseStore(url, key)
    client = store.client
    data_dir = os.environ.get("SONG_DATA_DIR", "data")
    for line in migrate(data_dir, client, store, dry_run=args.dry_run):
        print(line)


if __name__ == "__main__":
    main()
