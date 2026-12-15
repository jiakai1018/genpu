import { Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import SongList, { FavoritesLoadError, SkeletonRows } from '../components/SongList'
import { useFavorites } from '../lib/favorites'
import { searchSongs, type SongCard } from '../lib/songs'

const DEBOUNCE_MS = 200
const SKELETON_DELAY_MS = 300

/** 曲庫：頂端固定搜尋框，輸入停 200ms 後查詢。 */
export default function Library() {
  const { ids } = useFavorites()
  const [input, setInput] = useState('')
  const [query, setQuery] = useState('')
  const [retry, setRetry] = useState(0)
  const [songs, setSongs] = useState<SongCard[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [showSkeleton, setShowSkeleton] = useState(false)
  const seq = useRef(0)

  useEffect(() => {
    const t = setTimeout(() => setQuery(input), input === query ? 0 : DEBOUNCE_MS)
    return () => clearTimeout(t)
  }, [input, query])

  useEffect(() => {
    const id = ++seq.current
    setLoading(true)
    setError(false)
    searchSongs(query)
      .then((rows) => id === seq.current && (setSongs(rows), setLoading(false)))
      .catch(() => id === seq.current && (setError(true), setLoading(false)))
    return () => {
      seq.current++
    }
  }, [query, retry])

  useEffect(() => {
    if (!loading) return setShowSkeleton(false)
    const t = setTimeout(() => setShowSkeleton(true), SKELETON_DELAY_MS)
    return () => clearTimeout(t)
  }, [loading])

  const isOn = useCallback((id: string) => ids.has(id), [ids])

  let body
  if (error) {
    body = (
      <div className="state-box" role="alert">
        <p>載入失敗，請檢查網路後再試。</p>
        <button type="button" className="retry" onClick={() => setRetry((n) => n + 1)}>重試</button>
      </div>
    )
  } else if (songs === null || (loading && songs.length === 0)) {
    body = showSkeleton ? <SkeletonRows /> : <div className="list-reserve" aria-hidden="true" />
  } else if (songs.length === 0) {
    body = <p className="state-box muted">{query.trim() ? '找不到符合的歌曲，換個關鍵字試試。' : '曲庫還沒有歌曲，到「新增」貼上 YouTube 連結吧。'}</p>
  } else {
    body = <SongList songs={songs} isOn={isOn} busy={loading} />
  }

  return (
    <section>
      <div className="search-bar">
        <Search aria-hidden="true" size={20} />
        <input
          type="search"
          role="searchbox"
          aria-label="搜尋歌名或歌手"
          placeholder="搜尋歌名或歌手"
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
      </div>
      <FavoritesLoadError />
      {body}
    </section>
  )
}
