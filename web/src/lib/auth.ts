import type { Session } from '@supabase/supabase-js'
import { createContext, createElement, useContext, useEffect, useState, type ReactNode } from 'react'
import { supabase } from './supabase'

export interface Profile {
  is_admin: boolean
}

export interface SessionState {
  session: Session | null
  profile: Profile | null
  loading: boolean
}

/** 登入失敗的顯示文字：邀請名單的拒絕訊息原樣顯示，其他一律用一般訊息。 */
export function authErrorMessage(err: { message?: string }): string {
  const msg = err.message ?? ''
  return msg.includes('只開放受邀') ? msg : '登入失敗，請再試一次'
}

/** 解析 OAuth 失敗時帶回網址（query 或 hash）的 error_description；沒有錯誤回傳 null。 */
export function parseAuthError(search: string, hash: string): { message: string } | null {
  for (const raw of [search, hash.replace(/^#/, '')]) {
    const params = new URLSearchParams(raw.replace(/^\?/, ''))
    const desc = params.get('error_description')
    if (desc) return { message: desc }
    if (params.get('error')) return { message: '' }
  }
  return null
}

/** 登入前想去的頁面（含 query），magic link / OAuth 回來時用來接回去。 */
export const NEXT_KEY = 'genpu-login-next'
const NEXT_TTL_MS = 10 * 60 * 1000
const AUTH_ERROR_KEY = 'genpu-auth-error'

/** 只接受站內路徑：拒絕反斜線、控制字元、`//` 開頭、換 origin 與 /login 本身。 */
export function safeNext(path: unknown): string | null {
  if (typeof path !== 'string') return null
  if (/[\\\u0000-\u001f\u007f]/.test(path)) return null
  if (!path.startsWith('/') || path.startsWith('//')) return null
  try {
    const u = new URL(path, window.location.origin)
    if (u.origin !== window.location.origin) return null
    if (u.pathname === '/login' || u.pathname.startsWith('/login/')) return null
  } catch {
    return null
  }
  return path
}

/** 記下（或清掉）登入後要去的頁面，附時間戳，10 分鐘後失效。 */
export function setNext(path: string | null): void {
  if (path) localStorage.setItem(NEXT_KEY, JSON.stringify({ to: path, t: Date.now() }))
  else localStorage.removeItem(NEXT_KEY)
}

/** 讀出記下的目的地（過期或不安全回傳 null），不會清除。 */
export function readNext(): string | null {
  const raw = localStorage.getItem(NEXT_KEY)
  if (!raw) return null
  try {
    const { to, t } = JSON.parse(raw) as { to?: unknown; t?: unknown }
    if (typeof t !== 'number' || Date.now() - t > NEXT_TTL_MS) return null
    return safeNext(to)
  } catch {
    return null
  }
}

export function clearNext(): void {
  localStorage.removeItem(NEXT_KEY)
}

/**
 * 在任何導向之前，把 OAuth 失敗帶回網址的錯誤收進 sessionStorage 並清掉網址
 * （RequireAuth 的導向會丟掉 query／hash）。可重複呼叫。
 */
export function captureAuthError(): void {
  const err = parseAuthError(window.location.search, window.location.hash)
  if (!err) return
  sessionStorage.setItem(AUTH_ERROR_KEY, err.message)
  window.history.replaceState(window.history.state, '', window.location.pathname)
}

/** 取出並清除先前收到的登入錯誤訊息（已經過 authErrorMessage）。 */
export function takeAuthError(): string | null {
  const msg = sessionStorage.getItem(AUTH_ERROR_KEY)
  if (msg === null) return null
  sessionStorage.removeItem(AUTH_ERROR_KEY)
  return authErrorMessage({ message: msg })
}

const AuthContext = createContext<SessionState>({ session: null, profile: null, loading: true })

/** 全站只訂閱一次 session，並取得該使用者的 profile（is_admin）。 */
export function AuthProvider({ children }: { children: ReactNode }) {
  useState(captureAuthError)
  const [session, setSession] = useState<Session | null>(null)
  const [sessionReady, setSessionReady] = useState(false)
  const [profileState, setProfileState] = useState<{ uid: string; profile: Profile | null } | null>(null)

  useEffect(() => {
    let alive = true
    supabase.auth.getSession().then(({ data }) => {
      if (!alive) return
      setSession(data.session)
      setSessionReady(true)
    })
    const { data } = supabase.auth.onAuthStateChange((_event, s) => {
      setSession(s)
      setSessionReady(true)
    })
    return () => {
      alive = false
      data.subscription.unsubscribe()
    }
  }, [])

  const uid = session?.user.id ?? null
  useEffect(() => {
    if (!uid) return
    let alive = true
    Promise.resolve(supabase.from('profiles').select('is_admin').eq('user_id', uid).maybeSingle())
      .then(({ data }) => alive && setProfileState({ uid, profile: data ? { is_admin: !!data.is_admin } : null }))
      .catch(() => alive && setProfileState({ uid, profile: null }))
    return () => {
      alive = false
    }
  }, [uid])

  const profileReady = !uid || profileState?.uid === uid
  const value: SessionState = {
    session,
    profile: uid && profileState?.uid === uid ? profileState.profile : null,
    loading: !sessionReady || !profileReady,
  }
  return createElement(AuthContext.Provider, { value }, children)
}

export function useSession(): SessionState {
  return useContext(AuthContext)
}
