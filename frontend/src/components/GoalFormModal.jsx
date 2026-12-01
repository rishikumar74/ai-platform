import { useState } from 'react'
import Modal from './Modal'
import { errorMessage, goalApi } from '../api/client'

export default function GoalFormModal({ goal, onClose, onSaved }) {
  const [form, setForm] = useState({
    title: goal?.title || '',
    description: goal?.description || '',
    target_date: goal?.target_date || '',
  })
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async (e) => {
    e?.preventDefault()
    if (form.title.trim().length < 2) return setError('Give the goal a title of at least 2 characters.')
    setSaving(true)
    const payload = { ...form, title: form.title.trim(), target_date: form.target_date || null }
    try {
      onSaved(goal ? await goalApi.update(goal.id, payload) : await goalApi.create(payload))
    } catch (err) {
      setError(errorMessage(err))
      setSaving(false)
    }
  }

  return (
    <Modal
      title={goal ? 'Edit goal' : 'New goal'}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={submit} disabled={saving}>
            {saving && <span className="spinner" />} {goal ? 'Save changes' : 'Create goal'}
          </button>
        </>
      }
    >
      <form onSubmit={submit}>
        {error && <div className="alert error">{error}</div>}
        <div className="field">
          <label>Goal</label>
          <input className="input" value={form.title} onChange={set('title')} maxLength={200} autoFocus placeholder="e.g. Launch my portfolio website" />
        </div>
        <div className="field">
          <label>Description</label>
          <textarea className="textarea" value={form.description} onChange={set('description')} maxLength={5000} placeholder="What does success look like?" />
        </div>
        <div className="field">
          <label>Target date</label>
          <input type="date" className="input" value={form.target_date} onChange={set('target_date')} />
          <span className="hint">Used to predict whether you will finish on time.</span>
        </div>
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}
