import { useWindowVirtualizer } from '@tanstack/react-virtual'
import { Heart, Music } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useFavorites } from '../lib/favorites'
import type { SongCard } from '../lib/songs'

/** 超過這個數量改用虛擬捲動。 */
export const VIRTUAL_THRESHOLD = 100
const ROW_HEIGHT = 72

function Cover({ youtubeId }: { youtubeId: string | null }) {
  const [failed, setFailed] = useState(false)
  if (!youtubeId || failed) {
    return (
      <span className="cover cover-empty">
        <Music aria-hidden="true" size={24} />
      </span>
    )
  }
  return (
    <img
      className="cover"
      src={`https://i.ytimg.com/vi/${youtubeId}/mqdefault.jpg`}
      alt=""
      width={96}
      height={54}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  )
}

function SongRow({ song, on, style }: { song: SongCard; on: boolean; style?: React.CSSProperties }) {
  const { toggle, ready } = useFavorites()
  return (
    <li className="song-row" style={style}>
      <Link className="song-main" to={`/s/${song.id}`}>
        <Cover youtubeId={song.youtube_id} />
        <span className="song-text">
          <span className="song-title">{song.title}</span>
          <span className="song-artist muted">{song.artist}</span>
        </span>
      </Link>
      <button
        type="button"
        className="heart"
        aria-pressed={on}
        disabled={!ready}
        aria-label={`收藏 ${song.title}`}
        onClick={() => toggle(song.id, on)}
      >
        <Heart aria-hidden="true" size={22} fill={on ? 'currentColor' : 'none'} />
      </button>
    </li>
  )
}

function VirtualRows({ songs, isOn, busy }: { songs: SongCard[]; isOn: (id: string) => boolean; busy: boolean }) {
  const ref = useRef<HTMLUListElement>(null)
  const [offset, setOffset] = useState(0)
  useLayoutEffect(() => setOffset((ref.current?.getBoundingClientRect().top ?? 0) + window.scrollY), [])
  const v = useWindowVirtualizer({ count: songs.length, estimateSize: () => ROW_HEIGHT, overscan: 8, scrollMargin: offset })
  return (
    <ul ref={ref} className="song-list" aria-busy={busy} style={{ height: v.getTotalSize(), position: 'relative' }}>
      {v.getVirtualItems().map((item) => (
        <SongRow
          key={songs[item.index].id}
          song={songs[item.index]}
          on={isOn(songs[item.index].id)}
          style={{
            position: 'absolute',
            top: 0,
            left: 0,
            right: 0,
            height: ROW_HEIGHT,
            transform: `translateY(${item.start - v.options.scrollMargin}px)`,
          }}
        />
      ))}
    </ul>
  )
}

/** 曲庫與收藏頁共用的歌曲清單；isOn 決定愛心是否亮起。 */
export default function SongList({ songs, isOn, busy = false }: { songs: SongCard[]; isOn: (id: string) => boolean; busy?: boolean }) {
  if (songs.length > VIRTUAL_THRESHOLD) return <VirtualRows songs={songs} isOn={isOn} busy={busy} />
  return (
    <ul className="song-list" aria-busy={busy}>
      {songs.map((s) => (
        <SongRow key={s.id} song={s} on={isOn(s.id)} />
      ))}
    </ul>
  )
}

/** 載入中的骨架列（6 列），高度與真實列一致，避免畫面跳動。 */
export function SkeletonRows() {
  return (
    <ul className="song-list" aria-hidden="true" aria-busy="true">
      {Array.from({ length: 6 }, (_, i) => (
        <li key={i} className="song-row skeleton" />
      ))}
    </ul>
  )
}

/** 收藏狀態載入失敗時的提示；愛心維持停用，重試成功後才啟用。 */
export function FavoritesLoadError() {
  const { loadError, retry } = useFavorites()
  if (!loadError) return null
  return (
    <div className="state-box" role="alert">
      <p>無法載入收藏狀態</p>
      <button type="button" className="retry" onClick={retry}>重試</button>
    </div>
  )
}
