import { vi } from 'vitest'

/** 測試用的假 Supabase client：模擬 auth、profiles 查詢、rpc 與 Realtime 頻道。 */
export const supabase = {
  auth: {
    getSession: vi.fn(),
    onAuthStateChange: vi.fn(),
    signInWithOtp: vi.fn(),
    signInWithOAuth: vi.fn(),
    signOut: vi.fn(),
  },
  from: vi.fn(),
  rpc: vi.fn(),
  channel: vi.fn(),
  removeChannel: vi.fn(),
}

export type Who = 'anon' | 'user' | 'admin'

/** 設定目前登入者；每個測試開始前呼叫。 */
export function setWho(who: Who) {
  const session = who === 'anon' ? null : { user: { id: 'u1', email: 'a@b.c' } }
  supabase.auth.getSession.mockResolvedValue({ data: { session } })
  supabase.auth.onAuthStateChange.mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } })
  supabase.auth.signInWithOtp.mockResolvedValue({ error: null })
  supabase.auth.signInWithOAuth.mockResolvedValue({ error: null })
  supabase.auth.signOut.mockResolvedValue({ error: null })
  const chain = {
    select: vi.fn().mockReturnThis(),
    eq: vi.fn().mockReturnThis(),
    maybeSingle: vi.fn().mockResolvedValue({ data: { is_admin: who === 'admin' }, error: null }),
  }
  supabase.from.mockReturnValue(chain)
}
