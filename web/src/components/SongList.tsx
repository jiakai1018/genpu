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
  if (!youtubeId) {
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
    />
  )
}

function SongRow({ song, on, style }: { song: SongCard; on: boolean; style?: React.CSSProperties }) {
  const { toggle } = useFavorites()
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
        aria-label={`收藏 ${song.title}`}
        onClick={() => toggle(song.id, on)}
      >
        <Heart aria-hidden="true" size={22} fill={on ? 'currentColor' : 'none'} />
      </button>
    </li>
  )
}

function VirtualRows({ songs, isOn }: { songs: SongCard[]; isOn: (id: string) => boolean }) {
  const ref = useRef<HTMLUListElement>(null)
  const [offset, setOffset] = useState(0)
  useLayoutEffect(() => setOffset(ref.current?.offsetTop ?? 0), [])
  const v = useWindowVirtualizer({ count: songs.length, estimateSize: () => ROW_HEIGHT, overscan: 8, scrollMargin: offset })
  return (
    <ul ref={ref} className="song-list" style={{ height: v.getTotalSize(), position: 'relative' }}>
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
export default function SongList({ songs, isOn }: { songs: SongCard[]; isOn: (id: string) => boolean }) {
  if (songs.length > VIRTUAL_THRESHOLD) return <VirtualRows songs={songs} isOn={isOn} />
  return (
    <ul className="song-list">
      {songs.map((s) => (
        <SongRow key={s.id} song={s} on={isOn(s.id)} />
      ))}
    </ul>
  )
}

/** 載入中的骨架列（6 列），高度與真實列一致，避免畫面跳動。 */
export function SkeletonRows() {
  return (
    <ul className="song-list" aria-hidden="true">
      {Array.from({ length: 6 }, (_, i) => (
        <li key={i} className="song-row skeleton" />
      ))}
    </ul>
  )
}
