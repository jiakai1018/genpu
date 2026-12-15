import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { listFavoriteIds, toggleFavorite } from './songs'

interface FavoritesState {
  /** 收藏 id 是否已載入；未載入前不知道誰被收藏。 */
  ready: boolean
  ids: ReadonlySet<string>
  /** 依目前畫面上的狀態切換：樂觀更新，失敗時還原並顯示 toast。 */
  toggle: (songId: string, currentlyOn: boolean) => void
}

const FavoritesContext = createContext<FavoritesState>({ ready: false, ids: new Set(), toggle: () => {} })

const TOAST_MS = 3000

/** 曲庫與收藏頁共用的收藏狀態與 toast；收藏 id 只查一次。 */
export function FavoritesProvider({ children }: { children: ReactNode }) {
  const [ids, setIds] = useState<ReadonlySet<string>>(new Set())
  const [ready, setReady] = useState(false)
  const [toast, setToast] = useState('')
  const pending = useRef(new Set<string>())
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  useEffect(() => {
    let alive = true
    listFavoriteIds()
      .then((list) => {
        if (!alive) return
        setIds(new Set(list))
        setReady(true)
      })
      .catch(() => {})
    return () => {
      alive = false
      clearTimeout(timer.current)
    }
  }, [])

  const setOne = useCallback((id: string, on: boolean) => {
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
    <FavoritesContext.Provider value={{ ready, ids, toggle }}>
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

/** 單首歌的樂觀收藏：on 立刻反映，失敗自動還原（並由 Provider 顯示 toast）。 */
export function useOptimisticFavorite(songId: string): { on: boolean; toggle: () => void } {
  const { ids, toggle } = useFavorites()
  const on = ids.has(songId)
  return { on, toggle: () => toggle(songId, on) }
}
