import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { listFavoriteIds, toggleFavorite } from './songs'

interface FavoritesState {
  /** 收藏 id 是否已載入；未載入前不知道誰被收藏。 */
  ready: boolean
  /** 收藏 id 載入失敗；此時愛心維持停用，直到重試成功。 */
  loadError: boolean
  retry: () => void
  ids: ReadonlySet<string>
  /** 依目前畫面上的狀態切換：樂觀更新，失敗時還原並顯示 toast。 */
  toggle: (songId: string, currentlyOn: boolean) => void
}

const FavoritesContext = createContext<FavoritesState>({ ready: false, loadError: false, retry: () => {}, ids: new Set(), toggle: () => {} })

const TOAST_MS = 3000

/** 曲庫與收藏頁共用的收藏狀態與 toast；收藏 id 只查一次。 */
export function FavoritesProvider({ children }: { children: ReactNode }) {
  const [ids, setIds] = useState<ReadonlySet<string>>(new Set())
  const [ready, setReady] = useState(false)
  const [loadError, setLoadError] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [toast, setToast] = useState('')
  // 初始載入完成前使用者做過的切換；載入結果要合併這些，不能被覆蓋
  const overrides = useRef(new Map<string, boolean>())
  const pending = useRef(new Set<string>())
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  useEffect(() => {
    let alive = true
    setLoadError(false)
    listFavoriteIds()
      .then((list) => {
        if (!alive) return
        const next = new Set(list)
        overrides.current.forEach((on, id) => (on ? next.add(id) : next.delete(id)))
        overrides.current.clear()
        setIds(next)
        setReady(true)
      })
      .catch(() => alive && setLoadError(true))
    return () => {
      alive = false
    }
  }, [attempt])

  useEffect(() => () => clearTimeout(timer.current), [])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])

  const setOne = useCallback((id: string, on: boolean) => {
    overrides.current.set(id, on)
    setIds((prev) => {
      const next = new Set(prev)
      if (on) next.add(id)
      else next.delete(id)
      return next
    })
  }, [])

  const toggle = useCallback(
    (songId: string, currentlyOn: boolean) => {
      if (pending.current.has(songId)) return
      pending.current.add(songId)
      setOne(songId, !currentlyOn)
      toggleFavorite(songId, !currentlyOn)
        .catch(() => {
          setOne(songId, currentlyOn)
          setToast('收藏失敗，請再試一次')
          clearTimeout(timer.current)
          timer.current = setTimeout(() => setToast(''), TOAST_MS)
        })
        .finally(() => pending.current.delete(songId))
    },
    [setOne],
  )

  return (
    <FavoritesContext.Provider value={{ ready, loadError, retry, ids, toggle }}>
      {children}
      <div className="toast-region" role="status" aria-live="polite">
        {toast && <p className="toast">{toast}</p>}
      </div>
    </FavoritesContext.Provider>
  )
}

export function useFavorites(): FavoritesState {
  return useContext(FavoritesContext)
}
