// 與 Python library.youtube_id / worker.youtube.parse_video_id 規則相同
const URL_PATTERN = /(?:v=|youtu\.be\/|shorts\/|embed\/|live\/)([A-Za-z0-9_-]{11})/
const BARE_ID = /^[A-Za-z0-9_-]{11}$/

/** 從各種 YouTube 網址或 11 碼 ID 取出影片 ID；解析不到回傳 null。 */
export function parseYouTubeId(text: string): string | null {
  const value = (text ?? '').trim()
  const match = URL_PATTERN.exec(value)
  if (match) return match[1]
  return BARE_ID.test(value) ? value : null
}
