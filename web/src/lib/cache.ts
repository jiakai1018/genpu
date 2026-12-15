import { del, delMany, get, set } from 'idb-keyval'
import { sheetOnly, type SheetData } from './sheetBridge'

/**
 * 最近看過的歌（沒網路時也能看譜）：存在 IndexedDB，最多 20 首，超過時刪掉最久沒看的。
 * 只存樂譜資料（sheet JSON），絕不存音檔或音檔臨時網址。
 */
export const RECENT_MAX = 20
const INDEX_KEY = 'recent:index'
const songKey = (id: string) => `recent:song:${id}`

// 讀寫排隊依序執行，避免兩個操作同時改順序清單
let queue: Promise<unknown> = Promise.resolve()
function serial<T>(task: () => Promise<T>): Promise<T> {
  const run = queue.then(task, task)
  queue = run.catch(() => undefined)
  return run
}

async function touch(id: string): Promise<string[]> {
  const ids = ((await get<string[]>(INDEX_KEY)) ?? []).filter((x) => x !== id)
  ids.push(id)
  return ids
}

/** 存一首歌（同時把它變成「最近看過」）。IndexedDB 不能用時安靜略過。 */
export function putRecent(song: SheetData): Promise<void> {
  return serial(async () => {
    try {
      const id = song.song_id
      await set(songKey(id), sheetOnly(song))
      const ids = await touch(id)
      const evicted = ids.splice(0, Math.max(0, ids.length - RECENT_MAX))
      await set(INDEX_KEY, ids)
      if (evicted.length) await delMany(evicted.map(songKey))
    } catch {
      // 私密瀏覽、空間不足等：沒有快取也能用
    }
  })
}

/** 讀一首歌；讀到會更新「最近看過」的順序。沒有或讀不到回傳 null。 */
export function getRecent(id: string): Promise<SheetData | null> {
  return serial(async () => {
    try {
      const song = await get<SheetData>(songKey(id))
      if (!song) return null
      await set(INDEX_KEY, await touch(id))
      return song
    } catch {
      return null
    }
  })
}

/** 從快取移除一首（例如資料庫說這首歌已經不存在）。 */
export function dropRecent(id: string): Promise<void> {
  return serial(async () => {
    try {
      await del(songKey(id))
      await set(INDEX_KEY, ((await get<string[]>(INDEX_KEY)) ?? []).filter((x) => x !== id))
    } catch {
      // 略過
    }
  })
}
