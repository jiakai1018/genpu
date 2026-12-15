import { beforeEach, describe, expect, it, vi } from 'vitest'
import { sampleSheet } from '../test/sheetFixture'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

// jsdom 沒有 IndexedDB：用記憶體裡的 Map 代替 idb-keyval
const store = new Map<string, unknown>()
vi.mock('idb-keyval', () => ({
  get: vi.fn(async (k: string) => store.get(k)),
  set: vi.fn(async (k: string, v: unknown) => void store.set(k, structuredClone(v))),
  del: vi.fn(async (k: string) => void store.delete(k)),
  delMany: vi.fn(async (ks: string[]) => ks.forEach((k) => store.delete(k))),
}))

const { getRecent, putRecent, RECENT_MAX } = await import('./cache')

const song = (n: number) => sampleSheet({ song_id: `s${n}`, title: `歌 ${n}` })

describe('最近看過的歌（IndexedDB 快取）', () => {
  beforeEach(() => store.clear())

  it('最多 20 首：寫入第 21 首時刪掉最久沒看的第 1 首', async () => {
    expect(RECENT_MAX).toBe(20)
    for (let n = 1; n <= 21; n++) await putRecent(song(n))
    expect(await getRecent('s1')).toBeNull()
    expect(await getRecent('s21')).toEqual(song(21))
  })

  it('讀取會更新順序：讀過第 2 首後再寫一首，被刪的是第 3 首', async () => {
    for (let n = 1; n <= 21; n++) await putRecent(song(n))
    expect(await getRecent('s2')).toEqual(song(2))
    await putRecent(song(22))
    expect(await getRecent('s3')).toBeNull()
    expect(await getRecent('s2')).toEqual(song(2))
    expect(await getRecent('s22')).toEqual(song(22))
    const songKeys = [...store.keys()].filter((k) => k !== 'recent:index')
    expect(songKeys).toHaveLength(20)
  })

  it('同一首重寫不會佔兩個位置，內容換成新的', async () => {
    await putRecent(song(1))
    await putRecent({ ...song(1), title: '新歌名' })
    expect((await getRecent('s1'))?.title).toBe('新歌名')
    expect(store.get('recent:index')).toEqual(['s1'])
  })

  it('只存樂譜資料：音檔路徑與臨時網址不進 IndexedDB', async () => {
    await putRecent({ ...song(1), audio_path: 's1.m4a', audioUrl: 'https://x/s1.m4a?token=t' } as never)
    const raw = JSON.stringify([...store.values()])
    expect(raw).not.toContain('m4a')
    expect(raw).not.toContain('token=')
  })

  it('IndexedDB 壞掉時不丟錯，當作沒有快取', async () => {
    const idb = await import('idb-keyval')
    vi.mocked(idb.get).mockRejectedValueOnce(new Error('blocked'))
    await expect(getRecent('s1')).resolves.toBeNull()
    vi.mocked(idb.set).mockRejectedValueOnce(new Error('quota'))
    await expect(putRecent(song(1))).resolves.toBeUndefined()
  })
})
