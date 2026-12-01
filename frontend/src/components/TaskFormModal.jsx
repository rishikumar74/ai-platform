import { useEffect, useState } from 'react'
import Modal from './Modal'
import { errorMessage, goalApi, taskApi } from '../api/client'

const EMPTY = { title: '', description: '', priority: 'medium', status: 'todo', deadline: '', goal_id: '', estimated_hours: '', actual_hours: '', depends_on: [] }

export default function TaskFormModal({ task, parentId, defaultGoalId, onClose, onSaved }) {
  const [form, setForm] = useState(
    task
      ? {
          title: task.title, description: task.description, priority: task.priority, status: task.status, deadline: task.deadline || '', goal_id: task.goal_id ? String(task.goal_id) : '',
          estimated_hours: task.estimated_hours ?? '', actual_hours: task.actual_hours ?? '', depends_on: task.depends_on || [],
        }
      : { ...EMPTY, goal_id: defaultGoalId ? String(defaultGoalId) : '' },
  )
  const [goals, setGoals] = useState([])
  const [others, setOthers] = useState([])
  useEffect(() => {
    goalApi.list().then(setGoals).catch(() => {})
    taskApi.list().then((ts) => {
      const flat = ts.flatMap((t) => [t, ...t.subtasks])
      const family = new Set([task?.id, task?.parent_id, parentId, ...(task?.subtasks || []).map((s) => s.id)].filter(Boolean))
      setOthers(flat.filter((t) => !family.has(t.id) && (t.status !== 'completed' || (task?.depends_on || []).includes(t.id))))
    }).catch(() => {})
  }, [task, parentId])
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async (e) => {
    e?.preventDefault()
    if (!form.title.trim()) return setError('Title is required.')
    setSaving(true)
    setError('')
    const payload = {
      ...form, title: form.title.trim(), deadline: form.deadline || null, goal_id: form.goal_id ? Number(form.goal_id) : null,
      estimated_hours: form.estimated_hours === '' ? null : Number(form.estimated_hours),
      actual_hours: form.actual_hours === '' ? null : Number(form.actual_hours),
    }
    if (parentId) delete payload.goal_id // subtasks inherit the parent's goal
    try {
      const saved = task ? await taskApi.update(task.id, payload) : await taskApi.create({ ...payload, parent_id: parentId || null })
      onSaved(saved)
    } catch (err) {
      setError(errorMessage(err))
      setSaving(false)
    }
  }

  return (
    <Modal
      title={task ? 'Edit task' : parentId ? 'New subtask' : 'New task'}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={submit} disabled={saving}>
            {saving ? <span className="spinner" /> : null} {task ? 'Save changes' : 'Create task'}
          </button>
        </>
      }
    >
      <form onSubmit={submit}>
        {error && <div className="alert error">{error}</div>}
        <div className="field">
          <label>Title</label>
          <input className="input" value={form.title} onChange={set('title')} maxLength={200} autoFocus placeholder="What needs to be done?" />
        </div>
        <div className="field">
          <label>Description</label>
          <textarea className="textarea" value={form.description} onChange={set('description')} maxLength={5000} placeholder="Optional details" />
        </div>
        <div className="row">
          <div className="field">
            <label>Priority</label>
            <select className="select" value={form.priority} onChange={set('priority')}>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          <div className="field">
            <label>Status</label>
            <select className="select" value={form.status} onChange={set('status')}>
              <option value="todo">To do</option>
              <option value="in_progress">In progress</option>
              <option value="completed">Completed</option>
            </select>
          </div>
          <div className="field">
            <label>Deadline</label>
            <input type="date" className="input" value={form.deadline} onChange={set('deadline')} />
          </div>
        </div>
        <div className="row">
          <div className="field">
            <label>Estimated effort (hours)</label>
            <input type="number" step="0.5" min="0" max="500" className="input" value={form.estimated_hours} onChange={set('estimated_hours')} placeholder="e.g. 3" />
          </div>
          <div className="field">
            <label>Actual hours spent</label>
            <input type="number" step="0.5" min="0" max="1000" className="input" value={form.actual_hours} onChange={set('actual_hours')} placeholder="fill in when done" />
            <span className="hint">Helps the AI learn how long your work really takes</span>
          </div>
        </div>
        {others.length > 0 && (
          <div className="field">
            <label>Depends on (cannot start before these are done)</label>
            <div className="dep-pick">
              {others.map((t) => (
                <label key={t.id} className="dep-opt">
                  <input
                    type="checkbox"
                    checked={form.depends_on.includes(t.id)}
                    onChange={(e) => setForm({ ...form, depends_on: e.target.checked ? [...form.depends_on, t.id] : form.depends_on.filter((x) => x !== t.id) })}
                  />
                  <span className={t.status === 'completed' ? 'muted' : ''}>{t.title}</span>
                </label>
              ))}
            </div>
          </div>
        )}
        {!parentId && !task?.parent_id && (
          <div className="field">
            <label>Goal</label>
            <select className="select" value={form.goal_id} onChange={set('goal_id')}>
              <option value="">No goal</option>
              {goals.map((g) => <option key={g.id} value={g.id}>{g.title}{g.status === 'completed' ? ' (achieved)' : ''}</option>)}
            </select>
          </div>
        )}
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}
