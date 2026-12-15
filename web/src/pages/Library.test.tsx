import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FavoritesProvider } from '../lib/favorites'
import { setWho, supabase } from '../test/supabaseMock'
import Favorites from './Favorites'
import Library from './Library'

vi.mock('../lib/supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

type Result = { data: unknown; error: unknown }
type Calls = { table: string; ilike: string[]; insert: unknown[]; delete: number }

/** 依資料表回傳結果；songs 的結果可依搜尋字串決定，也可以回傳 Promise 以控制回應順序。 */
function setup(opts: {
  songs?: (q: string | null) => Result | Promise<Result>
  favIds?: string[]
  favRows?: unknown[]
  mutate?: Result | (() => Result | Promise<Result>)
  favIdsFail?: () => boolean
}) {
  const calls: Calls[] = []
  supabase.from.mockImplementation((table: string) => {
    const c: Calls = { table, ilike: [], insert: [], delete: 0 }
    calls.push(c)
    let q: string | null = null
    let mode: 'select' | 'insert' | 'delete' = 'select'
    let cols = ''
    const chain: Record<string, unknown> = {}
    chain.select = vi.fn((s: string) => ((cols = s), chain))
    chain.eq = vi.fn(() => chain)
    chain.order = vi.fn(() => chain)
    chain.limit = vi.fn(() => chain)
    chain.ilike = vi.fn((_c: string, p: string) => {
      c.ilike.push(p)
      q = p
      return chain
    })
    chain.insert = vi.fn((v: unknown) => ((mode = 'insert'), c.insert.push(v), chain))
    chain.delete = vi.fn(() => ((mode = 'delete'), c.delete++, chain))
    chain.then = (res: (v: unknown) => unknown, rej: (e: unknown) => unknown) => {
      let r: Result | Promise<Result>
      if (mode !== 'select') r = typeof opts.mutate === 'function' ? opts.mutate() : (opts.mutate ?? { data: null, error: null })
      else if (table === 'songs') r = (opts.songs ?? (() => ({ data: [], error: null })))(q)
      else if (cols.includes('songs')) r = { data: opts.favRows ?? [], error: null }
      else if (opts.favIdsFail?.()) r = { data: null, error: { message: 'x' } }
      else r = { data: (opts.favIds ?? []).map((song_id) => ({ song_id })), error: null }
      return Promise.resolve(r).then(res, rej)
    }
    return chain
  })
  return calls
}

const A = { id: 'a', title: '晴天', artist: '周杰倫', youtube_id: 'yt1' }
const B = { id: 'b', title: '稻香', artist: '周杰倫', youtube_id: null }

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>
}

function renderPage(page: 'library' | 'favorites') {
  return render(
    <MemoryRouter>
      <FavoritesProvider>
        {page === 'library' ? <Library /> : <Favorites />}
        <Where />
      </FavoritesProvider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  setWho('user')
})
afterEach(() => vi.useRealTimers())

describe('Library 搜尋', () => {
  it('打字「晴」：200ms 內不查詢，之後只查一次，條件為 ilike %晴%', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const calls = setup({ songs: () => ({ data: [A], error: null }) })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderPage('library')
    await screen.findByText('晴天')
    const before = calls.filter((c) => c.table === 'songs').length
    await user.type(screen.getByRole('searchbox'), '晴')
    await act(() => vi.advanceTimersByTimeAsync(150))
    expect(calls.filter((c) => c.table === 'songs').length).toBe(before)
    await act(() => vi.advanceTimersByTimeAsync(60))
    const songCalls = calls.filter((c) => c.table === 'songs')
    expect(songCalls.length).toBe(before + 1)
    expect(songCalls.at(-1)?.ilike).toEqual(['%晴%'])
  })

  it('連續輸入只送最後一次', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const calls = setup({})
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderPage('library')
    await act(() => vi.advanceTimersByTimeAsync(10))
    const before = calls.filter((c) => c.table === 'songs').length
    await user.type(screen.getByRole('searchbox'), '晴天')
    await act(() => vi.advanceTimersByTimeAsync(300))
    const songCalls = calls.filter((c) => c.table === 'songs').slice(before)
    expect(songCalls.map((c) => c.ilike)).toEqual([['%晴天%']])
  })

  it('舊的回應晚到，不會蓋掉新的結果', async () => {
    let resolveOld: (r: Result) => void = () => {}
    setup({
      songs: (q) => (q === '%晴%' ? new Promise<Result>((r) => (resolveOld = r)) : { data: q ? [B] : [], error: null }),
    })
    const user = userEvent.setup()
    renderPage('library')
    const box = screen.getByRole('searchbox')
    await user.type(box, '晴')
    await waitFor(() => expect(resolveOld).not.toBe(undefined))
    await new Promise((r) => setTimeout(r, 260))
    await user.type(box, '天')
    expect(await screen.findByText('稻香')).toBeInTheDocument()
    await act(async () => resolveOld({ data: [A], error: null }))
    expect(screen.getByText('稻香')).toBeInTheDocument()
    expect(screen.queryByText('晴天')).not.toBeInTheDocument()
  })

  it('沒有結果顯示空狀態；失敗顯示錯誤並可重試', async () => {
    let fail = true
    setup({ songs: () => (fail ? { data: null, error: { message: 'x' } } : { data: [], error: null }) })
    renderPage('library')
    expect(await screen.findByText(/載入失敗/)).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: /重試/ }))
    expect(await screen.findByText(/曲庫還沒有歌曲/)).toBeInTheDocument()
  })

  it('列：封面 lazy、點擊導向 /s/:id', async () => {
    setup({ songs: () => ({ data: [A, B], error: null }) })
    renderPage('library')
    const link = await screen.findByRole('link', { name: /晴天/ })
    const img = link.querySelector('img')!
    expect(img).toHaveAttribute('src', 'https://i.ytimg.com/vi/yt1/mqdefault.jpg')
    expect(img).toHaveAttribute('loading', 'lazy')
    expect(link).toHaveAttribute('href', '/s/a')
    expect((await screen.findByRole('link', { name: /稻香/ })).querySelector('img')).toBeNull()
  })
})

describe('收藏愛心', () => {
  it('立即切換；失敗時 aria-pressed 還原並出現 toast', async () => {
    let reject: (r: Result) => void = () => {}
    setup({ songs: () => ({ data: [A], error: null }), mutate: () => new Promise<Result>((r) => (reject = r)) })
    renderPage('library')
    const heart = await screen.findByRole('button', { name: /收藏 晴天/ })
    await waitFor(() => expect(heart).toBeEnabled())
    expect(heart).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(heart)
    expect(heart).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByText('收藏失敗，請再試一次')).not.toBeInTheDocument()
    await act(async () => reject({ data: null, error: { message: 'x' } }))
    expect(await screen.findByText('收藏失敗，請再試一次')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('收藏失敗，請再試一次')
    expect(heart).toHaveAttribute('aria-pressed', 'false')
  })

  it('等待中連點只送一次請求，畫面與最終意圖一致', async () => {
    let done: (r: Result) => void = () => {}
    const calls = setup({ songs: () => ({ data: [A], error: null }), mutate: () => new Promise<Result>((r) => (done = r)) })
    renderPage('library')
    const heart = await screen.findByRole('button', { name: /收藏 晴天/ })
    await waitFor(() => expect(heart).toBeEnabled())
    await userEvent.click(heart)
    await userEvent.click(heart)
    expect(calls.reduce((n, c) => n + c.insert.length + c.delete, 0)).toBe(1)
    await act(async () => done({ data: null, error: null }))
    expect(heart).toHaveAttribute('aria-pressed', 'true')
  })

  it('收藏 id 載入失敗：顯示錯誤、愛心停用；重試成功後啟用且狀態正確', async () => {
    let fail = true
    setup({ songs: () => ({ data: [A], error: null }), favIds: ['a'], favIdsFail: () => fail })
    renderPage('library')
    expect(await screen.findByText('無法載入收藏狀態')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeInTheDocument()
    const heart = await screen.findByRole('button', { name: /收藏 晴天/ })
    expect(heart).toBeDisabled()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: '重試' }))
    await waitFor(() => expect(heart).toBeEnabled())
    expect(heart).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByText('無法載入收藏狀態')).not.toBeInTheDocument()
  })

  it('載入完成前愛心停用', async () => {
    let release: (r: Result) => void = () => {}
    setup({ songs: () => ({ data: [A], error: null }) })
    const orig = supabase.from.getMockImplementation()!
    supabase.from.mockImplementation((t: string) => {
      const c = orig(t) as { then: (...a: unknown[]) => unknown; select: (s: string) => unknown }
      if (t === 'favorites') {
        const then = c.then
        c.then = (res, rej) => new Promise<Result>((r) => (release = r)).then(() => then(res, rej) as never)
      }
      return c
    })
    renderPage('library')
    const heart = await screen.findByRole('button', { name: /收藏 晴天/ })
    expect(heart).toBeDisabled()
    await act(async () => release({ data: null, error: null }))
    await waitFor(() => expect(heart).toBeEnabled())
  })

  it('封面載入失敗退回音樂圖示', async () => {
    setup({ songs: () => ({ data: [A], error: null }) })
    renderPage('library')
    const link = await screen.findByRole('link', { name: /晴天/ })
    const img = link.querySelector('img')!
    await act(async () => img.dispatchEvent(new Event('error')))
    expect(link.querySelector('img')).toBeNull()
    expect(link.querySelector('.cover-empty')).not.toBeNull()
  })

  it('卸載後清掉防抖計時器，不再查詢也不報錯', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const calls = setup({})
    const err = vi.spyOn(console, 'error').mockImplementation(() => {})
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    const { unmount } = renderPage('library')
    await act(() => vi.advanceTimersByTimeAsync(10))
    const before = calls.filter((c) => c.table === 'songs').length
    await user.type(screen.getByRole('searchbox'), '晴')
    unmount()
    await act(() => vi.advanceTimersByTimeAsync(500))
    expect(calls.filter((c) => c.table === 'songs').length).toBe(before)
    expect(err).not.toHaveBeenCalled()
    err.mockRestore()
  })

  it('查詢進行中卸載，回應晚到不報錯', async () => {
    let resolve: (r: Result) => void = () => {}
    setup({ songs: () => new Promise<Result>((r) => (resolve = r)) })
    const err = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { unmount } = renderPage('library')
    await waitFor(() => expect(resolve).not.toBe(undefined))
    unmount()
    await act(async () => resolve({ data: [A], error: null }))
    expect(err).not.toHaveBeenCalled()
    err.mockRestore()
  })

  it('成功時維持已收藏，並送出 insert', async () => {
    const calls = setup({ songs: () => ({ data: [A], error: null }) })
    renderPage('library')
    const heart = await screen.findByRole('button', { name: /收藏 晴天/ })
    await waitFor(() => expect(heart).toBeEnabled())
    await userEvent.click(heart)
    expect(heart).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(calls.some((c) => c.insert.length > 0)).toBe(true))
    expect(heart).toHaveAttribute('aria-pressed', 'true')
  })

  it('已收藏的歌初始 aria-pressed=true（收藏 id 只查一次）', async () => {
    const calls = setup({ songs: () => ({ data: [A], error: null }), favIds: ['a'] })
    renderPage('library')
    const heart = await screen.findByRole('button', { name: /晴天/, pressed: true })
    expect(heart).toBeInTheDocument()
    expect(calls.filter((c) => c.table === 'favorites').length).toBe(1)
  })
})

describe('Favorites 頁', () => {
  const rows = [
    { created_at: 't2', songs: A },
    { created_at: 't1', songs: B },
  ]

  it('取消收藏立刻移除該列；失敗時還原並提示', async () => {
    setup({ favIds: ['a', 'b'], favRows: rows, mutate: { data: null, error: { message: 'x' } } })
    renderPage('favorites')
    const heart = await screen.findByRole('button', { name: /晴天/ })
    await waitFor(() => expect(heart).toBeEnabled())
    await userEvent.click(heart)
    expect(await screen.findByText('收藏失敗，請再試一次')).toBeInTheDocument()
    expect(screen.getByText('晴天')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /晴天/ })).toHaveAttribute('aria-pressed', 'true')
  })

  it('取消收藏成功後該列消失', async () => {
    const calls = setup({ favIds: ['a', 'b'], favRows: rows })
    renderPage('favorites')
    const h = await screen.findByRole('button', { name: /晴天/ })
    await waitFor(() => expect(h).toBeEnabled())
    await userEvent.click(h)
    await waitFor(() => expect(screen.queryByText('晴天')).not.toBeInTheDocument())
    expect(screen.getByText('稻香')).toBeInTheDocument()
    expect(calls.some((c) => c.delete > 0)).toBe(true)
  })

  it('收藏 id 載入失敗：列照常顯示、愛心停用且不顯示為已收藏', async () => {
    setup({ favIds: ['a'], favRows: rows, favIdsFail: () => true })
    renderPage('favorites')
    const heart = await screen.findByRole('button', { name: /晴天/ })
    expect(heart).toBeDisabled()
    expect(heart).toHaveAttribute('aria-pressed', 'false')
    expect(await screen.findByText('無法載入收藏狀態')).toBeInTheDocument()
  })

  it('沒有收藏時說明如何加入', async () => {
    setup({ favIds: [], favRows: [] })
    renderPage('favorites')
    expect(await screen.findByText(/還沒有收藏/)).toBeInTheDocument()
    expect(screen.getByText(/愛心/)).toBeInTheDocument()
  })
})
