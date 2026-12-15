import { ClipboardPaste } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import StatusBadge from '../components/StatusBadge'
import { findYouTubeToken, submitSong, useMyJobs, type SubmitOutcome } from '../lib/jobs'
import { parseYouTubeId } from '../lib/youtube'

const MSG_INVALID = '這不是 YouTube 影片連結'

/** 分享入口（?url= / ?text= / ?title=）：取第一個解析得到 ID 的值，回傳要填入欄位的網址。 */
function prefillFromShare(params: URLSearchParams): string {
  for (const key of ['url', 'text', 'title']) {
    const token = findYouTubeToken(params.get(key) ?? '')
    if (token) return token
  }
  return ''
}

/** 新增歌曲：貼上 YouTube 連結送出排隊，並顯示自己的工作狀態。 */
export default function AddSong() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [url, setUrl] = useState(() => prefillFromShare(params))
  const [title, setTitle] = useState('')
  const [artist, setArtist] = useState('')
  const [fieldError, setFieldError] = useState('')
  const [clipMsg, setClipMsg] = useState('')
  const [success, setSuccess] = useState('')
  const [pending, setPending] = useState(false)
  const [retryingId, setRetryingId] = useState<string | null>(null)
  const [retryError, setRetryError] = useState<{ jobId: string; message: string } | null>(null)
  const busy = useRef(false)
  const { jobs, loading, error: loadError, refetch } = useMyJobs()
  const canReadClipboard = typeof navigator !== 'undefined' && typeof navigator.clipboard?.readText === 'function'

  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  function validate(value: string): boolean {
    if (!value.trim()) return (setFieldError('請貼上 YouTube 連結'), false)
    if (!parseYouTubeId(findYouTubeToken(value) ?? value)) return (setFieldError(MSG_INVALID), false)
    setFieldError('')
    return true
  }

  async function handleOutcome(r: SubmitOutcome): Promise<boolean> {
    if (r.kind === 'exists') {
      navigate(`/s/${r.songId}`)
      return true
    }
    if (r.kind === 'error') return false
    await refetch()
    return true
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (busy.current) return
    setSuccess('')
    if (!validate(url)) return
    busy.current = true
    setPending(true)
    const r = await submitSong({ url: findYouTubeToken(url) ?? url, title, artist })
    if (r.kind === 'error') {
      busy.current = false
      if (mounted.current) {
        setFieldError(r.message)
        setPending(false)
      }
      return
    }
    await handleOutcome(r)
    busy.current = false
    if (!mounted.current) return
    setPending(false)
    if (r.kind !== 'exists') {
      setUrl('')
      setTitle('')
      setArtist('')
      setFieldError('')
      setSuccess('已加入排隊，轉好會顯示在下面的清單')
    }
  }

  async function onRetry(jobId: string, youtubeId: string | null) {
    if (!youtubeId || busy.current) return
    busy.current = true
    setRetryingId(jobId)
    setRetryError(null)
    const r = await submitSong({ url: youtubeId })
    if (r.kind === 'error') setRetryError({ jobId, message: r.message })
    else await handleOutcome(r)
    busy.current = false
    if (mounted.current) setRetryingId(null)
  }

  async function pasteClipboard() {
    setClipMsg('')
    try {
      const text = await navigator.clipboard.readText()
      const token = findYouTubeToken(text)
      if (!token) return setClipMsg('剪貼簿裡沒有 YouTube 連結')
      setUrl(token)
      setFieldError('')
    } catch {
      setClipMsg('無法讀取剪貼簿，請長按輸入欄手動貼上')
    }
  }

  const showClipboardButton = canReadClipboard && !url.trim()

  return (
    <section className="add-song">
      <h1>新增歌曲</h1>
      <form onSubmit={onSubmit} noValidate>
        <label htmlFor="add-url">YouTube 連結</label>
        <input
          id="add-url"
          type="text"
          inputMode="url"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          placeholder="https://youtu.be/…"
          value={url}
          onChange={(e) => {
            setUrl(e.target.value)
            setFieldError('')
            setClipMsg('')
          }}
          onBlur={() => url.trim() && validate(url)}
          aria-invalid={fieldError ? true : undefined}
          aria-describedby={[fieldError && 'add-url-error', clipMsg && 'add-url-clip'].filter(Boolean).join(' ') || undefined}
        />
        {fieldError && (
          <p id="add-url-error" className="field-error" role="alert">
            {fieldError}
          </p>
        )}
        {clipMsg && (
          <p id="add-url-clip" className="muted">
            {clipMsg}
          </p>
        )}
        {showClipboardButton && (
          <button type="button" className="secondary" onClick={pasteClipboard}>
            <ClipboardPaste aria-hidden="true" size={20} />
            貼上剪貼簿的連結
          </button>
        )}

        <label htmlFor="add-title">歌名（選填）</label>
        <input id="add-title" type="text" autoComplete="off" value={title} onChange={(e) => setTitle(e.target.value)} aria-describedby="add-hint" />
        <label htmlFor="add-artist">歌手（選填）</label>
        <input id="add-artist" type="text" autoComplete="off" value={artist} onChange={(e) => setArtist(e.target.value)} aria-describedby="add-hint" />
        <p id="add-hint" className="muted">
          填了歌名和歌手，比較容易找到正確的歌詞；不填的話系統會從影片標題判斷。
        </p>

        <button type="submit" className="primary" disabled={pending} aria-busy={pending}>
          {pending ? '送出中…' : '新增'}
        </button>
      </form>

      <h2>我的工作</h2>
      <div aria-live="polite" className="job-list">
        {success && <p className="success">{success}</p>}
        {loadError && jobs.length === 0 && <p className="field-error">載入失敗，請稍後再試。</p>}
        {!loading && !loadError && jobs.length === 0 && <p className="muted">還沒有送出過歌曲。</p>}
        <ul>
          {jobs.map((j) => (
            <li key={j.id} className="job-row">
              {j.status === 'done' ? (
                <Link to={`/s/${j.song_id}`} className="job-title">
                  {j.song?.title || '未命名'}
                </Link>
              ) : (
                <span className="job-title">{j.song?.title || '未命名'}</span>
              )}
              <StatusBadge
                status={j.status}
                progress={j.progress}
                error={j.error}
                retrying={retryingId === j.id}
                retryDescribedBy={retryError?.jobId === j.id ? `job-err-${j.id}` : undefined}
                onRetry={j.status === 'failed' && j.song?.youtube_id ? () => void onRetry(j.id, j.song?.youtube_id ?? null) : undefined}
              />
              {retryError?.jobId === j.id && (
                <p id={`job-err-${j.id}`} className="field-error job-retry-error" role="alert">
                  {retryError.message}
                </p>
              )}
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}
