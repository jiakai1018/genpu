import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import '@testing-library/jest-dom/vitest'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { setWho, supabase } from '../test/supabaseMock'
import AddSong from './AddSong'

vi.mock('../lib/supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

const ID = 'dQw4w9WgXcQ'
const URL = `https://youtu.be/${ID}`

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>
}

let rows: unknown[] = []
let channelHandler: () => void = () => {}

function setupBackend() {
  const chain: Record<string, unknown> = {}
  for (const m of ['select', 'eq', 'order', 'limit']) chain[m] = vi.fn(() => chain)
  chain.then = (res: (v: unknown) => unknown, rej: (e: unknown) => unknown) =>
    Promise.resolve({ data: rows, error: null }).then(res, rej)
  supabase.from.mockImplementation(() => chain)
  const ch: Record<string, unknown> = {}
  ch.on = vi.fn((_t: string, _f: unknown, cb: () => void) => ((channelHandler = cb), ch))
  ch.subscribe = vi.fn(() => ch)
  supabase.channel.mockReturnValue(ch)
}

const job = (id: string, status: string, extra = {}) => ({
  id, song_id: 's' + id, kind: 'new', status, progress: null, error: null, created_at: 't',
  songs: { title: '歌' + id, artist: '', youtube_id: ID }, ...extra,
})

function renderPage(path = '/add') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AddSong />
      <Where />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  setWho('user')
  rows = []
  setupBackend()
  Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
})

describe('AddSong 預填', () => {
  it('?text=看這個 網址 → 欄位含該網址', async () => {
    renderPage(`/add?text=${encodeURIComponent('看這個 ' + URL)}`)
    expect(await screen.findByLabelText('YouTube 連結')).toHaveValue(URL)
  })

  it('中文緊貼網址的分享文字：填入乾淨網址', async () => {
    renderPage(`/add?text=${encodeURIComponent(`看這個${URL}?t=30，好聽`)}`)
    expect(await screen.findByLabelText('YouTube 連結')).toHaveValue(`${URL}?t=30`)
  })

  it('?url= 優先；url 無效時退而取 text', async () => {
    renderPage(`/add?url=${encodeURIComponent('https://example.com')}&text=${encodeURIComponent(URL)}`)
    expect(await screen.findByLabelText('YouTube 連結')).toHaveValue(URL)
  })

  it('選填欄位有永遠可見的標籤與提示', () => {
    renderPage()
    expect(screen.getByLabelText(/歌名/)).toBeInTheDocument()
    expect(screen.getByLabelText(/歌手/)).toBeInTheDocument()
    expect(screen.getByText(/歌詞/)).toBeInTheDocument()
  })
})

describe('AddSong 送出', () => {
  it('無效網址：不呼叫 RPC、錯誤在欄位下方、輸入保留', async () => {
    renderPage()
    const input = screen.getByLabelText('YouTube 連結')
    await userEvent.type(input, 'https://example.com/x')
    await userEvent.click(screen.getByRole('button', { name: '新增' }))
    expect(supabase.rpc).not.toHaveBeenCalled()
    const err = await screen.findByText('這不是 YouTube 影片連結')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input.getAttribute('aria-describedby')).toContain(err.id)
    expect(input).toHaveValue('https://example.com/x')
  })

  it('失焦時就檢查格式', async () => {
    renderPage()
    await userEvent.type(screen.getByLabelText('YouTube 連結'), 'abc')
    await userEvent.tab()
    expect(await screen.findByText('這不是 YouTube 影片連結')).toBeInTheDocument()
  })

  it('exists → 導向 /s/<id>', async () => {
    supabase.rpc.mockResolvedValue({ data: { result: 'exists', song_id: 'abc' }, error: null })
    renderPage()
    await userEvent.type(screen.getByLabelText('YouTube 連結'), URL)
    await userEvent.click(screen.getByRole('button', { name: '新增' }))
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/s/abc'))
  })

  it('queued → 表單清空、顯示成功訊息、清單出現新工作', async () => {
    supabase.rpc.mockImplementation(async () => {
      rows = [job('1', 'queued')]
      return { data: { result: 'queued', song_id: 's1' }, error: null }
    })
    renderPage()
    const input = screen.getByLabelText('YouTube 連結')
    await userEvent.type(input, URL)
    await userEvent.type(screen.getByLabelText(/歌名/), '晴天')
    await userEvent.click(screen.getByRole('button', { name: '新增' }))
    expect(await screen.findByText('歌1')).toBeInTheDocument()
    expect(screen.getByText('排隊中')).toBeInTheDocument()
    expect(input).toHaveValue('')
    expect(screen.getByLabelText(/歌名/)).toHaveValue('')
    expect(screen.getByText(/已加入排隊/)).toBeInTheDocument()
    expect(supabase.rpc).toHaveBeenCalledWith('submit_song', { p_youtube_id: ID, p_title: '晴天', p_artist: null })
  })

  it('額度錯誤顯示在欄位下方並保留輸入', async () => {
    supabase.rpc.mockResolvedValue({ data: null, error: { message: 'daily_limit' } })
    renderPage()
    const input = screen.getByLabelText('YouTube 連結')
    await userEvent.type(input, URL)
    await userEvent.click(screen.getByRole('button', { name: '新增' }))
    expect(await screen.findByText('今天已經新增 5 首了，明天（台灣時間 0 點後）再來')).toBeInTheDocument()
    expect(input).toHaveValue(URL)
  })

  it('送出中停用並標示 aria-busy，連點只送一次', async () => {
    let done: (v: unknown) => void = () => {}
    supabase.rpc.mockImplementation(() => new Promise((r) => (done = r)))
    renderPage()
    await userEvent.type(screen.getByLabelText('YouTube 連結'), URL)
    const btn = screen.getByRole('button', { name: '新增' })
    await userEvent.click(btn)
    await userEvent.click(btn)
    expect(supabase.rpc).toHaveBeenCalledTimes(1)
    expect(btn).toBeDisabled()
    expect(btn).toHaveAttribute('aria-busy', 'true')
    await act(async () => done({ data: null, error: { message: 'x' } }))
    await waitFor(() => expect(btn).toBeEnabled())
  })
})

describe('AddSong 狀態清單', () => {
  it('包在 aria-live=polite 的區塊；failed 顯示 error 與重試，重試用同一個 YouTube ID', async () => {
    rows = [job('1', 'failed', { error: '影片太長' })]
    supabase.rpc.mockResolvedValue({ data: { result: 'requeued', song_id: 's1' }, error: null })
    renderPage()
    expect(await screen.findByText('影片太長')).toBeInTheDocument()
    expect(screen.getByText('影片太長').closest('[aria-live="polite"]')).not.toBeNull()
    await userEvent.click(screen.getByRole('button', { name: '重試' }))
    expect(supabase.rpc).toHaveBeenCalledWith('submit_song', { p_youtube_id: ID, p_title: null, p_artist: null })
  })

  it.each([
    ['pending_limit', '你已經有 3 首在排隊，等其中一首完成再送'],
    ['daily_limit', '今天已經新增 5 首了，明天（台灣時間 0 點後）再來'],
    ['boom', '送出失敗，請再試一次'],
  ])('重試失敗（%s）：訊息顯示在該列並連到重試按鈕', async (code, message) => {
    rows = [job('1', 'failed', { error: 'x' })]
    supabase.rpc.mockResolvedValue({ data: null, error: { message: code } })
    renderPage()
    const btn = await screen.findByRole('button', { name: '重試' })
    await userEvent.click(btn)
    const msg = await screen.findByText(message)
    expect(msg.closest('li')).toBe(btn.closest('li'))
    expect(btn.getAttribute('aria-describedby')).toBe(msg.id)
  })

  it('重試後舊的失敗列不再出現：同一首歌只有一列、沒有重試按鈕', async () => {
    rows = [
      job('2', 'queued', { song_id: 's1' }),
      job('1', 'failed', { song_id: 's1', error: '舊錯誤' }),
    ]
    renderPage()
    expect(await screen.findByText('排隊中')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: '重試' })).toBeNull()
    expect(screen.queryByText('舊錯誤')).toBeNull()
  })

  it('最新一筆是失敗時仍有重試按鈕，且只有一列', async () => {
    rows = [
      job('2', 'failed', { song_id: 's1', error: '新錯誤' }),
      job('1', 'failed', { song_id: 's1', error: '舊錯誤' }),
    ]
    supabase.rpc.mockResolvedValue({ data: { result: 'requeued', song_id: 's1' }, error: null })
    renderPage()
    expect(await screen.findByText('新錯誤')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: '重試' }))
    expect(supabase.rpc).toHaveBeenCalledWith('submit_song', { p_youtube_id: ID, p_title: null, p_artist: null })
  })

  it('Realtime 事件會更新清單', async () => {
    rows = [job('1', 'queued')]
    renderPage()
    expect(await screen.findByText('排隊中')).toBeInTheDocument()
    rows = [job('1', 'done')]
    await act(async () => channelHandler())
    expect(await screen.findByText('已完成')).toBeInTheDocument()
  })

  it('已完成的歌可以點進譜面', async () => {
    rows = [job('1', 'done')]
    renderPage()
    expect(await screen.findByRole('link', { name: /歌1/ })).toHaveAttribute('href', '/s/s1')
  })

  it('卸載時移除 Realtime 頻道', async () => {
    const { unmount } = renderPage()
    await waitFor(() => expect(supabase.channel).toHaveBeenCalled())
    unmount()
    expect(supabase.removeChannel).toHaveBeenCalled()
  })
})

describe('AddSong 剪貼簿', () => {
  it('不支援 readText 或欄位已有值時不顯示按鈕', async () => {
    renderPage()
    expect(screen.queryByRole('button', { name: /貼上剪貼簿/ })).toBeNull()
    Object.defineProperty(navigator, 'clipboard', { value: { readText: vi.fn() }, configurable: true })
    renderPage(`/add?url=${encodeURIComponent(URL)}`)
    expect(screen.queryByRole('button', { name: /貼上剪貼簿/ })).toBeNull()
  })

  it('載入時不讀剪貼簿；按下才讀並填入', async () => {
    const readText = vi.fn().mockResolvedValue(`來看 ${URL}`)
    Object.defineProperty(navigator, 'clipboard', { value: { readText }, configurable: true })
    renderPage()
    const btn = await screen.findByRole('button', { name: /貼上剪貼簿/ })
    expect(readText).not.toHaveBeenCalled()
    await userEvent.click(btn)
    expect(readText).toHaveBeenCalledTimes(1)
    expect(screen.getByLabelText('YouTube 連結')).toHaveValue(URL)
  })

  it('剪貼簿內容不是 YouTube 連結：提示且不填入', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: { readText: vi.fn().mockResolvedValue('hello') }, configurable: true })
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: /貼上剪貼簿/ }))
    expect(await screen.findByText('剪貼簿裡沒有 YouTube 連結')).toBeInTheDocument()
    expect(screen.getByLabelText('YouTube 連結')).toHaveValue('')
  })

  it('拒絕權限：欄位下方說明、可手動貼上', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: { readText: vi.fn().mockRejectedValue(new Error('denied')) }, configurable: true })
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: /貼上剪貼簿/ }))
    expect(await screen.findByText(/無法讀取剪貼簿/)).toBeInTheDocument()
    expect(screen.getByLabelText('YouTube 連結')).toBeEnabled()
  })
})
