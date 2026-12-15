import { Heart, Library, Plus, ShieldCheck } from 'lucide-react'
import { NavLink } from 'react-router'
import { useSession } from '../lib/auth'

/** 底部分頁列：曲庫、收藏、新增，管理者多一個管理（最多 4 個）。 */
export default function BottomNav() {
  const { profile } = useSession()
  const tabs = [
    { to: '/', label: '曲庫', Icon: Library },
    { to: '/favorites', label: '收藏', Icon: Heart },
    { to: '/add', label: '新增', Icon: Plus },
    ...(profile?.is_admin ? [{ to: '/admin', label: '管理', Icon: ShieldCheck }] : []),
  ]
  return (
    <nav className="bottom-nav" aria-label="主要分頁">
      {tabs.map(({ to, label, Icon }) => (
        <NavLink key={to} to={to} end={to === '/'} className="tab">
          <Icon aria-hidden="true" size={22} />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  )
}
