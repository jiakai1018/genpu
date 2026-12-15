import { supabase } from './supabase'

export type JobKind = 'rechord' | 'realign' | 'reprocess'
export type ReportType = 'timing' | 'chords' | 'lyrics' | 'other'

export type Report = {
  id: number
  song_id: string
  type: ReportType
  note: string | null
  status: 'open' | 'resolved'
  created_at: string
  title: string
}

export type Invite = { email: string; invited_at: string }

export type SongMeta = { title?: string; artist?: string; youtube_id?: string; yt_offset?: number }

export type SongState = {
  status: string
  error: string | null
  yt_offset: number
  activeJob: { kind: string; status: string } | null
}

const MSG_GENERIC = '送出失敗，請再試一次'
const JOB_ERRORS = new Map<string, string>([
  ['already_pending', '這首歌已經有工作在排隊或處理中'],
  ['song_not_found', '找不到這首歌'],
  ['invalid_params', '參數不正確'],
  ['invalid_kind', '不支援這種工作'],
  ['permission denied', '沒有權限'],
])
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const UNIQUE_VIOLATION = '23505'

/** 要求重新辨識和弦、重新對齊歌詞或整首重跑；錯誤代碼轉成中文訊息後丟出。 */
export async function requestJob(songId: string, kind: JobKind, params: Record<string, unknown>): Promise<void> {
  let message = MSG_GENERIC
  try {
    const { error } = await supabase.rpc('request_job', { p_song_id: songId, p_kind: kind, p_params: params })
    if (!error) return
    message = JOB_ERRORS.get(error.message) ?? MSG_GENERIC
  } catch {
    // 網路例外：用一般訊息
  }
  throw new Error(message)
}

/** 直接更新歌曲欄位（資料庫欄位權限只開放這四個欄位給管理者）。 */
export async function updateSongMeta(songId: string, patch: SongMeta): Promise<void> {
  const { data, error } = await supabase.from('songs').update(patch).eq('id', songId).select('id')
  if (error) {
    throw new Error(error.code === UNIQUE_VIOLATION ? '這個 YouTube 影片已經是另一首歌' : '儲存失敗，請再試一次')
  }
  if (!data || data.length === 0) throw new Error('儲存失敗，請再試一次')
}

/** 歌曲目前狀態與進行中的工作（排隊或處理中）。 */
export async function getSongState(songId: string): Promise<SongState> {
  const { data: song, error } = await supabase
    .from('songs')
    .select('status, error, yt_offset')
    .eq('id', songId)
    .maybeSingle()
  if (error || !song) throw new Error('載入失敗')
  const { data: jobs, error: jobErr } = await supabase
    .from('jobs')
    .select('kind, status')
    .eq('song_id', songId)
    .in('status', ['queued', 'processing'])
    .order('created_at', { ascending: false })
    .limit(1)
  if (jobErr) throw new Error('載入失敗')
  const job = (jobs ?? [])[0] as { kind: string; status: string } | undefined
  return {
    status: song.status as string,
    error: (song.error as string | null) ?? null,
    yt_offset: Number(song.yt_offset ?? 0),
    activeJob: job ?? null,
  }
}

/** 回報清單（新到舊、最多 100 筆）；歌名另外查再合併（0008 已補外鍵，也可改用內嵌，這裡維持兩次查詢）。 */
export async function listReports(status: 'open' | 'resolved' = 'open'): Promise<Report[]> {
  const { data, error } = await supabase
    .from('reports')
    .select('id, song_id, type, note, status, created_at')
    .eq('status', status)
    .order('created_at', { ascending: false })
    .limit(100)
  if (error) throw new Error('載入失敗')
  const rows = (data ?? []) as Omit<Report, 'title'>[]
  if (rows.length === 0) return []
  const ids = [...new Set(rows.map((r) => r.song_id))]
  const { data: songs, error: songErr } = await supabase.from('songs').select('id, title').in('id', ids)
  if (songErr) throw new Error('載入失敗')
  const titles = new Map(((songs ?? []) as { id: string; title: string }[]).map((s) => [s.id, s.title]))
  return rows.map((r) => ({ ...r, title: titles.get(r.song_id) ?? '' }))
}

export async function resolveReport(id: number): Promise<void> {
  const { data, error } = await supabase.from('reports').update({ status: 'resolved' }).eq('id', id).select('id')
  if (error || !data || data.length === 0) throw new Error('更新失敗，請再試一次')
}

export async function listInvites(): Promise<Invite[]> {
  const { data, error } = await supabase.from('invites').select('email, invited_at').order('invited_at', { ascending: false })
  if (error) throw new Error('載入失敗')
  return (data ?? []) as Invite[]
}

function normalizeEmail(email: string): string {
  return (email ?? '').trim().toLowerCase()
}

export async function addInvite(email: string): Promise<void> {
  const value = normalizeEmail(email)
  if (!EMAIL.test(value)) throw new Error('Email 格式不正確')
  const { error } = await supabase.from('invites').insert({ email: value })
  if (error) throw new Error(error.code === UNIQUE_VIOLATION ? '這個 Email 已經在名單內' : '新增失敗，請再試一次')
}

export async function removeInvite(email: string): Promise<void> {
  const { error } = await supabase.from('invites').delete().eq('email', normalizeEmail(email))
  if (error) throw new Error('移除失敗，請再試一次')
}

/** 私人音檔 bucket 的總用量（位元組）。 */
export async function storageUsage(): Promise<number> {
  const { data, error } = await supabase.rpc('storage_usage')
  if (error) throw new Error('載入失敗')
  return Number(data ?? 0)
}
