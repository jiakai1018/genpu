import { describe, expect, it, vi } from 'vitest'
import { authErrorMessage, parseAuthError, readNext, safeNext, setNext } from './auth'

vi.mock('./supabase', () => ({ supabase: {} }))

describe('authErrorMessage', () => {
  it('受邀限制的訊息原樣回傳', () => {
    expect(authErrorMessage({ message: '這個網站只開放受邀的朋友' })).toBe('這個網站只開放受邀的朋友')
  })
  it('訊息中含關鍵字也原樣回傳', () => {
    const m = 'Database error: 這個網站只開放受邀的朋友 (hook)'
    expect(authErrorMessage({ message: m })).toBe(m)
  })
  it('其他錯誤回傳一般訊息', () => {
    expect(authErrorMessage({ message: 'rate limit' })).toBe('登入失敗，請再試一次')
    expect(authErrorMessage({})).toBe('登入失敗，請再試一次')
  })
})

describe('parseAuthError', () => {
  it('讀取 hash 裡的 error_description', () => {
    const e = parseAuthError('', '#error=access_denied&error_description=%E9%80%99%E5%80%8B%E7%B6%B2%E7%AB%99%E5%8F%AA%E9%96%8B%E6%94%BE%E5%8F%97%E9%82%80%E7%9A%84%E6%9C%8B%E5%8F%8B')
    expect(e).toEqual({ message: '這個網站只開放受邀的朋友' })
  })
  it('讀取 query 裡的 error_description（加號當空格）', () => {
    expect(parseAuthError('?error_description=foo+bar', '')).toEqual({ message: 'foo bar' })
  })
  it('沒有錯誤回傳 null', () => {
    expect(parseAuthError('?text=x', '#access_token=1')).toBeNull()
  })
})

describe('safeNext', () => {
  it.each(['//evil.com', '/\\evil.com', '/\t/evil.com', '/\n/evil.com', 'javascript:alert(1)', 'https://evil.com', '/login', '/login?x=1', '', 'add'])(
    '拒絕 %j',
    (p) => expect(safeNext(p)).toBeNull(),
  )
  it('拒絕非字串', () => expect(safeNext(undefined)).toBeNull())
  it('接受站內路徑與 query', () => {
    expect(safeNext('/add?text=https%3A%2F%2Fyoutu.be%2Fabc')).toBe('/add?text=https%3A%2F%2Fyoutu.be%2Fabc')
    expect(safeNext('/')).toBe('/')
    expect(safeNext('/s/abc')).toBe('/s/abc')
  })
})

describe('setNext / readNext', () => {
  it('讀得回、傳 null 會清掉、逾時失效', () => {
    localStorage.clear()
    setNext('/add?text=x')
    expect(readNext()).toBe('/add?text=x')
    setNext(null)
    expect(readNext()).toBeNull()
    localStorage.setItem('genpu-login-next', JSON.stringify({ to: '/add', t: Date.now() - 11 * 60 * 1000 }))
    expect(readNext()).toBeNull()
  })
})
