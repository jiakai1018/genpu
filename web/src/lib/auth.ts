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

/** 登入前想去的頁面（含 query），magic link 開回首頁時用來接回去。 */
export const NEXT_KEY = 'genpu-login-next'

/** 只接受站內路徑，避免被導去外部網址。 */
export function safeNext(path: unknown): string | null {
  if (typeof path !== 'string') return null
  if (!path.startsWith('/') || path.startsWith('//') || path.startsWith('/login')) return null
  return path
}

const AuthContext = createContext<SessionState>({ session: null, profile: null, loading: true })

/** 全站只訂閱一次 session，並取得該使用者的 profile（is_admin）。 */
export function AuthProvider({ children }: { children: ReactNode }) {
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
    Promise.resolve(supabase.from('profiles').select('is_admin').eq('id', uid).maybeSingle())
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
