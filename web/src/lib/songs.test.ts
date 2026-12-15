import { beforeEach, describe, expect, it, vi } from 'vitest'
import { setWho, supabase } from '../test/supabaseMock'
import { escapeLike, listFavorites, searchSongs, toggleFavorite } from './songs'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

/** 可 await 的查詢鏈：記錄每個方法的呼叫，最後回傳指定結果。 */
function makeChain(result: { data: unknown; error: unknown }) {
  const chain: Record<string, unknown> = {}
  for (const m of ['select', 'eq', 'ilike', 'order', 'limit', 'insert', 'delete']) {
    chain[m] = vi.fn().mockReturnValue(chain)
  }
  chain.then = (res: (v: unknown) => unknown, rej: (e: unknown) => unknown) => Promise.resolve(result).then(res, rej)
  return chain as Record<string, ReturnType<typeof vi.fn>> & PromiseLike<unknown>
}

beforeEach(() => {
  vi.clearAllMocks()
  setWho('user')
})

describe('escapeLike', () => {
  it('跳脫 % _ \\', () => {
    expect(escapeLike('50%_off')).toBe('50\\%\\_off')
    expect(escapeLike('a\\b')).toBe('a\\\\b')
  })
})

describe('searchSongs', () => {
  it('只選 id,title,artist,youtube_id，不碰 sheet，並套用條件', async () => {
    const chain = makeChain({ data: [], error: null })
    supabase.from.mockReturnValue(chain)
    await searchSongs('  晴  ')
    expect(supabase.from).toHaveBeenCalledWith('songs')
    expect(chain.select).toHaveBeenCalledWith('id, title, artist, youtube_id')
    expect(JSON.stringify(chain.select.mock.calls)).not.toContain('sheet')
    expect(chain.eq).toHaveBeenCalledWith('status', 'done')
    expect(chain.ilike).toHaveBeenCalledWith('search_text', '%晴%')
    expect(chain.order).toHaveBeenCalledWith('updated_at', { ascending: false })
    expect(chain.limit).toHaveBeenCalledWith(200)
  })

  it('萬用字元被跳脫，不能注入過濾語法', async () => {
    const chain = makeChain({ data: [], error: null })
    supabase.from.mockReturnValue(chain)
    await searchSongs('50%_off),id.eq.1')
    expect(chain.ilike).toHaveBeenCalledWith('search_text', '%50\\%\\_off),id.eq.1%')
  })

  it('空字串不加 ilike', async () => {
    const chain = makeChain({ data: [], error: null })
    supabase.from.mockReturnValue(chain)
    await searchSongs('   ')
    expect(chain.ilike).not.toHaveBeenCalled()
  })

  it('查詢錯誤時丟出例外', async () => {
    supabase.from.mockReturnValue(makeChain({ data: null, error: { message: 'x' } }))
    await expect(searchSongs('')).rejects.toBeTruthy()
  })
})

describe('listFavorites', () => {
  it('只取自己的收藏、僅 done 的歌，依收藏時間新到舊', async () => {
    const chain = makeChain({
      data: [
        { created_at: 't2', songs: { id: 'a', title: 'A', artist: 'X', youtube_id: null } },
        { created_at: 't1', songs: null },
      ],
      error: null,
    })
    supabase.from.mockReturnValue(chain)
    const out = await listFavorites()
    expect(supabase.from).toHaveBeenCalledWith('favorites')
    expect(chain.eq).toHaveBeenCalledWith('user_id', 'u1')
    expect(chain.eq).toHaveBeenCalledWith('songs.status', 'done')
    expect(chain.order).toHaveBeenCalledWith('created_at', { ascending: false })
    expect(out).toEqual([{ id: 'a', title: 'A', artist: 'X', youtube_id: null }])
  })
})

describe('toggleFavorite', () => {
  it('on=true 新增、on=false 刪除，且限定目前使用者', async () => {
    const add = makeChain({ data: null, error: null })
    supabase.from.mockReturnValue(add)
    await toggleFavorite('s1', true)
    expect(add.insert).toHaveBeenCalledWith({ user_id: 'u1', song_id: 's1' })

    const del = makeChain({ data: null, error: null })
    supabase.from.mockReturnValue(del)
    await toggleFavorite('s1', false)
    expect(del.delete).toHaveBeenCalled()
    expect(del.eq).toHaveBeenCalledWith('user_id', 'u1')
    expect(del.eq).toHaveBeenCalledWith('song_id', 's1')
  })

  it('失敗時丟出例外', async () => {
    supabase.from.mockReturnValue(makeChain({ data: null, error: { message: 'x' } }))
    await expect(toggleFavorite('s1', true)).rejects.toBeTruthy()
  })
})
