import { Mail } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useLocation } from 'react-router'
import { NEXT_KEY, authErrorMessage, parseAuthError, safeNext, useSession } from '../lib/auth'
import { supabase } from '../lib/supabase'

/** 登入頁：Email magic link 與 Google。 */
export default function Login() {
  const { session, loading } = useSession()
  const location = useLocation()
  const from = safeNext((location.state as { from?: string } | null)?.from)
  const [email, setEmail] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  // OAuth 失敗會把錯誤放在網址（query 或 hash），載入時讀出來並清掉網址
  useEffect(() => {
    const err = parseAuthError(window.location.search, window.location.hash)
    if (!err) return
    setError(authErrorMessage(err))
    window.history.replaceState(null, '', window.location.pathname)
  }, [])

  if (loading) return <p className="status" role="status">載入中…</p>
  if (session) return <Navigate to={from ?? '/'} replace />

  // OAuth / magic link 會離開本頁，先記下目的地讓回來時接得上
  const rememberNext = () => {
    if (from) localStorage.setItem(NEXT_KEY, from)
  }

  async function sendLink(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setSent(false)
    rememberNext()
    const { error: err } = await supabase.auth.signInWithOtp({
      email,
      options: { emailRedirectTo: window.location.origin },
    })
    setBusy(false)
    if (err) setError(authErrorMessage(err))
    else setSent(true)
  }

  async function google() {
    setError(null)
    rememberNext()
    const { error: err } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: window.location.origin },
    })
    if (err) setError(authErrorMessage(err))
  }

  return (
    <main className="login">
      <h1>跟譜</h1>
      <p className="muted">登入後查看和弦譜</p>
      <form onSubmit={sendLink} noValidate={false}>
        <label htmlFor="email">Email</label>
        <input
          id="email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? 'email-error' : undefined}
        />
        {error && (
          <p id="email-error" className="field-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="primary" disabled={busy}>
          <Mail aria-hidden="true" size={20} />
          寄登入連結
        </button>
        {sent && <p role="status">已寄出登入連結，請到信箱點開。</p>}
      </form>
      <p className="divider">或</p>
      <button type="button" className="secondary" onClick={google}>
        使用 Google 登入
      </button>
    </main>
  )
}
