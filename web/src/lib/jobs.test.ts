import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setWho, supabase } from '../test/supabaseMock'
import { findYouTubeToken, latestPerSong, submitSong, useMyJobs, type Job } from './jobs'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

const ID = 'dQw4w9WgXcQ'

beforeEach(() => {
  vi.clearAllMocks()
  setWho('user')
})
afterEach(() => vi.useRealTimers())

describe('submitSong', () => {
  it('無法解析的網址：不呼叫 RPC', async () => {
    const r = await submitSong({ url: 'https://example.com/x' })
    expect(r).toEqual({ kind: 'error', message: '這不是 YouTube 影片連結' })
    expect(supabase.rpc).not.toHaveBeenCalled()
  })

  it('成功：傳 ID，空白的選填欄位傳 null、有值的去頭尾空白', async () => {
    supabase.rpc.mockResolvedValue({ data: { result: 'queued', song_id: 's1' }, error: null })
    const r = await submitSong({ url: `https://youtu.be/${ID}`, title: '  晴天 ', artist: '   ' })
    expect(r).toEqual({ kind: 'queued', songId: 's1' })
    expect(supabase.rpc).toHaveBeenCalledWith('submit_song', { p_youtube_id: ID, p_title: '晴天', p_artist: null })
  })

  it.each(['queued', 'exists', 'requeued'] as const)('結果 %s', async (kind) => {
    supabase.rpc.mockResolvedValue({ data: { result: kind, song_id: 's9' }, error: null })
    expect(await submitSong({ url: ID })).toEqual({ kind, songId: 's9' })
  })

  it.each([
    ['invalid_id', '這不是 YouTube 影片連結'],
    ['daily_limit', '今天已經新增 5 首了，明天（台灣時間 0 點後）再來'],
    ['pending_limit', '你已經有 3 首在排隊，等其中一首完成再送'],
    ['boom', '送出失敗，請再試一次'],
  ])('錯誤碼 %s 對應訊息', async (code, message) => {
    supabase.rpc.mockResolvedValue({ data: null, error: { message: code } })
    expect(await submitSong({ url: ID })).toEqual({ kind: 'error', message })
  })

  it('錯誤訊息是 constructor 等原型屬性名稱時仍回一般錯誤', async () => {
    for (const code of ['constructor', 'toString', '__proto__']) {
      supabase.rpc.mockResolvedValueOnce({ data: null, error: { message: code } })
      expect(await submitSong({ url: ID })).toEqual({ kind: 'error', message: '送出失敗，請再試一次' })
    }
  })

  it('RPC 丟例外也回一般錯誤；回傳格式不明也是', async () => {
    supabase.rpc.mockRejectedValueOnce(new Error('net'))
    expect(await submitSong({ url: ID })).toEqual({ kind: 'error', message: '送出失敗，請再試一次' })
    supabase.rpc.mockResolvedValueOnce({ data: { result: 'weird' }, error: null })
    expect(await submitSong({ url: ID })).toEqual({ kind: 'error', message: '送出失敗，請再試一次' })
  })
})

describe('findYouTubeToken', () => {
  it('從分享文字取出網址', () => {
    expect(findYouTubeToken(`看這個 https://youtu.be/${ID}`)).toBe(`https://youtu.be/${ID}`)
  })
  it('優先取網址而不是剛好 11 碼的普通單字', () => {
    expect(findYouTubeToken(`abcdefghijk https://youtu.be/${ID}`)).toBe(`https://youtu.be/${ID}`)
  })
  it('中文緊貼網址、後面接全形標點：取乾淨網址', () => {
    expect(findYouTubeToken(`看這個https://youtu.be/${ID}?t=30，好聽`)).toBe(`https://youtu.be/${ID}?t=30`)
    expect(findYouTubeToken(`（https://youtu.be/${ID}）`)).toBe(`https://youtu.be/${ID}`)
    expect(findYouTubeToken(`來聽 https://youtu.be/${ID}.`)).toBe(`https://youtu.be/${ID}`)
    expect(findYouTubeToken(`https://www.youtube.com/watch?v=${ID}&list=PL1。`)).toBe(`https://www.youtube.com/watch?v=${ID}&list=PL1`)
  })
  it('多個網址：第一個解析得到的優先', () => {
    expect(findYouTubeToken(`https://example.com/a https://youtu.be/${ID} https://youtu.be/AAAAAAAAAAA`)).toBe(`https://youtu.be/${ID}`)
  })
  it('11 碼 ID 後面接標點也認得', () => {
    expect(findYouTubeToken(`ID 是${ID}，謝謝`)).toBe(ID)
    expect(findYouTubeToken(`${ID}。`)).toBe(ID)
  })
  it('只有 11 碼 ID 也可以；沒有就回傳 null', () => {
    expect(findYouTubeToken(ID)).toBe(ID)
    expect(findYouTubeToken('沒有連結')).toBeNull()
  })
})

type Handler = () => void
function fakeChannel() {
  const ch: { handler: Handler; status: (s: string) => void; on: ReturnType<typeof vi.fn>; subscribe: ReturnType<typeof vi.fn> } = {
    handler: () => {},
    status: () => {},
    on: vi.fn(),
    subscribe: vi.fn(),
  }
  ch.on.mockImplementation((_t: string, _f: unknown, cb: Handler) => ((ch.handler = cb), ch))
  ch.subscribe.mockImplementation((cb: (s: string) => void) => ((ch.status = cb), ch))
  supabase.channel.mockReturnValue(ch)
  return ch
}

const row = (id: string, status: string, extra = {}) => ({
  id, song_id: 's' + id, kind: 'new', status, progress: null, error: null, created_at: 't',
  songs: { title: '歌' + id, artist: '', youtube_id: ID }, ...extra,
})

function setupJobs(rows: () => unknown[]) {
  const chain: Record<string, unknown> = {}
  const calls: Record<string, unknown[][]> = {}
  for (const m of ['select', 'eq', 'order', 'limit']) {
    chain[m] = vi.fn((...a: unknown[]) => ((calls[m] ??= []).push(a), chain))
  }
  chain.then = (res: (v: unknown) => unknown, rej: (e: unknown) => unknown) =>
    Promise.resolve({ data: rows(), error: null }).then(res, rej)
  supabase.from.mockImplementation(() => chain)
  return calls
}

describe('latestPerSong', () => {
  it('同一首歌只留最新（先出現）的一筆', () => {
    const mk = (id: string, song_id: string, status: Job['status']) => ({ id, song_id, status }) as Job
    const out = latestPerSong([mk('3', 'a', 'queued'), mk('2', 'b', 'done'), mk('1', 'a', 'failed')])
    expect(out.map((j) => j.id)).toEqual(['3', '2'])
  })
})

describe('useMyJobs', () => {
  it('卸載時移除 visibilitychange 監聽', async () => {
    fakeChannel()
    setupJobs(() => [])
    const add = vi.spyOn(document, 'addEventListener')
    const remove = vi.spyOn(document, 'removeEventListener')
    const { result, unmount } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.loading).toBe(false))
    const added = add.mock.calls.find((c) => c[0] === 'visibilitychange')
    expect(added).toBeDefined()
    unmount()
    expect(remove).toHaveBeenCalledWith('visibilitychange', added![1])
    add.mockRestore()
    remove.mockRestore()
  })

  it('同一首歌有舊失敗與新排隊兩筆時只回傳最新一筆', async () => {
    fakeChannel()
    setupJobs(() => [row('2', 'queued', { song_id: 's1' }), row('1', 'failed', { song_id: 's1' })])
    const { result } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.jobs).toHaveLength(1))
    expect(result.current.jobs[0].id).toBe('2')
  })

  it('查自己的工作：requested_by、新到舊、最多 20 筆，並附歌名', async () => {
    const ch = fakeChannel()
    const calls = setupJobs(() => [row('1', 'queued')])
    const { result } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.jobs).toHaveLength(1))
    expect(calls.eq[0]).toEqual(['requested_by', 'u1'])
    expect(calls.order[0]).toEqual(['created_at', { ascending: false }])
    expect(calls.limit[0]).toEqual([20])
    expect(result.current.jobs[0]).toMatchObject({ id: '1', status: 'queued', song: { title: '歌1', youtube_id: ID } })
    expect(ch.on).toHaveBeenCalledWith(
      'postgres_changes',
      { event: '*', schema: 'public', table: 'jobs', filter: 'requested_by=eq.u1' },
      expect.any(Function),
    )
  })

  it('Realtime 事件後重新查詢', async () => {
    const ch = fakeChannel()
    let rows = [row('1', 'queued')]
    setupJobs(() => rows)
    const { result } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.jobs[0]?.status).toBe('queued'))
    rows = [row('1', 'processing', { progress: '分離人聲' })]
    await act(async () => ch.handler())
    await waitFor(() => expect(result.current.jobs[0]?.status).toBe('processing'))
  })

  it('卸載時移除頻道', async () => {
    const ch = fakeChannel()
    setupJobs(() => [])
    const { result, unmount } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.loading).toBe(false))
    unmount()
    expect(supabase.removeChannel).toHaveBeenCalledWith(ch)
  })

  it('分頁回到可見時重新查詢', async () => {
    fakeChannel()
    let n = 0
    setupJobs(() => (n++, [row('1', 'done')]))
    const { result } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.loading).toBe(false))
    const before = n
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await waitFor(() => expect(n).toBeGreaterThan(before))
  })

  it('Realtime 重新連上（再次 SUBSCRIBED）時重新查詢', async () => {
    const ch = fakeChannel()
    let n = 0
    setupJobs(() => (n++, []))
    const { result } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.loading).toBe(false))
    await act(async () => ch.status('SUBSCRIBED'))
    const before = n
    await act(async () => ch.status('CLOSED'))
    await act(async () => ch.status('SUBSCRIBED'))
    await waitFor(() => expect(n).toBeGreaterThan(before))
  })

  it('有排隊或轉檔中的工作時每 30 秒輪詢；全部結束就不輪詢', async () => {
    fakeChannel()
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let n = 0
    let status = 'queued'
    setupJobs(() => (n++, [row('1', status)]))
    const { result } = renderHook(() => useMyJobs())
    await waitFor(() => expect(result.current.jobs).toHaveLength(1))
    const a = n
    await act(() => vi.advanceTimersByTimeAsync(30_500))
    expect(n).toBeGreaterThan(a)
    status = 'done'
    await act(() => vi.advanceTimersByTimeAsync(30_500))
    await waitFor(() => expect(result.current.jobs[0].status).toBe('done'))
    const b = n
    await act(() => vi.advanceTimersByTimeAsync(90_000))
    expect(n).toBe(b)
  })
})
