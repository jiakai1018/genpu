import { LogOut } from 'lucide-react'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import BottomNav from './components/BottomNav'
import InstallHint from './components/InstallHint'
import RequireAuth from './components/RequireAuth'
import { useState } from 'react'
import { AuthProvider, captureAuthError, useSession } from './lib/auth'
import { supabase } from './lib/supabase'
import { FavoritesProvider } from './lib/favorites'
import AddSong from './pages/AddSong'
import Admin from './pages/Admin'
import Favorites from './pages/Favorites'
import Library from './pages/Library'
import Login from './pages/Login'
import Sheet from './pages/Sheet'

/** 一般頁面的外殼：頂列（登出）＋內容＋底部分頁。譜面頁是全螢幕子頁，不套外殼。 */
function Shell() {
  const { pathname } = useLocation()
  const [logoutError, setLogoutError] = useState(false)
  async function logout() {
    setLogoutError(false)
    try {
      const { error } = await supabase.auth.signOut()
      if (error) setLogoutError(true)
    } catch {
      setLogoutError(true)
    }
  }
  if (pathname.startsWith('/s/')) return <Outlet />
  return (
    <FavoritesProvider>
    <div className="shell">
      <header className="top-bar">
        <span className="brand">跟譜</span>
        <button type="button" onClick={logout}>
          <LogOut aria-hidden="true" size={20} />
          登出
        </button>
      </header>
      {logoutError && <p className="field-error" role="alert">登出失敗，請再試一次</p>}
      <main className="content">
        {pathname === '/' && <InstallHint />}
        <Outlet />
      </main>
      <BottomNav />
    </div>
    </FavoritesProvider>
  )
}

/** 管理頁守衛：非管理者回首頁（真正的權限仍由資料庫 RLS 把關）。 */
function AdminOnly() {
  const { profile } = useSession()
  return profile?.is_admin ? <Admin /> : <Navigate to="/" replace />
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        <Route element={<Shell />}>
          <Route index element={<Library />} />
          <Route path="favorites" element={<Favorites />} />
          <Route path="add" element={<AddSong />} />
          <Route path="admin" element={<AdminOnly />} />
          <Route path="s/:songId" element={<Sheet />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  // 必須在 BrowserRouter 讀網址之前，先收下 OAuth 失敗帶回的錯誤
  captureAuthError()
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  )
}
