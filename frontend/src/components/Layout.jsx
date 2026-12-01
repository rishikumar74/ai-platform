import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { BarChart3, Bot, Brain, CalendarClock, CheckSquare, FileText, FlaskConical, LayoutDashboard, LogOut, Menu, MessagesSquare, Search, ShieldCheck, Target, UserRound } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { systemApi } from '../api/client'
import { initials } from '../utils'
import { LiveProvider, useLiveContext } from '../context/LiveContext'
import NotificationBell from './NotificationBell'

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/goals', label: 'Goals', icon: Target },
  { to: '/tasks', label: 'Tasks', icon: CheckSquare },
  { to: '/knowledge', label: 'Document Q&A', icon: FileText },
  { to: '/search', label: 'Semantic Search', icon: Search },
  { to: '/agent', label: 'AI Agent', icon: Bot },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
]

// v3: AI intelligence tools
const AI_NAV = [
  { to: '/planner', label: 'AI Planner', icon: CalendarClock },
  { to: '/what-if', label: 'What-If Simulator', icon: FlaskConical },
  { to: '/meetings', label: 'Meetings', icon: MessagesSquare },
  { to: '/memory', label: 'AI Memory', icon: Brain },
]

function LiveDot() {
  const { connected } = useLiveContext()
  return (
    <span className="pill" title={connected ? 'Real-time sync is on: changes appear without refreshing' : 'Reconnecting to live updates...'}>
      <span className={`dot ${connected ? 'on' : 'off'}`} /> {connected ? 'Live' : 'Offline'}
    </span>
  )
}

const TITLES = {
  '/': 'Dashboard',
  '/goals': 'Goals',
  '/tasks': 'Task Management',
  '/knowledge': 'Document Q&A',
  '/search': 'Semantic Search',
  '/agent': 'AI Agent',
  '/analytics': 'Analytics & Predictions',
  '/profile': 'Profile',
  '/admin': 'Administration',
  '/planner': 'AI Planner',
  '/what-if': 'What-If Simulator',
  '/meetings': 'Meetings',
  '/memory': 'AI Memory',
}

export default function Layout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [health, setHealth] = useState(undefined)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    systemApi.health().then(setHealth).catch(() => setHealth(null))
  }, [])
  useEffect(() => setOpen(false), [location.pathname])

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <LiveProvider>
    <div className="app">
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">N</div>
          <div>
            <div className="brand-name">Nexus</div>
            <div className="brand-sub">Unified AI Workspace</div>
          </div>
        </div>
        <nav className="nav">
          <div className="nav-label">Workspace</div>
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end}>
              <Icon size={17} />
              {label}
            </NavLink>
          ))}
          <div className="nav-label">AI Intelligence</div>
          {AI_NAV.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to}>
              <Icon size={17} />
              {label}
            </NavLink>
          ))}
          {user?.role === 'admin' && (
            <>
              <div className="nav-label">Admin</div>
              <NavLink to="/admin">
                <ShieldCheck size={17} />
                Admin Panel
              </NavLink>
            </>
          )}
          <div className="nav-label">Account</div>
          <NavLink to="/profile">
            <UserRound size={17} />
            Profile
          </NavLink>
          <a href="#logout" onClick={(e) => { e.preventDefault(); handleLogout() }}>
            <LogOut size={17} />
            Log out
          </a>
        </nav>
        <div className="sidebar-foot">
          <NavLink to="/profile" className="user-chip">
            <div className="avatar">{initials(user?.full_name)}</div>
            <div className="meta">
              <div className="name">{user?.full_name}</div>
              <div className="email">{user?.role === 'admin' ? 'Administrator' : user?.email}</div>
            </div>
          </NavLink>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="row">
            <button className="btn btn-ghost btn-icon menu-btn" onClick={() => setOpen(!open)} aria-label="Menu">
              <Menu size={18} />
            </button>
            <div className="title">{TITLES[location.pathname] || 'Nexus'}</div>
          </div>
          <div className="topbar-right">
            <LiveDot />
            <NotificationBell />
            {health && (
              <span className="pill" title={health.llm.configured ? `Model: ${health.llm.model}` : 'Set LLM_API_KEY in backend/.env'}>
                <span className={`dot ${health.llm.configured ? 'on' : 'off'}`} />
                {health.llm.configured ? `AI online · ${health.llm.model}` : 'AI key not set · offline mode'}
              </span>
            )}
            {health === null && (
              <span className="pill">
                <span className="dot off" /> Backend unreachable
              </span>
            )}
          </div>
        </header>
        <main className="content">
          <Outlet context={{ health }} />
        </main>
      </div>
    </div>
    </LiveProvider>
  )
}
