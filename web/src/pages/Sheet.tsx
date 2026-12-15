import { ArrowLeft, Download, Flag, LogOut } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import ReportDialog from '../components/ReportDialog'
import { useSession } from '../lib/auth'
import { dropRecent, getRecent, putRecent } from '../lib/cache'
import { buildOfflineHtml, downloadHtml, offlineFileName } from '../lib/offline'
import {
  MSG,
  scheduleAudioRefresh,
  sheetMessage,
  sheetOnly,
  signedAudioUrl,
  type SheetData,
  type Theme,
  type ToSheet,
} from '../lib/sheetBridge'
import { supabase } from '../lib/supabase'

/** 譜面模板（由 sheet_builder.py --runtime 產生，放在 public/） */
export const SHEET_PAGE = '/sheet.html'
const THEME_KEY = 'genpu-theme'

type Phase = 'loading' | 'ready' | 'notfound' | 'pending' | 'failed' | 'offline' | 'error'

interface SongRow {
  sheet: SheetData | null
  audio_path: string | null
  yt_offset: number | null
  youtube_id: string | null
  title: string
  artist: string
  status: string
  error: string | null
}

/** 資料庫的歌名、歌手和 YouTube 設定（管理者可能改過）優先於 sheet 裡的舊值。
 *  song_id 一律用資料庫的 id：搬移來的舊樂譜存的是 S001 之類的本機編號，離線快取要用網址的 id 才查得到。 */
function withDbFields(row: SongRow, songId: string): SheetData {
  const sheet = row.sheet as SheetData
  return sheetOnly({
    ...sheet,
    song_id: songId,
    title: row.title || sheet.title,
    artist: row.artist ?? sheet.artist,
    youtube: row.youtube_id ? { id: row.youtube_id, offset: Number(row.yt_offset) || 0 } : null,
  })
}

function storedTheme(): Theme | null {
  try {
    const v = localStorage.getItem(THEME_KEY)
    return v === 'light' || v === 'dark' ? v : null
  } catch {
    return null
  }
}

/**
 * 譜面頁（/s/:songId）：全螢幕子頁，上方只有返回、歌名和幾個動作，譜面本身是 iframe 裡的 sheet.html。
 * 流程：先顯示 IndexedDB 的快取 → 查資料庫 → 用資料庫的 YouTube 設定覆寫 → 存快取 → 有音檔才拿臨時網址。
 */
export default function Sheet() {
  // 換歌時整頁（含 iframe）重新掛載，模板只接受一次 genpu:load
  const { songId = '' } = useParams()
  return <SheetPage key={songId} songId={songId} />
}

function SheetPage({ songId }: { songId: string }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { session } = useSession()
  const frameRef = useRef<HTMLIFrameElement>(null)

  const [song, setSong] = useState<SheetData | null>(null)
  const [phase, setPhase] = useState<Phase>('loading')
  const [stale, setStale] = useState(false)
  const [audioPath, setAudioPath] = useState<string | null>(null)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [frameKey, setFrameKey] = useState(0)
  const [readyKey, setReadyKey] = useState(-1)
  const [loadedKey, setLoadedKey] = useState(-1)
  const [attempt, setAttempt] = useState(0)
  const [showSpinner, setShowSpinner] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [notice, setNotice] = useState('')
  const [failMessage, setFailMessage] = useState('')
  const postedAudio = useRef<string | null>(null)

  // 1. 讀資料：快取先上，資料庫的結果到了再換
  useEffect(() => {
    let alive = true
    let shown: SheetData | null = null
    let freshArrived = false
    let freshFailed = false
    setSong(null)
    setPhase('loading')
    setStale(false)
    setAudioPath(null)
    setAudioUrl(null)

    void getRecent(songId).then((cached) => {
      if (!alive || !cached || freshArrived) return
      shown = cached
      setSong(cached)
      setPhase('ready')
      if (freshFailed) setStale(true)
    })

    async function fetchFresh() {
      const { data, error } = await supabase
        .from('songs')
        .select('sheet, audio_path, yt_offset, youtube_id, title, artist, status, error')
        .eq('id', songId)
        .maybeSingle<SongRow>()
      if (!alive) return
      if (error) {
        freshFailed = true
        // 網址裡的 id 不是 uuid → 當作找不到
        if ((error as { code?: string }).code === '22P02') setPhase('notfound')
        else if (shown) setStale(true)
        else setPhase(navigator.onLine === false ? 'offline' : 'error')
        return
      }
      if (!data) {
        void dropRecent(songId)
        setPhase('notfound')
        return
      }
      if (!data.sheet) {
        if (shown) setPhase('ready')
        else if (data.status === 'failed') {
          setFailMessage(data.error ?? '')
          setPhase('failed')
        } else setPhase('pending')
        return
      }
      const fresh = withDbFields(data, songId)
      void putRecent(fresh)
      // 有音檔才拿臨時網址；先拿到再交給 iframe，播放來源才會照原本的預設（音檔優先）
      let url: string | null = null
      if (data.audio_path) {
        try {
          url = await signedAudioUrl(data.audio_path)
        } catch {
          url = null // 拿不到就只用 YouTube
        }
        if (!alive) return
      }
      freshArrived = true
      setAudioPath(data.audio_path)
      setAudioUrl(url)
      if (!shown || JSON.stringify(shown) !== JSON.stringify(fresh)) {
        setSong(fresh)
        // 已經用快取載入過 iframe：資料不同就重新載入 iframe（模板只接受一次 genpu:load）
        if (shown) setFrameKey((k) => k + 1)
      }
      setPhase('ready')
    }

    fetchFresh().catch(() => {
      if (!alive) return
      freshFailed = true
      if (shown) setStale(true)
      else setPhase(navigator.onLine === false ? 'offline' : 'error')
    })
    return () => {
      alive = false
    }
  }, [songId, attempt])

  // 超過 300ms 還沒好才顯示載入中
  useEffect(() => {
    if (phase !== 'loading') return
    const t = setTimeout(() => setShowSpinner(true), 300)
    return () => {
      clearTimeout(t)
      setShowSpinner(false)
    }
  }, [phase])

  const post = useCallback((msg: ToSheet) => {
    frameRef.current?.contentWindow?.postMessage(msg, window.location.origin)
  }, [])

  // 2. iframe：先掛好監聽再設定 src，才不會錯過很快就送出的 genpu:ready
  useEffect(() => {
    const frame = frameRef.current
    if (!frame) return
    const key = frameKey
    function onMessage(e: MessageEvent) {
      if (e.source !== frame!.contentWindow) return
      const msg = sheetMessage(e)
      if (msg?.type === MSG.ready) setReadyKey(key)
    }
    window.addEventListener('message', onMessage)
    frame.src = SHEET_PAGE
    return () => window.removeEventListener('message', onMessage)
  }, [frameKey])

  // 3. iframe 準備好、資料也有了 → 送 genpu:load；之後網址換了 → 送 genpu:audio
  const ready = readyKey === frameKey
  useEffect(() => {
    if (!ready || !song) return
    if (loadedKey !== frameKey) {
      post({ type: MSG.load, song, audioUrl })
      postedAudio.current = audioUrl
      setLoadedKey(frameKey)
    } else if (audioUrl && audioUrl !== postedAudio.current) {
      post({ type: MSG.audio, audioUrl })
      postedAudio.current = audioUrl
    }
  }, [ready, song, audioUrl, frameKey, loadedKey, post])

  // 4. 臨時網址每 50 分鐘換新；iframe 回報播放錯誤時立刻換
  const loaded = loadedKey === frameKey
  useEffect(() => {
    if (!loaded || !audioPath) return
    const frame = frameRef.current
    return scheduleAudioRefresh((msg) => setAudioUrl(msg.audioUrl), audioPath, Date.now, {
      accept: (e) => e.source === frame?.contentWindow,
    })
  }, [loaded, audioPath, frameKey])

  // 5. 主題：別的分頁（或 iframe 裡的設定）改了 genpu-theme → 外層與 iframe 一起換
  useEffect(() => {
    function onStorage(e: StorageEvent) {
      if (e.key !== THEME_KEY) return
      const theme = storedTheme()
      if (theme) document.documentElement.dataset.theme = theme
      else delete document.documentElement.dataset.theme
      if (theme) post({ type: MSG.theme, theme })
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [post])
  useEffect(() => {
    const theme = storedTheme()
    if (loaded && theme) post({ type: MSG.theme, theme })
  }, [loaded, post])

  function goBack() {
    // 從站內點進來就回上一頁；直接開分享連結就回曲庫
    if (location.key !== 'default') navigate(-1)
    else navigate('/')
  }

  async function downloadOffline() {
    if (!song) return
    setNotice('')
    try {
      const res = await fetch(SHEET_PAGE)
      if (!res.ok) throw new Error(String(res.status))
      const html = buildOfflineHtml(await res.text(), song)
      downloadHtml(html, offlineFileName(song))
      setNotice('已下載離線版（只有譜，不含音檔）')
    } catch {
      setNotice('下載失敗，請再試一次')
    }
  }

  async function logout() {
    setNotice('')
    try {
      const { error } = await supabase.auth.signOut()
      if (error) setNotice('登出失敗，請再試一次')
    } catch {
      setNotice('登出失敗，請再試一次')
    }
  }

  const title = song?.title ?? '譜面'
  const showFrame = phase === 'ready' && !!song

  return (
    <div className="sheet-page">
      <header className="sheet-bar">
        <button type="button" className="icon-button" aria-label="返回" onClick={goBack}>
          <ArrowLeft aria-hidden="true" size={24} />
        </button>
        <h1 className="sheet-title">{title}</h1>
        <button type="button" className="sheet-action" aria-label="回報問題" onClick={() => setReportOpen(true)}
          disabled={phase === 'notfound'}>
          <Flag aria-hidden="true" size={20} />
          <span className="sheet-action-text">回報問題</span>
        </button>
        <button type="button" className="sheet-action" aria-label="下載離線版" onClick={downloadOffline} disabled={!song}>
          <Download aria-hidden="true" size={20} />
          <span className="sheet-action-text">下載離線版</span>
        </button>
        <button type="button" className="sheet-action" aria-label="登出" onClick={logout}>
          <LogOut aria-hidden="true" size={20} />
          <span className="sheet-action-text">登出</span>
        </button>
      </header>

      <div className="sheet-notices" role="status" aria-live="polite">
        {stale && <p className="sheet-notice">目前連不上網路，顯示上次看過的版本</p>}
        {notice && <p className="sheet-notice">{notice}</p>}
      </div>

      {phase === 'loading' && !song && (
        <div className="sheet-skeleton" aria-hidden={!showSpinner}>
          {showSpinner && <p className="status" role="status">載入譜面中…</p>}
        </div>
      )}
      {phase === 'notfound' && (
        <div className="state-box">
          <p>找不到這首歌</p>
          <Link to="/" className="retry">回曲庫</Link>
        </div>
      )}
      {phase === 'pending' && (
        <div className="state-box">
          <p>這首歌還在轉譜中，完成後就能看譜。</p>
          <Link to="/add" className="retry">看排隊狀態</Link>
        </div>
      )}
      {phase === 'failed' && (
        <div className="state-box">
          <p role="alert">這首歌轉譜失敗{failMessage ? `：${failMessage}` : ''}</p>
          <Link to="/add" className="retry">重新送出或換一個影片</Link>
        </div>
      )}
      {phase === 'offline' && (
        <div className="state-box">
          <p>目前沒有網路，這首歌也還沒存在這台裝置上。</p>
          <button type="button" className="retry" onClick={() => setAttempt((n) => n + 1)}>再試一次</button>
        </div>
      )}
      {phase === 'error' && (
        <div className="state-box">
          <p role="alert">譜面載入失敗</p>
          <button type="button" className="retry" onClick={() => setAttempt((n) => n + 1)}>再試一次</button>
        </div>
      )}

      <iframe
        key={frameKey}
        ref={frameRef}
        className={showFrame && loaded ? 'sheet-frame' : 'sheet-frame sheet-frame-hidden'}
        title={`${title} 的和弦譜`}
        allow="autoplay; encrypted-media; fullscreen"
      />

      {reportOpen && (
        <ReportDialog songId={songId} userId={session?.user.id ?? null} onClose={() => setReportOpen(false)} />
      )}
    </div>
  )
}
