import { CheckCircle2, X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { supabase } from '../lib/supabase'

export type ReportType = 'timing' | 'chords' | 'lyrics' | 'other'

const TYPES: { value: ReportType; label: string }[] = [
  { value: 'timing', label: '對時不準' },
  { value: 'chords', label: '和弦錯' },
  { value: 'lyrics', label: '歌詞錯' },
  { value: 'other', label: '其他' },
]

const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'

/**
 * 回報問題的對話框：選類型（必填）＋說明（選填），送出寫入 reports，管理者在管理頁處理。
 * 開著時焦點留在對話框內，Escape 關閉，關閉後焦點回到原本的按鈕。
 */
export default function ReportDialog({ songId, userId, onClose }: { songId: string; userId: string | null; onClose: () => void }) {
  const titleId = useId()
  const noteId = useId()
  const typeErrorId = useId()
  const boxRef = useRef<HTMLDivElement>(null)
  const [type, setType] = useState<ReportType | null>(null)
  const [note, setNote] = useState('')
  const [typeError, setTypeError] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  useEffect(() => {
    // 記下開啟前的焦點，關閉時還回去
    const opener = document.activeElement as HTMLElement | null
    boxRef.current?.querySelector<HTMLElement>('input, button')?.focus()
    return () => opener?.focus?.()
  }, [])

  useEffect(() => {
    if (done) boxRef.current?.querySelector<HTMLElement>('.report-done button')?.focus()
  }, [done])

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === 'Escape') {
      e.stopPropagation()
      onClose()
      return
    }
    if (e.key !== 'Tab' || !boxRef.current) return
    const items = Array.from(boxRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
      // 單選鈕只有選中的那一個（或都沒選時的第一個）在 Tab 順序裡
      (el) => !(el instanceof HTMLInputElement && el.type === 'radio') || el.checked || (!type && el.value === TYPES[0].value),
    )
    if (!items.length) return
    const first = items[0]
    const last = items[items.length - 1]
    const active = document.activeElement
    if (e.shiftKey && (active === first || !boxRef.current.contains(active))) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && (active === last || !boxRef.current.contains(active))) {
      e.preventDefault()
      first.focus()
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!type) {
      setTypeError(true)
      return
    }
    if (!userId) {
      setError('請先登入再回報')
      return
    }
    setSending(true)
    setError('')
    try {
      const { error: err } = await supabase
        .from('reports')
        .insert({ song_id: songId, user_id: userId, type, note: note.trim() || null })
      if (err) setError('送出失敗，請再試一次')
      else setDone(true)
    } catch {
      setError('送出失敗，請再試一次')
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={boxRef}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={onKeyDown}
      >
        <div className="dialog-head">
          <h2 id={titleId}>回報問題</h2>
          <button type="button" className="icon-button" aria-label="關閉" onClick={onClose}>
            <X aria-hidden="true" size={22} />
          </button>
        </div>
        {done ? (
          <div className="report-done" role="status">
            <p>
              <CheckCircle2 aria-hidden="true" size={22} />
              謝謝，已通知管理者
            </p>
            <button type="button" className="primary" onClick={onClose}>關閉</button>
          </div>
        ) : (
          <form onSubmit={submit} noValidate>
            <fieldset aria-describedby={typeError ? typeErrorId : undefined}>
              <legend>哪裡有問題？</legend>
              {TYPES.map((t) => (
                <label key={t.value} className="radio-row">
                  <input
                    type="radio"
                    name="report-type"
                    value={t.value}
                    checked={type === t.value}
                    onChange={() => {
                      setType(t.value)
                      setTypeError(false)
                    }}
                  />
                  {t.label}
                </label>
              ))}
              {typeError && <p id={typeErrorId} className="field-error" role="alert">請選擇問題類型</p>}
            </fieldset>
            <label htmlFor={noteId}>說明（選填）</label>
            <textarea
              id={noteId}
              value={note}
              maxLength={500}
              rows={3}
              placeholder="例如：副歌第二句的和弦"
              onChange={(e) => setNote(e.target.value)}
            />
            {error && <p className="field-error" role="alert">{error}</p>}
            <div className="dialog-actions">
              <button type="button" className="secondary" onClick={onClose}>取消</button>
              <button type="submit" className="primary" disabled={sending}>
                {sending ? '送出中…' : '送出'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
