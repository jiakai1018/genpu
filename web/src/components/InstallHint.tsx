import { Share, X } from 'lucide-react'
import { useState } from 'react'

const DISMISS_KEY = 'genpu-install-hint-dismissed'

/** 只有 iOS 的 Safari 才需要手動教學（Chrome/Firefox for iOS 的 UA 帶 CriOS/FxiOS 等）。 */
function isIosSafari(): boolean {
  const ua = navigator.userAgent
  const ios = /iP(hone|ad|od)/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)
  return ios && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua)
}

function isStandalone(): boolean {
  return window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true
}

function shouldShow(): boolean {
  return isIosSafari() && !isStandalone() && !localStorage.getItem(DISMISS_KEY)
}

/** iOS 沒有安裝提示，第一次開啟時顯示「分享 → 加入主畫面」，可關閉。 */
export default function InstallHint() {
  const [show, setShow] = useState(shouldShow)
  if (!show) return null
  const dismiss = () => {
    localStorage.setItem(DISMISS_KEY, '1')
    setShow(false)
  }
  return (
    <aside className="install-hint">
      <Share aria-hidden="true" size={20} />
      <span>點分享 → 加入主畫面</span>
      <button type="button" onClick={dismiss} aria-label="關閉">
        <X aria-hidden="true" size={20} />
      </button>
    </aside>
  )
}
