import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './context/AuthContext'
import Layout from './components/Layout'
import Login from './pages/Login'
import Register from './pages/Register'
import Dashboard from './pages/Dashboard'
import Tasks from './pages/Tasks'
import Knowledge from './pages/Knowledge'
import Agent from './pages/Agent'
import Analytics from './pages/Analytics'
import Profile from './pages/Profile'
import Goals from './pages/Goals'
import SearchPage from './pages/Search'
import Admin from './pages/Admin'
import Planner from './pages/Planner'
import WhatIf from './pages/WhatIf'
import Meetings from './pages/Meetings'
import Memory from './pages/Memory'

function Protected({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="loading-page"><span className="spinner" /></div>
  return user ? children : <Navigate to="/login" replace />
}

function AdminOnly({ children }) {
  const { user } = useAuth()
  return user?.role === 'admin' ? children : <Navigate to="/" replace />
}

function PublicOnly({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="loading-page"><span className="spinner" /></div>
  return user ? <Navigate to="/" replace /> : children
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
      <Route path="/register" element={<PublicOnly><Register /></PublicOnly>} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route index element={<Dashboard />} />
        <Route path="tasks" element={<Tasks />} />
        <Route path="knowledge" element={<Knowledge />} />
        <Route path="agent" element={<Agent />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="profile" element={<Profile />} />
        <Route path="goals" element={<Goals />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="admin" element={<AdminOnly><Admin /></AdminOnly>} />
        <Route path="planner" element={<Planner />} />
        <Route path="what-if" element={<WhatIf />} />
        <Route path="meetings" element={<Meetings />} />
        <Route path="memory" element={<Memory />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
