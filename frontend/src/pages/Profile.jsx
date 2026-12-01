import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { LogOut } from 'lucide-react'
import { authApi, errorMessage } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { formatDate, initials } from '../utils'

export default function Profile() {
  const { user, setUser, logout } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [name, setName] = useState(user.full_name)
  const [pw, setPw] = useState({ current: '', next: '', confirm: '' })
  const [error, setError] = useState('')
  const [pwError, setPwError] = useState('')

  const saveName = async (e) => {
    e.preventDefault()
    if (name.trim().length < 2) return setError('Name must be at least 2 characters.')
    try {
      setUser(await authApi.updateProfile({ full_name: name.trim() }))
      setError('')
      toast.success('Profile updated')
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const savePw = async (e) => {
    e.preventDefault()
    if (pw.next.length < 6) return setPwError('New password must be at least 6 characters.')
    if (pw.next !== pw.confirm) return setPwError('Passwords do not match.')
    try {
      await authApi.updateProfile({ current_password: pw.current, new_password: pw.next })
      setPw({ current: '', next: '', confirm: '' })
      setPwError('')
      toast.success('Password changed')
    } catch (err) {
      setPwError(errorMessage(err))
    }
  }

  return (
    <>
      <div className="page-head">
        <div><h1>Profile</h1><p>Manage your account details.</p></div>
        <button className="btn btn-danger" onClick={() => { logout(); navigate('/login') }}><LogOut size={16} /> Log out</button>
      </div>
      <div className="grid grid-2" style={{ maxWidth: 900 }}>
        <div className="card card-pad">
          <div className="row mb-16">
            <div className="avatar" style={{ width: 52, height: 52, fontSize: 18 }}>{initials(user.full_name)}</div>
            <div>
              <h2>{user.full_name}</h2>
              <div className="muted small">{user.email} · member since {formatDate(user.created_at, { year: 'numeric' })}</div>
            </div>
          </div>
          <form onSubmit={saveName}>
            {error && <div className="alert error">{error}</div>}
            <div className="field"><label>Full name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} /></div>
            <div className="field"><label>Email</label><input className="input" value={user.email} disabled /></div>
            <button className="btn btn-primary">Save changes</button>
          </form>
        </div>
        <div className="card card-pad">
          <h2 className="mb-16">Change password</h2>
          <form onSubmit={savePw}>
            {pwError && <div className="alert error">{pwError}</div>}
            <div className="field"><label>Current password</label><input type="password" className="input" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></div>
            <div className="field"><label>New password</label><input type="password" className="input" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></div>
            <div className="field"><label>Confirm new password</label><input type="password" className="input" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></div>
            <button className="btn">Update password</button>
          </form>
        </div>
      </div>
    </>
  )
}
