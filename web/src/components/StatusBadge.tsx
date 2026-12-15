import { AlertCircle, Check, Clock, Loader2 } from 'lucide-react'
import type { JobStatus } from '../lib/jobs'

type Props = {
  status: JobStatus
  progress?: string | null
  error?: string | null
  onRetry?: () => void
  retrying?: boolean
  /** 重試按鈕的說明元素 id（例如這一列的重試錯誤訊息） */
  retryDescribedBy?: string
}

/** 工作狀態：一律「文字＋圖示」，不只靠顏色；失敗時附錯誤原因與重試按鈕。 */
export default function StatusBadge({ status, progress, error, onRetry, retrying, retryDescribedBy }: Props) {
  if (status === 'queued') {
    return (
      <span className="badge badge-queued">
        <Clock aria-hidden="true" size={18} />
        排隊中
      </span>
    )
  }
  if (status === 'processing') {
    return (
      <span className="badge badge-processing">
        <Loader2 aria-hidden="true" size={18} className="spin" />
        {progress ? `轉檔中 · ${progress}` : '轉檔中'}
      </span>
    )
  }
  if (status === 'done') {
    return (
      <span className="badge badge-done">
        <Check aria-hidden="true" size={18} />
        已完成
      </span>
    )
  }
  return (
    <span className="badge-failed-box">
      <span className="badge badge-failed">
        <AlertCircle aria-hidden="true" size={18} />
        失敗
      </span>
      {error && <span className="job-error">{error}</span>}
      {onRetry && (
        <button type="button" className="retry" onClick={onRetry} disabled={retrying} aria-busy={retrying || undefined} aria-describedby={retryDescribedBy}>
          重試
        </button>
      )}
    </span>
  )
}
