import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { errorMessage } from '../api/client'
import AuthSide from './AuthSide'

export default function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(params.get('expired') ? 'Your session expired. Please log in again.' : '')
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    if (!email.trim() || !password) return setError('Enter your email and password.')
    setLoading(true)
    setError('')
    try {
      await login(email.trim(), password)
      navigate('/')
    } catch (err) {
      setError(errorMessage(err))
      setLoading(false)
    }
  }

  return (
    <div className="auth">
      <AuthSide />
      <div className="auth-main">
        <form className="auth-form" onSubmit={submit}>
          <h2>Welcome back</h2>
          <p className="muted">Log in to your workspace.</p>
          {error && <div className="alert error">{error}</div>}
          <div className="field">
            <label>Email</label>
            <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoFocus />
          </div>
          <div className="field">
            <label>Password</label>
            <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" />
          </div>
          <button className="btn btn-primary btn-block" disabled={loading} style={{ height: 40, marginTop: 4 }}>
            {loading && <span className="spinner" />} Log in
          </button>
          <p className="muted small" style={{ marginTop: 16, textAlign: 'center' }}>
            New here? <Link to="/register">Create an account</Link>
          </p>
          <div className="demo-box">
            <span>Student: <b>demo@example.com</b> / <b>demo123</b></span>
            <button type="button" className="btn btn-sm" onClick={() => { setEmail('demo@example.com'); setPassword('demo123') }}>
              Fill
            </button>
          </div>
          <div className="demo-box" style={{ marginTop: 8 }}>
            <span>Admin: <b>admin@example.com</b> / <b>admin123</b></span>
            <button type="button" className="btn btn-sm" onClick={() => { setEmail('admin@example.com'); setPassword('admin123') }}>
              Fill
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
