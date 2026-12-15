import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import '@testing-library/jest-dom/vitest'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const admin = vi.hoisted(() => ({
  requestJob: vi.fn(),
  updateSongMeta: vi.fn(),
  listReports: vi.fn(),
  resolveReport: vi.fn(),
  listInvites: vi.fn(),
  addInvite: vi.fn(),
  removeInvite: vi.fn(),
  storageUsage: vi.fn(),
  getSongState: vi.fn(),
}))
const songs = vi.hoisted(() => ({ searchSongs: vi.fn() }))
vi.mock('../lib/admin', () => admin)
vi.mock('../lib/songs', () => songs)

const { default: Admin } = await import('./Admin')

const SONG = { id: 's1', title: '舊歌名', artist: '歌手', youtube_id: 'dQw4w9WgXcQ' }
const MB = 1024 * 1024

function renderAdmin() {
  return render(
    <MemoryRouter>
      <Admin />
    </MemoryRouter>,
  )
}

async function openTab(name: string) {
  await userEvent.click(screen.getByRole('tab', { name }))
}

async function pickSong() {
  await openTab('歌曲修正')
  await userEvent.type(screen.getByLabelText('搜尋歌曲'), '舊')
  await userEvent.click(await screen.findByRole('button', { name: /舊歌名/ }))
  await screen.findByLabelText('歌名')
}

beforeEach(() => {
  vi.clearAllMocks()
  admin.listReports.mockResolvedValue([])
  admin.listInvites.mockResolvedValue([])
  admin.storageUsage.mockResolvedValue(10 * MB)
  admin.requestJob.mockResolvedValue(undefined)
  admin.updateSongMeta.mockResolvedValue(undefined)
  admin.getSongState.mockResolvedValue({ status: 'done', error: null, yt_offset: 0, activeJob: null })
  songs.searchSongs.mockResolvedValue([SONG])
})

describe('回報', () => {
  const report = { id: 5, song_id: 's1', type: 'chords', note: '第二段和弦錯了', status: 'open', created_at: '2026-12-16T01:00:00Z', title: '歌一' }

  it('顯示類型文字、說明與歌曲連結', async () => {
    admin.listReports.mockResolvedValue([report])
    renderAdmin()
    expect(await screen.findByText('和弦錯')).toBeInTheDocument()
    expect(screen.getByText('第二段和弦錯了')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '歌一' })).toHaveAttribute('href', '/s/s1')
  })

  it('標記已處理後該列消失', async () => {
    admin.listReports.mockResolvedValue([report])
    admin.resolveReport.mockResolvedValue(undefined)
    renderAdmin()
    await userEvent.click(await screen.findByRole('button', { name: /標記已處理/ }))
    expect(admin.resolveReport).toHaveBeenCalledWith(5)
    await waitFor(() => expect(screen.queryByText('第二段和弦錯了')).not.toBeInTheDocument())
  })

  it('標記失敗顯示錯誤並保留該列', async () => {
    admin.listReports.mockResolvedValue([report])
    admin.resolveReport.mockRejectedValue(new Error('更新失敗'))
    renderAdmin()
    await userEvent.click(await screen.findByRole('button', { name: /標記已處理/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('更新失敗')
    expect(screen.getByText('第二段和弦錯了')).toBeInTheDocument()
  })

  it('空清單與載入失敗各有提示', async () => {
    renderAdmin()
    expect(await screen.findByText('沒有待處理的回報')).toBeInTheDocument()
  })

  it('載入失敗可重試', async () => {
    admin.listReports.mockRejectedValueOnce(new Error('x'))
    renderAdmin()
    expect(await screen.findByRole('alert')).toHaveTextContent('載入失敗')
    await userEvent.click(screen.getByRole('button', { name: '重試' }))
    expect(await screen.findByText('沒有待處理的回報')).toBeInTheDocument()
  })
})

describe('歌曲修正', () => {
  it('改歌名後出現「重新找歌詞」，按下送出 realign', async () => {
    renderAdmin()
    await pickSong()
    expect(screen.queryByRole('button', { name: '重新找歌詞' })).not.toBeInTheDocument()
    const title = screen.getByLabelText('歌名')
    await userEvent.clear(title)
    await userEvent.type(title, '新歌名')
    await userEvent.click(screen.getByRole('button', { name: '儲存歌名和歌手' }))
    expect(admin.updateSongMeta).toHaveBeenCalledWith('s1', { title: '新歌名' })
    await userEvent.click(await screen.findByRole('button', { name: '重新找歌詞' }))
    expect(admin.requestJob).toHaveBeenCalledWith('s1', 'realign', { lyrics: '', model_size: 'medium' })
  })

  it('重新辨識和弦送出所選方法與投票', async () => {
    renderAdmin()
    await pickSong()
    await userEvent.selectOptions(screen.getByLabelText('辨識方法'), 'template')
    await userEvent.click(screen.getByLabelText('重複段落投票'))
    await userEvent.click(screen.getByRole('button', { name: '重新辨識和弦' }))
    expect(admin.requestJob).toHaveBeenCalledWith('s1', 'rechord', { method: 'template', use_vote: true })
    expect(await screen.findByText('已加入排隊')).toBeInTheDocument()
  })

  it('修正歌詞並重新對齊', async () => {
    renderAdmin()
    await pickSong()
    await userEvent.type(screen.getByLabelText('歌詞'), '第一行')
    await userEvent.selectOptions(screen.getByLabelText('對齊模型'), 'small')
    await userEvent.click(screen.getByRole('button', { name: '重新對齊' }))
    expect(admin.requestJob).toHaveBeenCalledWith('s1', 'realign', { lyrics: '第一行', model_size: 'small' })
  })

  it('送出期間按鈕停用，失敗顯示錯誤文字', async () => {
    let reject: (e: Error) => void = () => {}
    admin.requestJob.mockReturnValue(new Promise((_, r) => (reject = r)))
    renderAdmin()
    await pickSong()
    const btn = screen.getByRole('button', { name: '重新辨識和弦' })
    await userEvent.click(btn)
    expect(btn).toBeDisabled()
    reject(new Error('這首歌已經有工作在排隊或處理中'))
    expect(await screen.findByText('這首歌已經有工作在排隊或處理中')).toBeInTheDocument()
    expect(btn).toBeEnabled()
  })

  it('YouTube 連結解析成 ID 並存偏移秒數', async () => {
    renderAdmin()
    await pickSong()
    const url = screen.getByLabelText('YouTube 連結')
    await userEvent.clear(url)
    await userEvent.type(url, 'https://youtu.be/abcdefghijk?t=3')
    const off = screen.getByLabelText('偏移（秒）')
    await userEvent.clear(off)
    await userEvent.type(off, '1.5')
    await userEvent.click(screen.getByRole('button', { name: '儲存影片設定' }))
    expect(admin.updateSongMeta).toHaveBeenCalledWith('s1', { youtube_id: 'abcdefghijk', yt_offset: 1.5 })
  })

  it('連結無法解析時不呼叫後端', async () => {
    renderAdmin()
    await pickSong()
    const url = screen.getByLabelText('YouTube 連結')
    await userEvent.clear(url)
    await userEvent.type(url, 'hello')
    await userEvent.click(screen.getByRole('button', { name: '儲存影片設定' }))
    expect(await screen.findByText('這不是 YouTube 影片連結')).toBeInTheDocument()
    expect(admin.updateSongMeta).not.toHaveBeenCalled()
  })

  it('顯示歌曲目前狀態與進行中的工作', async () => {
    admin.getSongState.mockResolvedValue({ status: 'done', error: null, yt_offset: 0, activeJob: { kind: 'rechord', status: 'processing' } })
    renderAdmin()
    await pickSong()
    expect(await screen.findByText(/重新辨識和弦.*處理中/)).toBeInTheDocument()
  })
})

describe('邀請名單', () => {
  it('新增與移除', async () => {
    admin.listInvites.mockResolvedValue([{ email: 'a@b.co', invited_at: 't' }])
    admin.addInvite.mockResolvedValue(undefined)
    admin.removeInvite.mockResolvedValue(undefined)
    renderAdmin()
    await openTab('邀請名單')
    expect(await screen.findByText('a@b.co')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Email'), ' New@X.com ')
    await userEvent.click(screen.getByRole('button', { name: '加入名單' }))
    expect(admin.addInvite).toHaveBeenCalledWith('New@X.com')
    await userEvent.click(screen.getByRole('button', { name: '移除 a@b.co' }))
    expect(admin.removeInvite).toHaveBeenCalledWith('a@b.co')
  })

  it('重複時顯示友善訊息', async () => {
    admin.addInvite.mockRejectedValue(new Error('這個 Email 已經在名單內'))
    renderAdmin()
    await openTab('邀請名單')
    await userEvent.type(await screen.findByLabelText('Email'), 'a@b.co')
    await userEvent.click(screen.getByRole('button', { name: '加入名單' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('這個 Email 已經在名單內')
  })
})

describe('用量', () => {
  it('正常用量顯示「已用 X MB / 1024 MB」', async () => {
    admin.storageUsage.mockResolvedValue(100 * MB)
    renderAdmin()
    await openTab('用量')
    expect(await screen.findByText('已用 100 MB / 1024 MB')).toBeInTheDocument()
    expect(screen.queryByText(/接近上限/)).not.toBeInTheDocument()
  })

  it('850MB 顯示警告文字', async () => {
    admin.storageUsage.mockResolvedValue(850 * MB)
    renderAdmin()
    await openTab('用量')
    const panel = await screen.findByRole('tabpanel')
    expect(within(panel).getByText('已用 850 MB / 1024 MB')).toBeInTheDocument()
    expect(within(panel).getByText(/接近上限/)).toBeInTheDocument()
  })
})
