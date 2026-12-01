import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { errorMessage } from '../api/client'
import AuthSide from './AuthSide'

export default function Register() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ full_name: '', email: '', password: '', confirm: '' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    if (form.full_name.trim().length < 2) return setError('Please enter your full name.')
    if (!/^\S+@\S+\.\S+$/.test(form.email)) return setError('Please enter a valid email address.')
    if (form.password.length < 6) return setError('Password must be at least 6 characters.')
    if (form.password !== form.confirm) return setError('Passwords do not match.')
    setLoading(true)
    setError('')
    try {
      await register(form.full_name.trim(), form.email.trim(), form.password)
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
          <h2>Create your account</h2>
          <p className="muted">It takes less than a minute.</p>
          {error && <div className="alert error">{error}</div>}
          <div className="field">
            <label>Full name</label>
            <input className="input" value={form.full_name} onChange={set('full_name')} placeholder="Your name" autoFocus />
          </div>
          <div className="field">
            <label>Email</label>
            <input className="input" type="email" value={form.email} onChange={set('email')} placeholder="you@example.com" />
          </div>
          <div className="row">
            <div className="field">
              <label>Password</label>
              <input className="input" type="password" value={form.password} onChange={set('password')} placeholder="Min. 6 characters" />
            </div>
            <div className="field">
              <label>Confirm</label>
              <input className="input" type="password" value={form.confirm} onChange={set('confirm')} placeholder="Repeat password" />
            </div>
          </div>
          <button className="btn btn-primary btn-block" disabled={loading} style={{ height: 40, marginTop: 4 }}>
            {loading && <span className="spinner" />} Create account
          </button>
          <p className="muted small" style={{ marginTop: 16, textAlign: 'center' }}>
            Already have an account? <Link to="/login">Log in</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
