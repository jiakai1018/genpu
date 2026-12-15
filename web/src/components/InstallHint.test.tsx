import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import InstallHint from './InstallHint'

const IOS_SAFARI = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
const IOS_CHROME = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/120.0 Mobile/15E148 Safari/604.1'
const ANDROID = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36'

function env(ua: string, standalone: boolean, navStandalone?: boolean) {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(ua)
  window.matchMedia = vi.fn().mockReturnValue({ matches: standalone }) as unknown as typeof window.matchMedia
  Object.defineProperty(navigator, 'standalone', { value: navStandalone, configurable: true })
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.restoreAllMocks())

describe('InstallHint', () => {
  it('iOS Safari 非 standalone 時顯示', () => {
    env(IOS_SAFARI, false)
    render(<InstallHint />)
    expect(screen.getByText('點分享 → 加入主畫面')).toBeInTheDocument()
  })
  it('standalone（display-mode）時不顯示', () => {
    env(IOS_SAFARI, true)
    render(<InstallHint />)
    expect(screen.queryByText('點分享 → 加入主畫面')).toBeNull()
  })
  it('navigator.standalone 為 true 時不顯示', () => {
    env(IOS_SAFARI, false, true)
    render(<InstallHint />)
    expect(screen.queryByText('點分享 → 加入主畫面')).toBeNull()
  })
  it('非 iOS Safari 不顯示', () => {
    env(ANDROID, false)
    const { unmount } = render(<InstallHint />)
    expect(screen.queryByText('點分享 → 加入主畫面')).toBeNull()
    unmount()
    env(IOS_CHROME, false)
    render(<InstallHint />)
    expect(screen.queryByText('點分享 → 加入主畫面')).toBeNull()
  })
  it('已關閉過就不顯示', () => {
    env(IOS_SAFARI, false)
    localStorage.setItem('genpu-install-hint-dismissed', '1')
    render(<InstallHint />)
    expect(screen.queryByText('點分享 → 加入主畫面')).toBeNull()
  })
  it('按關閉後隱藏並寫入 localStorage', async () => {
    env(IOS_SAFARI, false)
    render(<InstallHint />)
    await userEvent.click(screen.getByRole('button', { name: '關閉' }))
    expect(screen.queryByText('點分享 → 加入主畫面')).toBeNull()
    expect(localStorage.getItem('genpu-install-hint-dismissed')).toBe('1')
  })
})
