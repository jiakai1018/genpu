import { beforeEach, describe, expect, it, vi } from 'vitest'
import { supabase } from '../test/supabaseMock'
import { addInvite, listInvites, listReports, removeInvite, requestJob, resolveReport, storageUsage, updateSongMeta } from './admin'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

/** 建一條可 await 的假查詢鏈，結果固定。 */
function chainOf(result: unknown) {
  const chain: Record<string, unknown> = {}
  for (const m of ['select', 'eq', 'in', 'order', 'limit', 'insert', 'update', 'delete']) chain[m] = vi.fn(() => chain)
  chain.then = (res: (v: unknown) => unknown, rej: (e: unknown) => unknown) => Promise.resolve(result).then(res, rej)
  return chain
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('requestJob', () => {
  it('rpc 的參數完全是 {p_song_id, p_kind, p_params}', async () => {
    supabase.rpc.mockResolvedValue({ data: 7, error: null })
    await requestJob('x', 'rechord', { method: 'deep', use_vote: true })
    expect(supabase.rpc).toHaveBeenCalledWith('request_job', {
      p_song_id: 'x',
      p_kind: 'rechord',
      p_params: { method: 'deep', use_vote: true },
    })
  })

  it.each([
    ['already_pending', '這首歌已經有工作在排隊或處理中'],
    ['song_not_found', '找不到這首歌'],
    ['invalid_params', '參數不正確'],
    ['invalid_kind', '不支援這種工作'],
    ['permission denied', '沒有權限'],
    ['boom', '送出失敗，請再試一次'],
  ])('錯誤 %s 轉成中文訊息', async (code, text) => {
    supabase.rpc.mockResolvedValue({ data: null, error: { message: code } })
    await expect(requestJob('x', 'reprocess', {})).rejects.toThrow(text)
  })

  it('網路例外也轉成一般訊息', async () => {
    supabase.rpc.mockRejectedValue(new Error('network'))
    await expect(requestJob('x', 'reprocess', {})).rejects.toThrow('送出失敗，請再試一次')
  })
})

describe('updateSongMeta', () => {
  it('只更新有給的欄位', async () => {
    const chain = chainOf({ data: [{ id: 's1' }], error: null })
    supabase.from.mockReturnValue(chain)
    await updateSongMeta('s1', { title: '新名', yt_offset: 1.5 })
    expect(supabase.from).toHaveBeenCalledWith('songs')
    expect(chain.update).toHaveBeenCalledWith({ title: '新名', yt_offset: 1.5 })
    expect(chain.eq).toHaveBeenCalledWith('id', 's1')
  })

  it('youtube_id 重複時顯示友善訊息', async () => {
    supabase.from.mockReturnValue(chainOf({ data: null, error: { code: '23505', message: 'dup' } }))
    await expect(updateSongMeta('s1', { youtube_id: 'dQw4w9WgXcQ' })).rejects.toThrow('這個 YouTube 影片已經是另一首歌')
  })

  it('沒有任何列被更新（沒有權限）時丟錯', async () => {
    supabase.from.mockReturnValue(chainOf({ data: [], error: null }))
    await expect(updateSongMeta('s1', { title: 'a' })).rejects.toThrow('儲存失敗')
  })
})

describe('回報', () => {
  it('listReports 預設查 open 並補上歌名', async () => {
    const reports = chainOf({ data: [{ id: 1, song_id: 's1', type: 'chords', note: '錯', status: 'open', created_at: 't' }], error: null })
    const songs = chainOf({ data: [{ id: 's1', title: '歌一' }], error: null })
    supabase.from.mockImplementation((t: string) => (t === 'reports' ? reports : songs))
    const rows = await listReports()
    expect(reports.eq).toHaveBeenCalledWith('status', 'open')
    expect(rows).toEqual([{ id: 1, song_id: 's1', type: 'chords', note: '錯', status: 'open', created_at: 't', title: '歌一' }])
  })

  it('resolveReport 把狀態改成 resolved', async () => {
    const chain = chainOf({ data: [{ id: 3 }], error: null })
    supabase.from.mockReturnValue(chain)
    await resolveReport(3)
    expect(chain.update).toHaveBeenCalledWith({ status: 'resolved' })
    expect(chain.eq).toHaveBeenCalledWith('id', 3)
  })
})

describe('邀請名單', () => {
  it('addInvite 去掉空白並轉小寫', async () => {
    const chain = chainOf({ error: null })
    supabase.from.mockReturnValue(chain)
    await addInvite(' Friend@Example.com ')
    expect(supabase.from).toHaveBeenCalledWith('invites')
    expect(chain.insert).toHaveBeenCalledWith({ email: 'friend@example.com' })
  })

  it('格式不對不呼叫後端', async () => {
    await expect(addInvite('不是信箱')).rejects.toThrow('Email 格式不正確')
    expect(supabase.from).not.toHaveBeenCalled()
  })

  it('重複的 email 顯示友善訊息', async () => {
    supabase.from.mockReturnValue(chainOf({ error: { code: '23505', message: 'dup' } }))
    await expect(addInvite('a@b.co')).rejects.toThrow('這個 Email 已經在名單內')
  })

  it('removeInvite 用小寫 email 刪除', async () => {
    const chain = chainOf({ error: null })
    supabase.from.mockReturnValue(chain)
    await removeInvite(' A@B.co ')
    expect(chain.delete).toHaveBeenCalled()
    expect(chain.eq).toHaveBeenCalledWith('email', 'a@b.co')
  })

  it('listInvites 回傳名單', async () => {
    supabase.from.mockReturnValue(chainOf({ data: [{ email: 'a@b.co', invited_at: 't' }], error: null }))
    expect(await listInvites()).toEqual([{ email: 'a@b.co', invited_at: 't' }])
  })
})

describe('storageUsage', () => {
  it('回傳位元組數（bigint 可能是字串）', async () => {
    supabase.rpc.mockResolvedValue({ data: '123456', error: null })
    expect(await storageUsage()).toBe(123456)
    expect(supabase.rpc).toHaveBeenCalledWith('storage_usage')
  })
  it('失敗時丟錯', async () => {
    supabase.rpc.mockResolvedValue({ data: null, error: { message: 'x' } })
    await expect(storageUsage()).rejects.toThrow()
  })
})
