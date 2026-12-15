import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import '@testing-library/jest-dom/vitest'
import { describe, expect, it, vi } from 'vitest'
import StatusBadge from './StatusBadge'

describe('StatusBadge', () => {
  it.each([
    [{ status: 'queued' }, '排隊中'],
    [{ status: 'processing', progress: '分離人聲' }, '轉檔中 · 分離人聲'],
    [{ status: 'done' }, '已完成'],
  ] as const)('%j 顯示文字與圖示', (props, text) => {
    const { container } = render(<StatusBadge {...props} />)
    expect(screen.getByText(text)).toBeInTheDocument()
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('failed：顯示失敗、error 文字與重試按鈕', async () => {
    const onRetry = vi.fn()
    render(<StatusBadge status="failed" error="影片太長" onRetry={onRetry} />)
    expect(screen.getByText('失敗')).toBeInTheDocument()
    expect(screen.getByText('影片太長')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '重試' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('重試進行中按鈕停用', () => {
    render(<StatusBadge status="failed" error="x" onRetry={() => {}} retrying />)
    expect(screen.getByRole('button', { name: '重試' })).toBeDisabled()
  })
})
