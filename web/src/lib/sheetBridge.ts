import { supabase } from './supabase'

/** 和弦：[根音 0–11, 性質（maj、min、7…）, 低音 0–11] */
export type Chord = [number, string, number]

export interface SheetCell {
  c: string
  t: number
  chord: Chord | null
  ct?: number
  bar?: boolean
  carry?: boolean
  barcarry?: boolean
}

export interface InstChord {
  t: number
  chord: Chord
  carry?: boolean
}

interface RowBase {
  start: number
  end: number
  section?: string
  kind?: string
}

export interface LyricRow extends RowBase {
  type: 'lyric'
  cells: SheetCell[]
  window?: [number, number]
}

export interface InstRow extends RowBase {
  type: 'inst'
  label: string
  chords: InstChord[]
  bars?: InstChord[][]
}

export type SheetRow = LyricRow | InstRow

/** sheet_builder.sheet_data() 輸出的 JSON（也就是 songs.sheet 欄位）。 */
export interface SheetData {
  song_id: string
  title: string
  artist: string
  key: [number, string] | null
  rows: SheetRow[]
  sections: { label: string; start: number; kind: string }[]
  youtube: { id: string; offset: number } | null
  timeline: { s: number; e: number; chord: Chord }[]
  downbeats: number[]
  beats: number[]
}

const SHEET_FIELDS = [
  'song_id', 'title', 'artist', 'key', 'rows', 'sections', 'youtube', 'timeline', 'downbeats', 'beats',
] as const

/** 只留下樂譜資料的欄位：音檔路徑、臨時網址之類的東西不能跟著進快取或離線版。 */
export function sheetOnly(song: SheetData): SheetData {
  const out: Record<string, unknown> = {}
  for (const k of SHEET_FIELDS) out[k] = (song as unknown as Record<string, unknown>)[k]
  return out as unknown as SheetData
}

/** iframe（public/sheet.html）和外層頁面之間的訊息種類。 */
export const MSG = {
  load: 'genpu:load',
  audio: 'genpu:audio',
  theme: 'genpu:theme',
  ready: 'genpu:ready',
  audioError: 'genpu:audio-error',
} as const

export type Theme = 'light' | 'dark'

/** 外層 → iframe */
export type ToSheet =
  | { type: typeof MSG.load; song: SheetData; audioUrl: string | null }
  | { type: typeof MSG.audio; audioUrl: string }
  | { type: typeof MSG.theme; theme: Theme }

/** iframe → 外層 */
export type FromSheet = { type: typeof MSG.ready } | { type: typeof MSG.audioError }

/** 私人音檔臨時網址的有效秒數 */
export const SIGNED_URL_SECONDS = 3600
/** 每 50 分鐘換一次網址（比 60 分鐘的有效時間早） */
export const REFRESH_MS = 50 * 60 * 1000
/** 播放錯誤觸發的重新取得，間隔至少 10 秒（網址真的壞掉時不會一直重試） */
export const ERROR_COOLDOWN_MS = 10 * 1000

/** 向 Storage 的私人 audio bucket 要一個 1 小時的臨時網址。 */
export async function signedAudioUrl(path: string): Promise<string> {
  const { data, error } = await supabase.storage.from('audio').createSignedUrl(path, SIGNED_URL_SECONDS)
  if (error || !data?.signedUrl) throw new Error(error?.message ?? '拿不到音檔網址')
  return data.signedUrl
}

/** 這則訊息是不是 iframe 送來的 genpu 訊息（同源才算）。 */
export function sheetMessage(e: MessageEvent): FromSheet | null {
  if (e.origin !== window.location.origin) return null
  const data = e.data as { type?: unknown } | null
  if (!data || (data.type !== MSG.ready && data.type !== MSG.audioError)) return null
  return data as FromSheet
}

export interface RefreshOptions {
  /** 額外檢查訊息來源，例如 `e.source === iframe.contentWindow`。 */
  accept?: (e: MessageEvent) => boolean
}

/**
 * 練習超過 1 小時時，音檔臨時網址會過期：
 * 每 50 分鐘重新取得網址並送出 genpu:audio；iframe 回報 genpu:audio-error 時立刻重新取得。
 * 回傳取消用的函式（取消後連進行中的那一次也不會送出）。
 */
export function scheduleAudioRefresh(
  post: (msg: Extract<ToSheet, { type: typeof MSG.audio }>) => void,
  path: string,
  now: () => number = Date.now,
  options: RefreshOptions = {},
): () => void {
  let cancelled = false
  let lastErrorRefresh = -Infinity

  async function refresh() {
    try {
      const audioUrl = await signedAudioUrl(path)
      if (!cancelled) post({ type: MSG.audio, audioUrl })
    } catch {
      // 網路不通之類的：等下一輪或下一次播放錯誤再試
    }
  }

  function onMessage(e: MessageEvent) {
    if (cancelled) return
    const msg = sheetMessage(e)
    if (!msg || msg.type !== MSG.audioError) return
    if (options.accept && !options.accept(e)) return
    const t = now()
    if (t - lastErrorRefresh < ERROR_COOLDOWN_MS) return
    lastErrorRefresh = t
    void refresh()
  }

  const timer = setInterval(() => void refresh(), REFRESH_MS)
  window.addEventListener('message', onMessage)
  return () => {
    cancelled = true
    clearInterval(timer)
    window.removeEventListener('message', onMessage)
  }
}
