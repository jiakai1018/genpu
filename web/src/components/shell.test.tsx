import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import '@testing-library/jest-dom/vitest'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App, { AppRoutes } from '../App'
import { AuthProvider } from '../lib/auth'
import { setWho, supabase, type Who } from '../test/supabaseMock'

vi.mock('../lib/supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

function Where() {
  const l = useLocation()
  return <output data-testid="where">{l.pathname + l.search}</output>
}

function renderAt(path: string, who: Who) {
  setWho(who)
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
        <Where />
      </AuthProvider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  sessionStorage.clear()
  window.history.replaceState(null, '', '/')
})

describe('路由與守衛', () => {
  it('未登入進入 /favorites 導向 /login', async () => {
    renderAt('/favorites', 'anon')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login'))
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
  })

  it('載入中不閃出登入頁', async () => {
    renderAt('/favorites', 'user')
    expect(screen.queryByLabelText('Email')).toBeNull()
    await screen.findByRole('navigation')
  })

  it('分享目標 /add?text=... 登入後回到原處並保留 query', async () => {
    const { unmount } = renderAt('/add?text=https%3A%2F%2Fyoutu.be%2Fabc', 'anon')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login'))
    unmount()
    // 模擬登入完成後 Login 頁收到 state.from
    setWho('user')
    render(
      <MemoryRouter initialEntries={[{ pathname: '/login', state: { from: '/add?text=https%3A%2F%2Fyoutu.be%2Fabc' } }]}>
        <AuthProvider>
          <AppRoutes />
          <Where />
        </AuthProvider>
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/add?text=https%3A%2F%2Fyoutu.be%2Fabc'))
  })

  it('未登入的 /add?text=... 把目的地記在 state 傳給 /login', async () => {
    renderAt('/add?text=hello', 'anon')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login'))
    await userEvent.type(screen.getByLabelText('Email'), 'a@b.c')
    await userEvent.click(screen.getByRole('button', { name: /寄登入連結/ }))
    // 離開前寫入，讓 magic link 開回首頁時也能接回去
    expect(JSON.parse(localStorage.getItem('genpu-login-next')!).to).toBe('/add?text=hello')
  })

  it('magic link 回到首頁時依記下的目的地轉到 /add?text=...', async () => {
    localStorage.setItem('genpu-login-next', JSON.stringify({ to: '/add?text=hello', t: Date.now() }))
    renderAt('/', 'user')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/add?text=hello'))
    expect(localStorage.getItem('genpu-login-next')).toBeNull()
  })

  it('非管理者進入 /admin 導向 /', async () => {
    renderAt('/admin', 'user')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/$/))
  })

  it('管理者可進入 /admin', async () => {
    renderAt('/admin', 'admin')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/admin'))
    expect(await screen.findByText(/管理/, { selector: 'h1' })).toBeInTheDocument()
  })
})

describe('BottomNav', () => {
  it('一般使用者 3 個分頁，目前頁有 aria-current', async () => {
    renderAt('/favorites', 'user')
    const nav = await screen.findByRole('navigation')
    const links = Array.from(nav.querySelectorAll('a'))
    expect(links.map((a) => a.textContent)).toEqual(['曲庫', '收藏', '新增'])
    expect(screen.getByRole('link', { name: '收藏' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: '曲庫' })).not.toHaveAttribute('aria-current')
    expect(nav.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(3)
  })

  it('管理者 4 個分頁', async () => {
    renderAt('/', 'admin')
    const nav = await screen.findByRole('navigation')
    expect(Array.from(nav.querySelectorAll('a')).map((a) => a.textContent)).toEqual(['曲庫', '收藏', '新增', '管理'])
  })

  it('/s/abc 沒有 nav', async () => {
    renderAt('/s/abc', 'user')
    await screen.findByRole('button', { name: '返回' })
    expect(screen.queryByRole('navigation')).toBeNull()
  })

  it('/login 沒有 nav', async () => {
    renderAt('/login', 'anon')
    await screen.findByLabelText('Email')
    expect(screen.queryByRole('navigation')).toBeNull()
  })
})

describe('登出', () => {
  it('按登出呼叫 signOut', async () => {
    renderAt('/', 'user')
    await userEvent.click(await screen.findByRole('button', { name: '登出' }))
    expect(supabase.auth.signOut).toHaveBeenCalled()
  })
})

describe('OAuth 失敗從根網址回來（完整 App 路由）', () => {
  const INVITE = '這個網站只開放受邀的朋友'
  async function boot(url: string) {
    setWho('anon')
    window.history.replaceState(null, '', url)
    render(<App />)
    expect(await screen.findByLabelText('Email')).toBeInTheDocument()
    return screen.findByText(INVITE)
  }

  it('/#error_description=... 顯示邀請限制訊息', async () => {
    const msg = await boot('/#error=access_denied&error_description=' + encodeURIComponent(INVITE))
    expect(msg).toBeInTheDocument()
    expect(window.location.pathname).toBe('/login')
    expect(window.location.hash).toBe('')
  })

  it('/?error=access_denied&error_description=... 顯示邀請限制訊息', async () => {
    const msg = await boot('/?error=access_denied&error_description=' + encodeURIComponent(INVITE))
    expect(msg).toBeInTheDocument()
    expect(window.location.search).toBe('')
  })

  it('其他 OAuth 錯誤顯示一般訊息', async () => {
    setWho('anon')
    window.history.replaceState(null, '', '/?error=server_error&error_description=Database+error')
    render(<App />)
    expect(await screen.findByText('登入失敗，請再試一次')).toBeInTheDocument()
  })
})

describe('登出失敗', () => {
  it('signOut 回傳錯誤時顯示提示', async () => {
    renderAt('/', 'user')
    supabase.auth.signOut.mockResolvedValue({ error: { message: 'x' } })
    await userEvent.click(await screen.findByRole('button', { name: '登出' }))
    expect(await screen.findByText('登出失敗，請再試一次')).toBeInTheDocument()
  })
})
