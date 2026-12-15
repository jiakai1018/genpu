import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { supabase } from '../test/supabaseMock'
import { MSG, REFRESH_MS, scheduleAudioRefresh, sheetOnly, signedAudioUrl } from './sheetBridge'
import { sampleSheet } from '../test/sheetFixture'

vi.mock('./supabase', async () => ({ supabase: (await import('../test/supabaseMock')).supabase }))

const createSignedUrl = vi.fn()
let n = 0

function audioError(origin = location.origin, source: MessageEventSource | null = null) {
  window.dispatchEvent(new MessageEvent('message', { data: { type: MSG.audioError }, origin, source }))
}

beforeEach(() => {
  n = 0
  createSignedUrl.mockReset()
  createSignedUrl.mockImplementation(async () => ({ data: { signedUrl: `https://audio/${++n}` }, error: null }))
  ;(supabase as unknown as { storage: unknown }).storage = { from: vi.fn(() => ({ createSignedUrl })) }
  vi.useFakeTimers()
})
afterEach(() => vi.useRealTimers())

describe('signedAudioUrl', () => {
  it('向私人 audio bucket 要 3600 秒的臨時網址', async () => {
    await expect(signedAudioUrl('S001.m4a')).resolves.toBe('https://audio/1')
    expect((supabase as unknown as { storage: { from: ReturnType<typeof vi.fn> } }).storage.from).toHaveBeenCalledWith('audio')
    expect(createSignedUrl).toHaveBeenCalledWith('S001.m4a', 3600)
  })

  it('失敗時丟出錯誤', async () => {
    createSignedUrl.mockResolvedValueOnce({ data: null, error: { message: 'x' } })
    await expect(signedAudioUrl('S001.m4a')).rejects.toThrow()
  })
})

describe('scheduleAudioRefresh', () => {
  it('50 分鐘時換一次網址，送出 genpu:audio', async () => {
    const post = vi.fn()
    const cancel = scheduleAudioRefresh(post, 'S001.m4a')
    expect(REFRESH_MS).toBe(50 * 60 * 1000)
    await vi.advanceTimersByTimeAsync(REFRESH_MS - 1)
    expect(post).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(post).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledWith({ type: 'genpu:audio', audioUrl: 'https://audio/1' })
    cancel()
  })

  it('收到 genpu:audio-error 立刻多換一次；別的來源或別的 origin 不理', async () => {
    const post = vi.fn()
    let t = 1_000_000
    const cancel = scheduleAudioRefresh(post, 'S001.m4a', () => t)
    await vi.advanceTimersByTimeAsync(REFRESH_MS)
    expect(post).toHaveBeenCalledTimes(1)
    t += 1000
    audioError()
    await vi.advanceTimersByTimeAsync(0)
    expect(post).toHaveBeenCalledTimes(2)
    expect(post).toHaveBeenLastCalledWith({ type: 'genpu:audio', audioUrl: 'https://audio/2' })
    t += 60_000
    audioError('https://evil.example')
    await vi.advanceTimersByTimeAsync(0)
    expect(post).toHaveBeenCalledTimes(2)
    cancel()
  })

  it('連續錯誤（網址真的壞了）不會無限重試：10 秒內只換一次', async () => {
    const post = vi.fn()
    let t = 0
    const cancel = scheduleAudioRefresh(post, 'S001.m4a', () => t)
    audioError()
    audioError()
    await vi.advanceTimersByTimeAsync(0)
    expect(post).toHaveBeenCalledTimes(1)
    t += 10_000
    audioError()
    await vi.advanceTimersByTimeAsync(0)
    expect(post).toHaveBeenCalledTimes(2)
    cancel()
  })

  it('accept 可以限定只收某個 iframe 的訊息', async () => {
    const post = vi.fn()
    const frameWin = {} as MessageEventSource
    const cancel = scheduleAudioRefresh(post, 'S001.m4a', Date.now, { accept: (e) => e.source === frameWin })
    audioError(location.origin, null)
    await vi.advanceTimersByTimeAsync(0)
    expect(post).not.toHaveBeenCalled()
    cancel()
  })

  it('取消之後不再呼叫（包含取消前已經在要網址的那一次）', async () => {
    const post = vi.fn()
    let release: () => void = () => {}
    createSignedUrl.mockImplementationOnce(
      () => new Promise((ok) => (release = () => ok({ data: { signedUrl: 'late' }, error: null }))),
    )
    const cancel = scheduleAudioRefresh(post, 'S001.m4a')
    await vi.advanceTimersByTimeAsync(REFRESH_MS)
    cancel()
    release()
    await vi.advanceTimersByTimeAsync(0)
    audioError()
    await vi.advanceTimersByTimeAsync(REFRESH_MS * 3)
    expect(post).not.toHaveBeenCalled()
  })

  it('換網址失敗不會讓計時停掉，下一輪再試', async () => {
    const post = vi.fn()
    createSignedUrl.mockResolvedValueOnce({ data: null, error: { message: 'offline' } })
    const cancel = scheduleAudioRefresh(post, 'S001.m4a')
    await vi.advanceTimersByTimeAsync(REFRESH_MS)
    expect(post).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(REFRESH_MS)
    expect(post).toHaveBeenCalledTimes(1)
    cancel()
  })
})

describe('sheetOnly', () => {
  it('只留下 sheet_data() 的欄位', () => {
    const dirty = { ...sampleSheet(), audio_path: 'a.m4a', audioUrl: 'u', extra: 1 }
    expect(sheetOnly(dirty)).toEqual(sampleSheet())
  })
})
