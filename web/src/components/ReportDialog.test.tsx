import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import '@testing-library/jest-dom/vitest'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { supabase } from '../test/supabaseMock'
import ReportDialog from './ReportDialog'

vi.mock('../lib/supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

const insert = vi.fn()

function Harness() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>回報問題</button>
      <button type="button">別的按鈕</button>
      {open && <ReportDialog songId="song-1" userId="u1" onClose={() => setOpen(false)} />}
    </>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  insert.mockResolvedValue({ error: null })
  supabase.from.mockReturnValue({ insert })
})

async function openDialog() {
  const user = userEvent.setup()
  render(<Harness />)
  await user.click(screen.getByRole('button', { name: '回報問題' }))
  return user
}

describe('ReportDialog', () => {
  it('四種類型單選＋選填說明，送出寫入 reports 並顯示感謝', async () => {
    const user = await openDialog()
    const dialog = screen.getByRole('dialog', { name: '回報問題' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    const radios = screen.getAllByRole('radio')
    expect(radios.map((r) => r.closest('label')?.textContent)).toEqual(['對時不準', '和弦錯', '歌詞錯', '其他'])
    await user.click(screen.getByRole('radio', { name: '和弦錯' }))
    await user.type(screen.getByLabelText('說明（選填）'), '副歌第二句')
    await user.click(screen.getByRole('button', { name: '送出' }))
    await screen.findByText('謝謝，已通知管理者')
    expect(supabase.from).toHaveBeenCalledWith('reports')
    expect(insert).toHaveBeenCalledWith({ song_id: 'song-1', user_id: 'u1', type: 'chords', note: '副歌第二句' })
  })

  it('沒選類型時提示在欄位旁，不送出', async () => {
    const user = await openDialog()
    await user.click(screen.getByRole('button', { name: '送出' }))
    expect(screen.getByText('請選擇問題類型')).toBeInTheDocument()
    expect(insert).not.toHaveBeenCalled()
  })

  it('說明空白時 note 送 null', async () => {
    const user = await openDialog()
    await user.click(screen.getByRole('radio', { name: '其他' }))
    await user.click(screen.getByRole('button', { name: '送出' }))
    await screen.findByText('謝謝，已通知管理者')
    expect(insert).toHaveBeenCalledWith({ song_id: 'song-1', user_id: 'u1', type: 'other', note: null })
  })

  it('送出失敗時保留已輸入的內容並顯示錯誤', async () => {
    insert.mockResolvedValueOnce({ error: { message: 'rls' } })
    const user = await openDialog()
    await user.click(screen.getByRole('radio', { name: '歌詞錯' }))
    await user.type(screen.getByLabelText('說明（選填）'), '第一句錯字')
    await user.click(screen.getByRole('button', { name: '送出' }))
    expect(await screen.findByText('送出失敗，請再試一次')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: '歌詞錯' })).toBeChecked()
    expect(screen.getByLabelText('說明（選填）')).toHaveValue('第一句錯字')
  })

  it('Escape 關閉並把焦點還給開啟的按鈕', async () => {
    const user = await openDialog()
    expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement)
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByRole('button', { name: '回報問題' })).toHaveFocus()
  })

  it('Tab 不會跑出對話框', async () => {
    const user = await openDialog()
    const dialog = screen.getByRole('dialog')
    for (let i = 0; i < 12; i++) {
      await user.tab()
      expect(dialog).toContainElement(document.activeElement as HTMLElement)
    }
    for (let i = 0; i < 12; i++) {
      await user.tab({ shift: true })
      expect(dialog).toContainElement(document.activeElement as HTMLElement)
    }
  })
})
