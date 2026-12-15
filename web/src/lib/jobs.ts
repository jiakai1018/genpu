import { useCallback, useEffect, useRef, useState } from 'react'
import { supabase } from './supabase'
import { parseYouTubeId } from './youtube'

export type SubmitOutcome =
  | { kind: 'queued' | 'exists' | 'requeued'; songId: string }
  | { kind: 'error'; message: string }

export type JobStatus = 'queued' | 'processing' | 'done' | 'failed'

export type Job = {
  id: string
  song_id: string
  kind: string
  status: JobStatus
  progress: string | null
  error: string | null
  created_at: string
  song: { title: string; artist: string; youtube_id: string | null } | null
}

const MSG_INVALID = '這不是 YouTube 影片連結'
const MSG_GENERIC = '送出失敗，請再試一次'
const ERROR_MESSAGES: Record<string, string> = {
  invalid_id: MSG_INVALID,
  daily_limit: '今天已經新增 5 首了，明天（台灣時間 0 點後）再來',
  pending_limit: '你已經有 3 首在排隊，等其中一首完成再送',
}
const RESULTS = ['queued', 'exists', 'requeued']
const POLL_MS = 30_000
const MAX_JOBS = 20

/** 從一段文字（例如分享文字）取出第一個能解析出影片 ID 的片段；優先取網址，其次才是單獨的 11 碼 ID。 */
export function findYouTubeToken(text: string): string | null {
  const tokens = (text ?? '').match(/\S+/g) ?? []
  const urlLike = tokens.filter((t) => /[/=]/.test(t))
  for (const t of [...urlLike, ...tokens]) {
    if (parseYouTubeId(t)) return t
  }
  return null
}

function nullIfBlank(value?: string): string | null {
  const v = (value ?? '').trim()
  return v ? v : null
}

/** 新增歌曲：先在本機解析 ID（失敗就不呼叫後端），再呼叫 submit_song，並把錯誤代碼轉成中文訊息。 */
export async function submitSong(input: { url: string; title?: string; artist?: string }): Promise<SubmitOutcome> {
  const id = parseYouTubeId(input.url)
  if (!id) return { kind: 'error', message: MSG_INVALID }
  try {
    const { data, error } = await supabase.rpc('submit_song', {
      p_youtube_id: id,
      p_title: nullIfBlank(input.title),
      p_artist: nullIfBlank(input.artist),
    })
    if (error) return { kind: 'error', message: ERROR_MESSAGES[error.message] ?? MSG_GENERIC }
    const res = data as { result?: string; song_id?: string } | null
    if (res?.result && RESULTS.includes(res.result) && res.song_id) {
      return { kind: res.result as 'queued' | 'exists' | 'requeued', songId: res.song_id }
    }
    return { kind: 'error', message: MSG_GENERIC }
  } catch {
    return { kind: 'error', message: MSG_GENERIC }
  }
}

type Row = Omit<Job, 'song'> & { songs: Job['song'] | Job['song'][] }

function toJob({ songs, ...rest }: Row): Job {
  const song = Array.isArray(songs) ? (songs[0] ?? null) : songs
  return { ...rest, song: song ?? null }
}

/**
 * 自己的工作清單（新到舊、最多 20 筆）。以 Realtime 即時更新；
 * iOS 的 PWA 在背景會斷線，所以回到前景與 Realtime 重新連上時都會重查，
 * 另外在有排隊／轉檔中的工作時每 30 秒輪詢一次當作保險。
 */
export function useMyJobs() {
  const [jobs, setJobs] = useState<Job[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const uidRef = useRef<string | null>(null)
  const seq = useRef(0)
  const alive = useRef(true)

  const refetch = useCallback(async () => {
    const uid = uidRef.current
    if (!uid) return
    const id = ++seq.current
    try {
      const { data, error: err } = await supabase
        .from('jobs')
        .select('id, song_id, kind, status, progress, error, created_at, songs(title, artist, youtube_id)')
        .eq('requested_by', uid)
        .order('created_at', { ascending: false })
        .limit(MAX_JOBS)
      if (!alive.current || id !== seq.current) return
      if (err) throw err
      setJobs(((data ?? []) as unknown as Row[]).map(toJob))
      setError(false)
    } catch {
      if (alive.current && id === seq.current) setError(true)
    } finally {
      if (alive.current && id === seq.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    alive.current = true
    let channel: ReturnType<typeof supabase.channel> | null = null
    let cancelled = false
    let subscribedOnce = false
    const onVisible = () => {
      if (document.visibilityState !== 'hidden') void refetch()
    }
    ;(async () => {
      try {
        const { data } = await supabase.auth.getSession()
        const uid = data.session?.user.id
        if (cancelled) return
        if (!uid) return setLoading(false)
        uidRef.current = uid
        channel = supabase
          .channel(`jobs-${uid}`)
          .on('postgres_changes', { event: '*', schema: 'public', table: 'jobs', filter: `requested_by=eq.${uid}` }, () => void refetch())
          .subscribe((status: string) => {
            if (status !== 'SUBSCRIBED') return
            if (subscribedOnce) void refetch()
            subscribedOnce = true
          })
        document.addEventListener('visibilitychange', onVisible)
        await refetch()
      } catch {
        if (!cancelled) {
          setError(true)
          setLoading(false)
        }
      }
    })()
    return () => {
      cancelled = true
      alive.current = false
      document.removeEventListener('visibilitychange', onVisible)
      if (channel) void supabase.removeChannel(channel)
    }
  }, [refetch])

  const active = jobs.some((j) => j.status === 'queued' || j.status === 'processing')
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => void refetch(), POLL_MS)
    return () => clearInterval(t)
  }, [active, refetch])

  return { jobs, loading, error, refetch }
}
