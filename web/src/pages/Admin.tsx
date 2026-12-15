import { CheckCircle2, Loader2, Search, ShieldAlert, TriangleAlert, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link } from 'react-router'
import {
  addInvite,
  getSongState,
  listInvites,
  listReports,
  removeInvite,
  requestJob,
  resolveReport,
  storageUsage,
  updateSongMeta,
  type Invite,
  type JobKind,
  type Report,
  type SongState,
} from '../lib/admin'
import { searchSongs, type SongCard } from '../lib/songs'
import { parseYouTubeId } from '../lib/youtube'

const TABS = [
  { id: 'reports', label: '回報' },
  { id: 'fix', label: '歌曲修正' },
  { id: 'invites', label: '邀請名單' },
  { id: 'usage', label: '用量' },
] as const
type TabId = (typeof TABS)[number]['id']

const REPORT_TYPES: Record<string, string> = { timing: '對時不準', chords: '和弦錯', lyrics: '歌詞錯', other: '其他' }
const KIND_LABELS: Record<string, string> = { new: '新增', rechord: '重新辨識和弦', realign: '重新對齊', reprocess: '整首重跑' }
const JOB_STATUS: Record<string, string> = { queued: '排隊中', processing: '處理中' }
const SONG_STATUS: Record<string, string> = { queued: '排隊中', processing: '處理中', done: '已完成', failed: '失敗' }
const LIMIT_MB = 1024
const WARN_MB = 800
const BYTES_PER_MB = 1024 * 1024
const DEBOUNCE_MS = 200

function formatTime(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-TW', { hour12: false })
}

/** 一個可重試的載入流程：回傳資料、載入中與失敗狀態。 */
function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const loadRef = useRef(load)
  loadRef.current = load
  useEffect(() => {
    let alive = true
    setError(false)
    loadRef
      .current()
      .then((d) => alive && setData(d))
      .catch(() => alive && setError(true))
    return () => {
      alive = false
    }
  }, [attempt])
  const retry = useCallback(() => {
    setData(null)
    setAttempt((n) => n + 1)
  }, [])
  const loading = data === null && !error
  return { data, setData, loading, error, retry }
}

function LoadError({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="state-box" role="alert">
      <p>載入失敗，請稍後再試。</p>
      <button type="button" className="retry" onClick={onRetry}>
        重試
      </button>
    </div>
  )
}

function Loading() {
  return (
    <p className="muted" role="status">
      <Loader2 className="spin" aria-hidden="true" size={18} /> 載入中…
    </p>
  )
}

/** 回報：只列未處理的，標記後該列消失。 */
function ReportsSection() {
  const { data, setData, loading, error, retry } = useLoad<Report[]>(() => listReports('open'))
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState('')

  async function resolve(id: number) {
    setBusyId(id)
    setActionError('')
    try {
      await resolveReport(id)
      setData((rows) => (rows ?? []).filter((r) => r.id !== id))
    } catch (e) {
      setActionError(e instanceof Error ? e.message : '更新失敗，請再試一次')
    } finally {
      setBusyId(null)
    }
  }

  if (error) return <LoadError onRetry={retry} />
  if (loading) return <Loading />
  if (!data || data.length === 0) return <p className="muted">沒有待處理的回報</p>
  return (
    <>
      {actionError && (
        <p className="field-error" role="alert">
          {actionError}
        </p>
      )}
      <ul className="admin-list">
        {data.map((r) => (
          <li key={r.id} className="admin-row">
            <div className="admin-row-main">
              <span className="admin-tag">{REPORT_TYPES[r.type] ?? r.type}</span>
              <Link to={`/s/${r.song_id}`} className="admin-link">
                {r.title || '未命名'}
              </Link>
              {r.note && <p className="admin-note">{r.note}</p>}
              <time className="muted" dateTime={r.created_at}>
                {formatTime(r.created_at)}
              </time>
            </div>
            <button type="button" className="secondary" disabled={busyId === r.id} onClick={() => void resolve(r.id)}>
              <CheckCircle2 aria-hidden="true" size={20} />
              標記已處理
            </button>
          </li>
        ))}
      </ul>
    </>
  )
}

/** 簡單的「執行動作」輔助：送出期間停用、成功與失敗各有文字。 */
function useAction() {
  const [pending, setPending] = useState(false)
  const [ok, setOk] = useState('')
  const [err, setErr] = useState('')
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  async function run(fn: () => Promise<void>, okText: string): Promise<boolean> {
    setPending(true)
    setOk('')
    setErr('')
    try {
      await fn()
      if (alive.current) setOk(okText)
      return true
    } catch (e) {
      if (alive.current) setErr(e instanceof Error ? e.message : '送出失敗，請再試一次')
      return false
    } finally {
      if (alive.current) setPending(false)
    }
  }
  return { pending, ok, err, run }
}

function Feedback({ ok, err }: { ok: string; err: string }) {
  return (
    <div aria-live="polite">
      {ok && <p className="success">{ok}</p>}
      {err && (
        <p className="field-error" role="alert">
          {err}
        </p>
      )}
    </div>
  )
}

function SongForms({ song, initial, onChanged }: { song: SongCard; initial: SongState; onChanged: () => void }) {
  const [current, setCurrent] = useState({ title: song.title, artist: song.artist })
  const [method, setMethod] = useState<'deep' | 'template'>('deep')
  const [useVote, setUseVote] = useState(false)
  const [lyrics, setLyrics] = useState('')
  const [model, setModel] = useState<'small' | 'medium' | 'large-v3'>('medium')
  const [url, setUrl] = useState(song.youtube_id ?? '')
  const [offset, setOffset] = useState(String(initial.yt_offset))
  const [title, setTitle] = useState(song.title)
  const [artist, setArtist] = useState(song.artist)
  const [metaChanged, setMetaChanged] = useState(false)
  const [urlError, setUrlError] = useState('')
  const [metaError, setMetaError] = useState('')
  const rechord = useAction()
  const realign = useAction()
  const video = useAction()
  const meta = useAction()
  const lookup = useAction()
  const anyPending = rechord.pending || realign.pending || lookup.pending

  async function submitJob(action: ReturnType<typeof useAction>, kind: JobKind, params: Record<string, unknown>) {
    if (await action.run(() => requestJob(song.id, kind, params), '已加入排隊')) onChanged()
  }

  function saveVideo(e: FormEvent) {
    e.preventDefault()
    const id = parseYouTubeId(url)
    const sec = Number(offset)
    if (!id) return setUrlError('這不是 YouTube 影片連結')
    if (offset.trim() === '' || !Number.isFinite(sec)) return setUrlError('偏移要填數字（秒）')
    setUrlError('')
    void video.run(() => updateSongMeta(song.id, { youtube_id: id, yt_offset: sec }), '已儲存')
  }

  async function saveMeta(e: FormEvent) {
    e.preventDefault()
    const patch: { title?: string; artist?: string } = {}
    if (title.trim() !== current.title) patch.title = title.trim()
    if (artist.trim() !== current.artist) patch.artist = artist.trim()
    if (!title.trim()) return setMetaError('歌名不可空白')
    setMetaError('')
    if (!patch.title && patch.artist === undefined) return setMetaError('沒有變更')
    const saved = await meta.run(() => updateSongMeta(song.id, patch), '已儲存')
    if (saved) {
      setCurrent({ title: title.trim(), artist: artist.trim() })
      setMetaChanged(true)
    }
  }

  return (
    <>
      <section className="admin-card" aria-labelledby="fix-chords">
        <h3 id="fix-chords">重新辨識和弦</h3>
        <label htmlFor="fix-method">辨識方法</label>
        <select id="fix-method" value={method} onChange={(e) => setMethod(e.target.value as 'deep' | 'template')}>
          <option value="deep">深度模型（deep）</option>
          <option value="template">範本比對（template）</option>
        </select>
        <label className="check-row">
          <input type="checkbox" checked={useVote} onChange={(e) => setUseVote(e.target.checked)} />
          重複段落投票
        </label>
        <button type="button" className="primary" disabled={anyPending} onClick={() => void submitJob(rechord, 'rechord', { method, use_vote: useVote })}>
          重新辨識和弦
        </button>
        <Feedback ok={rechord.ok} err={rechord.err} />
      </section>

      <section className="admin-card" aria-labelledby="fix-lyrics">
        <h3 id="fix-lyrics">修正歌詞並重新對齊</h3>
        <label htmlFor="fix-lyrics-text">歌詞</label>
        <textarea id="fix-lyrics-text" rows={6} value={lyrics} onChange={(e) => setLyrics(e.target.value)} aria-describedby="fix-lyrics-hint" />
        <p id="fix-lyrics-hint" className="muted">
          留空會重新搜尋歌詞。
        </p>
        <label htmlFor="fix-model">對齊模型</label>
        <select id="fix-model" value={model} onChange={(e) => setModel(e.target.value as 'small' | 'medium' | 'large-v3')}>
          <option value="small">small（快）</option>
          <option value="medium">medium</option>
          <option value="large-v3">large-v3（最準、最慢）</option>
        </select>
        <button type="button" className="primary" disabled={anyPending} onClick={() => void submitJob(realign, 'realign', { lyrics, model_size: model })}>
          重新對齊
        </button>
        <Feedback ok={realign.ok} err={realign.err} />
      </section>

      <form className="admin-card" onSubmit={saveVideo} noValidate aria-labelledby="fix-video">
        <h3 id="fix-video">YouTube 連結和偏移</h3>
        <label htmlFor="fix-url">YouTube 連結</label>
        <input id="fix-url" type="text" inputMode="url" autoComplete="off" autoCapitalize="none" spellCheck={false} value={url} onChange={(e) => setUrl(e.target.value)} aria-invalid={urlError ? true : undefined} />
        <label htmlFor="fix-offset">偏移（秒）</label>
        <input id="fix-offset" type="text" inputMode="decimal" autoComplete="off" value={offset} onChange={(e) => setOffset(e.target.value)} aria-describedby="fix-offset-hint" />
        <p id="fix-offset-hint" className="muted">
          影片比音檔晚開始幾秒。
        </p>
        {urlError && (
          <p className="field-error" role="alert">
            {urlError}
          </p>
        )}
        <button type="submit" className="primary" disabled={video.pending}>
          儲存影片設定
        </button>
        <Feedback ok={video.ok} err={video.err} />
      </form>

      <form className="admin-card" onSubmit={(e) => void saveMeta(e)} noValidate aria-labelledby="fix-meta">
        <h3 id="fix-meta">歌名和歌手</h3>
        <label htmlFor="fix-title">歌名</label>
        <input id="fix-title" type="text" autoComplete="off" value={title} onChange={(e) => setTitle(e.target.value)} />
        <label htmlFor="fix-artist">歌手</label>
        <input id="fix-artist" type="text" autoComplete="off" value={artist} onChange={(e) => setArtist(e.target.value)} />
        {metaError && (
          <p className="field-error" role="alert">
            {metaError}
          </p>
        )}
        <button type="submit" className="primary" disabled={meta.pending}>
          儲存歌名和歌手
        </button>
        <Feedback ok={meta.ok} err={meta.err} />
        {metaChanged && (
          <div className="admin-followup">
            <p className="muted">歌名或歌手改了，要用新的名稱重新搜尋歌詞嗎？</p>
            <button type="button" className="secondary" disabled={anyPending} onClick={() => void submitJob(lookup, 'realign', { lyrics: '', model_size: 'medium' })}>
              重新找歌詞
            </button>
            <Feedback ok={lookup.ok} err={lookup.err} />
          </div>
        )}
      </form>
    </>
  )
}

function SongFix() {
  const [input, setInput] = useState('')
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<SongCard[] | null>(null)
  const [searchError, setSearchError] = useState(false)
  const [chosen, setChosen] = useState<SongCard | null>(null)

  useEffect(() => {
    const t = setTimeout(() => setQuery(input.trim()), DEBOUNCE_MS)
    return () => clearTimeout(t)
  }, [input])

  useEffect(() => {
    if (!query) {
      setResults(null)
      return
    }
    let alive = true
    setSearchError(false)
    searchSongs(query)
      .then((r) => alive && setResults(r.slice(0, 20)))
      .catch(() => alive && setSearchError(true))
    return () => {
      alive = false
    }
  }, [query])

  return (
    <>
      <div className="admin-search">
        <Search aria-hidden="true" size={20} />
        <input type="search" aria-label="搜尋歌曲" placeholder="輸入歌名或歌手" autoComplete="off" value={input} onChange={(e) => setInput(e.target.value)} />
      </div>
      {searchError && (
        <p className="field-error" role="alert">
          搜尋失敗，請再試一次。
        </p>
      )}
      {results && results.length === 0 && <p className="muted">找不到符合的歌曲</p>}
      {results && results.length > 0 && (
        <ul className="admin-list">
          {results.map((s) => (
            <li key={s.id}>
              <button type="button" className="admin-pick" aria-pressed={chosen?.id === s.id} onClick={() => setChosen(s)}>
                <span className="song-title">{s.title}</span>
                <span className="muted">{s.artist}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {chosen && <SongPanel key={chosen.id} song={chosen} />}
    </>
  )
}

/** 選定歌曲後的修正面板：先載入目前狀態，再顯示表單。 */
function SongPanel({ song }: { song: SongCard }) {
  const { data, setData, loading, error, retry } = useLoad<SongState>(() => getSongState(song.id))
  const refresh = useCallback(() => {
    getSongState(song.id)
      .then(setData)
      .catch(() => {})
  }, [song.id, setData])

  if (error) return <LoadError onRetry={retry} />
  if (loading || !data) return <Loading />
  const job = data.activeJob
  return (
    <div className="admin-panel">
      <h2 className="admin-song">{song.title}</h2>
      <p className="admin-status" aria-live="polite">
        狀態：{SONG_STATUS[data.status] ?? data.status}
        {job && `；進行中：${KIND_LABELS[job.kind] ?? job.kind}（${JOB_STATUS[job.status] ?? job.status}）`}
      </p>
      {data.error && <p className="field-error">{data.error}</p>}
      <SongForms song={song} initial={data} onChanged={refresh} />
    </div>
  )
}

function InvitesSection() {
  const { data, setData, loading, error, retry } = useLoad<Invite[]>(listInvites)
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState('')
  const [removeError, setRemoveError] = useState('')
  const [removing, setRemoving] = useState<string | null>(null)

  async function add(e: FormEvent) {
    e.preventDefault()
    setFormError('')
    setBusy(true)
    try {
      await addInvite(email)
      setEmail('')
      retry()
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '新增失敗，請再試一次')
    } finally {
      setBusy(false)
    }
  }

  async function remove(target: string) {
    setRemoving(target)
    setRemoveError('')
    try {
      await removeInvite(target)
      setData((rows) => (rows ?? []).filter((r) => r.email !== target))
    } catch (err) {
      setRemoveError(err instanceof Error ? err.message : '移除失敗，請再試一次')
    } finally {
      setRemoving(null)
    }
  }

  return (
    <>
      <form className="admin-add" onSubmit={(e) => void add(e)} noValidate>
        <label htmlFor="invite-email">Email</label>
        <div className="admin-add-row">
          <input id="invite-email" type="email" inputMode="email" autoComplete="off" autoCapitalize="none" spellCheck={false} value={email} onChange={(e) => setEmail(e.target.value)} aria-invalid={formError ? true : undefined} />
          <button type="submit" className="primary" disabled={busy}>
            加入名單
          </button>
        </div>
        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}
      </form>
      {removeError && (
        <p className="field-error" role="alert">
          {removeError}
        </p>
      )}
      {error ? (
        <LoadError onRetry={retry} />
      ) : loading ? (
        <Loading />
      ) : !data || data.length === 0 ? (
        <p className="muted">名單是空的</p>
      ) : (
        <ul className="admin-list">
          {data.map((i) => (
            <li key={i.email} className="admin-row">
              <span className="admin-email">{i.email}</span>
              <button type="button" className="secondary" aria-label={`移除 ${i.email}`} disabled={removing === i.email} onClick={() => void remove(i.email)}>
                <Trash2 aria-hidden="true" size={20} />
                移除
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function UsageSection() {
  const { data, loading, error, retry } = useLoad<number>(storageUsage)
  if (error) return <LoadError onRetry={retry} />
  if (loading || data === null) return <Loading />
  const mb = data / BYTES_PER_MB
  const warn = mb >= WARN_MB
  return (
    <div className={warn ? 'usage usage-warn' : 'usage'}>
      <p className="usage-text">已用 {Math.round(mb)} MB / {LIMIT_MB} MB</p>
      <progress max={LIMIT_MB} value={Math.min(mb, LIMIT_MB)} aria-label="音檔儲存用量" />
      {warn && (
        <p className="usage-alert" role="alert">
          <TriangleAlert aria-hidden="true" size={20} />
          接近上限，請清理不需要的音檔
        </p>
      )}
    </div>
  )
}

/** 管理頁：回報、歌曲修正、邀請名單、用量四個分頁（真正的權限由 RLS 與 RPC 把關）。 */
export default function Admin() {
  const [tab, setTab] = useState<TabId>('reports')

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const i = TABS.findIndex((t) => t.id === tab)
    const next = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : null
    if (next === null) return
    e.preventDefault()
    const target = TABS[(next + TABS.length) % TABS.length]
    setTab(target.id)
    document.getElementById(`admin-tab-${target.id}`)?.focus()
  }

  return (
    <section className="admin">
      <h1>
        <ShieldAlert aria-hidden="true" size={22} /> 管理
      </h1>
      <div className="admin-tabs" role="tablist" aria-label="管理區塊" onKeyDown={onKeyDown}>
        {TABS.map((t) => (
          <button key={t.id} id={`admin-tab-${t.id}`} type="button" role="tab" aria-selected={tab === t.id} aria-controls="admin-panel" tabIndex={tab === t.id ? 0 : -1} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      <div id="admin-panel" role="tabpanel" aria-labelledby={`admin-tab-${tab}`} className="admin-body">
        {tab === 'reports' && <ReportsSection />}
        {tab === 'fix' && <SongFix />}
        {tab === 'invites' && <InvitesSection />}
        {tab === 'usage' && <UsageSection />}
      </div>
    </section>
  )
}
