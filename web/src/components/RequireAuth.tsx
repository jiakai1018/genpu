import { useEffect } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { NEXT_KEY, safeNext, useSession } from '../lib/auth'

/** 未登入導向 /login 並記住目的地（含 query，Android 分享目標才不會掉資料）。 */
export default function RequireAuth() {
  const { session, loading } = useSession()
  const location = useLocation()
  const pending = session && location.pathname === '/' ? safeNext(localStorage.getItem(NEXT_KEY)) : null

  useEffect(() => {
    if (!loading && session && localStorage.getItem(NEXT_KEY)) localStorage.removeItem(NEXT_KEY)
  }, [session, loading])

  if (loading) return <p className="status" role="status">載入中…</p>
  if (!session) {
    const from = location.pathname + location.search + location.hash
    return <Navigate to="/login" replace state={{ from }} />
  }
  if (pending) return <Navigate to={pending} replace />
  return <Outlet />
}
