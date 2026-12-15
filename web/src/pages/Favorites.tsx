import { useCallback, useEffect, useState } from 'react'
import SongList, { FavoritesLoadError, SkeletonRows } from '../components/SongList'
import { useFavorites } from '../lib/favorites'
import { listFavorites, type SongCard } from '../lib/songs'

/** 收藏：進頁面時載入一次；取消收藏即時從清單移除，失敗時由共用狀態還原。 */
export default function Favorites() {
  const { ready, ids } = useFavorites()
  const [songs, setSongs] = useState<SongCard[] | null>(null)
  const [error, setError] = useState(false)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let alive = true
    setError(false)
    listFavorites()
      .then((rows) => alive && setSongs(rows))
      .catch(() => alive && setError(true))
    return () => {
      alive = false
    }
  }, [retry])

  const isOn = useCallback((id: string) => ids.has(id), [ids])
  const shown = ready ? (songs?.filter((s) => isOn(s.id)) ?? []) : (songs ?? [])

  let body
  if (error) {
    body = (
      <div className="state-box" role="alert">
        <p>載入失敗，請檢查網路後再試。</p>
        <button type="button" className="retry" onClick={() => setRetry((n) => n + 1)}>重試</button>
      </div>
    )
  } else if (songs === null) {
    body = <SkeletonRows />
  } else if (shown.length === 0) {
    body = (
      <div className="state-box muted">
        <p>還沒有收藏的歌曲。</p>
        <p>到「曲庫」找到喜歡的歌，點右邊的愛心就會收藏在這裡。</p>
      </div>
    )
  } else {
    body = <SongList songs={shown} isOn={isOn} />
  }

  return (
    <section>
      <h1>收藏</h1>
      <FavoritesLoadError />
      {body}
    </section>
  )
}
