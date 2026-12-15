import { describe, expect, it } from 'vitest'
import { parseYouTubeId } from './youtube'

const VID = 'dQw4w9WgXcQ'

describe('parseYouTubeId', () => {
  it.each([
    'https://youtu.be/dQw4w9WgXcQ?t=30',
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123',
    'https://m.youtube.com/watch?v=dQw4w9WgXcQ',
    'https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share',
    'https://youtube.com/shorts/dQw4w9WgXcQ',
    'https://www.youtube.com/watch?feature=share&v=dQw4w9WgXcQ&t=30s',
    'dQw4w9WgXcQ',
  ])('解析 %s', (text) => {
    expect(parseYouTubeId(text)).toBe(VID)
  })

  it.each(['hello', ''])('無效輸入 %j 回傳 null', (text) => {
    expect(parseYouTubeId(text)).toBeNull()
  })
})
