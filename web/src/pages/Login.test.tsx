import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import '@testing-library/jest-dom/vitest'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../lib/auth'
import { setWho, supabase } from '../test/supabaseMock'
import Login from './Login'

vi.mock('../lib/supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

function renderLogin() {
  setWho('anon')
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <AuthProvider>
        <Login />
      </AuthProvider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  localStorage.clear()
  window.history.replaceState(null, '', '/login')
})

describe('Login', () => {
  it('Email 欄位屬性正確、標籤常駐', async () => {
    renderLogin()
    const input = await screen.findByLabelText('Email')
    expect(input).toHaveAttribute('type', 'email')
    expect(input).toHaveAttribute('autocomplete', 'email')
  })

  it('寄出 magic link 帶 emailRedirectTo', async () => {
    renderLogin()
    await userEvent.type(await screen.findByLabelText('Email'), 'a@b.c')
    await userEvent.click(screen.getByRole('button', { name: /寄登入連結/ }))
    expect(supabase.auth.signInWithOtp).toHaveBeenCalledWith({
      email: 'a@b.c',
      options: { emailRedirectTo: window.location.origin + '/login' },
    })
    expect(await screen.findByText(/已寄出/)).toBeInTheDocument()
  })

  it('受邀限制錯誤顯示在欄位下方、保留輸入、aria-describedby 連結', async () => {
    renderLogin()
    supabase.auth.signInWithOtp.mockResolvedValue({ error: { message: '這個網站只開放受邀的朋友' } })
    const input = await screen.findByLabelText('Email')
    await userEvent.type(input, 'x@y.z')
    await userEvent.click(screen.getByRole('button', { name: /寄登入連結/ }))
    const msg = await screen.findByText('這個網站只開放受邀的朋友')
    expect(input).toHaveValue('x@y.z')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input.getAttribute('aria-describedby')).toBe(msg.id)
  })

  it('其他錯誤顯示一般訊息', async () => {
    renderLogin()
    supabase.auth.signInWithOtp.mockResolvedValue({ error: { message: 'boom' } })
    await userEvent.type(await screen.findByLabelText('Email'), 'x@y.z')
    await userEvent.click(screen.getByRole('button', { name: /寄登入連結/ }))
    expect(await screen.findByText('登入失敗，請再試一次')).toBeInTheDocument()
  })

  it('Google 登入帶 redirectTo', async () => {
    renderLogin()
    await userEvent.click(await screen.findByRole('button', { name: /Google/ }))
    expect(supabase.auth.signInWithOAuth).toHaveBeenCalledWith({
      provider: 'google',
      options: { redirectTo: window.location.origin + '/login' },
    })
  })

  it('Google 登入立即失敗也顯示錯誤', async () => {
    renderLogin()
    supabase.auth.signInWithOAuth.mockResolvedValue({ error: { message: 'nope' } })
    await userEvent.click(await screen.findByRole('button', { name: /Google/ }))
    expect(await screen.findByText('登入失敗，請再試一次')).toBeInTheDocument()
  })

  it('OAuth 回來時網址的 error_description 以 authErrorMessage 顯示並清掉網址', async () => {
    window.history.replaceState(null, '', '/login#error=access_denied&error_description=' + encodeURIComponent('這個網站只開放受邀的朋友'))
    renderLogin()
    expect(await screen.findByText('這個網站只開放受邀的朋友')).toBeInTheDocument()
    await waitFor(() => expect(window.location.hash).toBe(''))
  })

  it('OAuth 回來的其他錯誤顯示一般訊息', async () => {
    window.history.replaceState(null, '', '/login?error=server_error&error_description=Database+error')
    renderLogin()
    expect(await screen.findByText('登入失敗，請再試一次')).toBeInTheDocument()
  })
})
