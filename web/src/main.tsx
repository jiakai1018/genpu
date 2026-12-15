import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../../sheet_tokens.css'
import './styles.css'
import App from './App.tsx'

// 與譜面頁共用主題設定（localStorage 鍵 genpu-theme：light / dark，沒設定就跟系統）
const theme = localStorage.getItem('genpu-theme')
if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
