import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { sampleSheet } from '../test/sheetFixture'
import { setWho, supabase } from '../test/supabaseMock'
import type { SheetData } from '../lib/sheetBridge'

vi.mock('../lib/supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))
const cache = vi.hoisted(() => ({ getRecent: vi.fn(), putRecent: vi.fn(), dropRecent: vi.fn() }))
vi.mock('../lib/cache', () => cache)
vi.mock('../lib/auth', () => ({ useSession: () => ({ session: { user: { id: 'u1' } }, profile: null, loading: false }) }))

const { default: Sheet } = await import('./Sheet')

type Row = {
  sheet: SheetData | null
  audio_path: string | null
  yt_offset: number
  youtube_id: string | null
  title: string
  artist: string
  status?: string
  error?: string | null
}
const createSignedUrl = vi.fn()
let selectCols = ''

function mockSong(result: { data: Row | null; error: unknown } | Promise<{ data: Row | null; error: unknown }>) {
  supabase.from.mockImplementation(() => {
    const chain: Record<string, unknown> = {}
    chain.select = vi.fn((c: string) => ((selectCols = c), chain))
    chain.eq = vi.fn(() => chain)
    chain.maybeSingle = vi.fn(() => Promise.resolve(result))
    return chain
  })
}

const ROW: Row = {
  sheet: sampleSheet({ youtube: { id: 'old', offset: 9 } }),
  audio_path: 'F001.m4a',
  yt_offset: 2.5,
  youtube_id: 'newid',
  title: '測試之歌',
  artist: '測試歌手',
}

function renderSheet() {
  return render(
    <MemoryRouter initialEntries={['/s/F001']}>
      <Routes>
        <Route path="/s/:songId" element={<Sheet />} />
        <Route path="/" element={<p>曲庫頁</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

/** 模擬 iframe 回傳 genpu:ready，並收集 iframe 收到的訊息。 */
function frameOf(): { frame: HTMLIFrameElement; got: unknown[] } {
  const frame = document.querySelector('iframe') as HTMLIFrameElement
  const got: unknown[] = []
  vi.spyOn(frame.contentWindow!, 'postMessage').mockImplementation((m: unknown) => void got.push(m))
  return { frame, got }
}
function sendFromFrame(frame: HTMLIFrameElement, type: string) {
  window.dispatchEvent(new MessageEvent('message', { data: { type }, origin: location.origin, source: frame.contentWindow }))
}

beforeEach(() => {
  vi.clearAllMocks()
  setWho('user')
  cache.getRecent.mockResolvedValue(null)
  cache.putRecent.mockResolvedValue(undefined)
  createSignedUrl.mockResolvedValue({ data: { signedUrl: 'https://signed/1' }, error: null })
  ;(supabase as unknown as { storage: unknown }).storage = { from: vi.fn(() => ({ createSignedUrl })) }
})
afterEach(() => vi.restoreAllMocks())

describe('譜面頁', () => {
  it('先掛好監聽再載入 iframe；收到 ready 後送 genpu:load（DB 的 YouTube 設定覆寫 sheet.youtube）', async () => {
    mockSong({ data: ROW, error: null })
    renderSheet()
    const { frame, got } = frameOf()
    expect(frame.getAttribute('src')).toBe('/sheet.html')
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    expect(selectCols).toContain('sheet')
    expect(selectCols).toContain('audio_path')
    act(() => sendFromFrame(frame, 'genpu:ready'))
    await waitFor(() => expect(got).toHaveLength(1))
    const load = got[0] as { type: string; song: SheetData; audioUrl: string }
    expect(load.type).toBe('genpu:load')
    expect(load.song.youtube).toEqual({ id: 'newid', offset: 2.5 })
    expect(load.audioUrl).toBe('https://signed/1')
    expect(createSignedUrl).toHaveBeenCalledWith('F001.m4a', 3600)
    // 快取只放樂譜資料，沒有網址
    const cached = cache.putRecent.mock.calls[0][0] as SheetData
    expect(JSON.stringify(cached)).not.toContain('signed')
    expect(cached.youtube).toEqual({ id: 'newid', offset: 2.5 })
    expect(screen.getByRole('heading', { name: '測試之歌' })).toBeInTheDocument()
  })

  it('別的視窗送來的 ready 不理', async () => {
    mockSong({ data: ROW, error: null })
    renderSheet()
    const { got } = frameOf()
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    act(() => {
      window.dispatchEvent(new MessageEvent('message', { data: { type: 'genpu:ready' }, origin: location.origin, source: window }))
      window.dispatchEvent(new MessageEvent('message', { data: { type: 'genpu:ready' }, origin: 'https://evil.example' }))
    })
    await new Promise((r) => setTimeout(r, 20))
    expect(got).toHaveLength(0)
  })

  it('沒有 audio_path 時不要臨時網址，audioUrl 為 null', async () => {
    mockSong({ data: { ...ROW, audio_path: null, youtube_id: null }, error: null })
    renderSheet()
    const { frame, got } = frameOf()
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    act(() => sendFromFrame(frame, 'genpu:ready'))
    await waitFor(() => expect(got).toHaveLength(1))
    expect(got[0]).toMatchObject({ type: 'genpu:load', audioUrl: null, song: { youtube: null } })
    expect(createSignedUrl).not.toHaveBeenCalled()
  })

  it('先顯示快取；資料庫失敗時留著快取並提示離線', async () => {
    cache.getRecent.mockResolvedValue(sampleSheet())
    mockSong({ data: null, error: { message: 'Failed to fetch' } })
    renderSheet()
    const { frame, got } = frameOf()
    act(() => sendFromFrame(frame, 'genpu:ready'))
    await waitFor(() => expect(got).toHaveLength(1))
    expect(got[0]).toMatchObject({ type: 'genpu:load', audioUrl: null })
    expect(await screen.findByText(/顯示上次看過的版本/)).toBeInTheDocument()
  })

  it('播放錯誤 → 重新取得網址並送 genpu:audio', async () => {
    mockSong({ data: ROW, error: null })
    renderSheet()
    const { frame, got } = frameOf()
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    act(() => sendFromFrame(frame, 'genpu:ready'))
    await waitFor(() => expect(got).toHaveLength(1))
    createSignedUrl.mockResolvedValue({ data: { signedUrl: 'https://signed/2' }, error: null })
    act(() => sendFromFrame(frame, 'genpu:audio-error'))
    await waitFor(() => expect(got).toContainEqual({ type: 'genpu:audio', audioUrl: 'https://signed/2' }))
  })

  it('找不到歌', async () => {
    mockSong({ data: null, error: null })
    renderSheet()
    expect(await screen.findByText('找不到這首歌')).toBeInTheDocument()
    expect(cache.dropRecent).toHaveBeenCalledWith('F001')
  })

  it('sheet.song_id 與網址的 id 不同（搬移來的舊編號）：快取仍以網址的 id 存', async () => {
    mockSong({ data: { ...ROW, sheet: sampleSheet({ song_id: 'S001' }) }, error: null })
    renderSheet()
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    const cached = cache.putRecent.mock.calls[0][0] as SheetData
    expect(cached.song_id).toBe('F001')
    expect(cache.getRecent).toHaveBeenCalledWith('F001')
  })

  it('轉譜失敗且沒有樂譜：顯示失敗訊息，不是還在轉譜', async () => {
    mockSong({ data: { ...ROW, sheet: null, status: 'failed', error: '影片超過 10 分鐘，請換一個版本' }, error: null })
    renderSheet()
    expect(await screen.findByText(/轉譜失敗/)).toBeInTheDocument()
    expect(screen.getByText(/影片超過 10 分鐘/)).toBeInTheDocument()
    expect(screen.queryByText(/還在轉譜/)).not.toBeInTheDocument()
    expect(selectCols).toContain('status')
    expect(selectCols).toContain('error')
  })

  it('還在轉譜', async () => {
    mockSong({ data: { ...ROW, sheet: null }, error: null })
    renderSheet()
    expect(await screen.findByText(/還在轉譜/)).toBeInTheDocument()
  })

  it('載入失敗可以重試', async () => {
    mockSong({ data: null, error: { message: 'boom' } })
    renderSheet()
    const retry = await screen.findByRole('button', { name: '再試一次' })
    mockSong({ data: ROW, error: null })
    await userEvent.click(retry)
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
  })

  it('回報問題打開對話框；返回鍵回曲庫', async () => {
    mockSong({ data: ROW, error: null })
    renderSheet()
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    await userEvent.click(screen.getByRole('button', { name: '回報問題' }))
    expect(screen.getByRole('dialog', { name: '回報問題' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    await userEvent.click(screen.getByRole('button', { name: '返回' }))
    expect(await screen.findByText('曲庫頁')).toBeInTheDocument()
  })

  it('下載離線版：用 /sheet.html 當模板，內容不含音檔網址', async () => {
    mockSong({ data: ROW, error: null })
    const template = '<title>跟譜</title><audio id="player" preload="auto" src=""></audio><script>\nlet SONG = null;\n</script>'
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(template))
    let saved = ''
    const blobs: Blob[] = []
    URL.createObjectURL = vi.fn((b: Blob) => (blobs.push(b), 'blob:x'))
    URL.revokeObjectURL = vi.fn()
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved = this.download
    })
    renderSheet()
    await waitFor(() => expect(cache.putRecent).toHaveBeenCalled())
    await userEvent.click(screen.getByRole('button', { name: '下載離線版' }))
    await waitFor(() => expect(click).toHaveBeenCalled())
    expect(fetchMock).toHaveBeenCalledWith('/sheet.html')
    expect(saved).toBe('測試之歌 - 測試歌手.html')
    const html = await blobs[0].text()
    expect(html).toContain('let SONG = {')
    expect(html).not.toContain('signed')
    expect(html).not.toContain('.m4a')
  })

  it('登出', async () => {
    mockSong({ data: ROW, error: null })
    renderSheet()
    await userEvent.click(screen.getByRole('button', { name: '登出' }))
    expect(supabase.auth.signOut).toHaveBeenCalled()
  })
})
