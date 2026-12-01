import { useEffect, useState } from 'react'
import { Plus, Sparkles, Trash2 } from 'lucide-react'
import Modal from './Modal'
import { errorMessage, goalApi, taskApi } from '../api/client'

export default function BreakdownModal({ onClose, onSaved, initialGoal = '', initialDeadline = '', goalId = null }) {
  const [goal, setGoal] = useState(initialGoal)
  const [deadline, setDeadline] = useState(initialDeadline)
  const [goals, setGoals] = useState([])
  const [linkGoal, setLinkGoal] = useState(goalId ? String(goalId) : '')
  useEffect(() => {
    goalApi.list().then((g) => setGoals(g.filter((x) => x.status === 'active'))).catch(() => {})
  }, [])
  const [count, setCount] = useState(6)
  const [result, setResult] = useState(null)
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const generate = async () => {
    if (goal.trim().length < 5) return setError('Describe your goal in at least a few words.')
    setLoading(true)
    setError('')
    try {
      const res = await taskApi.breakdown({ goal: goal.trim(), deadline: deadline || null, max_subtasks: Number(count) })
      setResult(res)
      setItems(res.subtasks)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const update = (i, key, value) => setItems(items.map((it, idx) => (idx === i ? { ...it, [key]: value } : it)))

  const save = async () => {
    const clean = items.filter((i) => i.title.trim())
    if (!clean.length) return setError('Keep at least one subtask.')
    setSaving(true)
    try {
      const saved = await taskApi.saveBreakdown({
        goal: goal.trim().slice(0, 200),
        description: result?.summary || '',
        priority: clean.some((i) => i.priority === 'high') ? 'high' : 'medium',
        deadline: deadline || null,
        goal_id: linkGoal ? Number(linkGoal) : null,
        subtasks: clean,
      })
      onSaved(saved)
    } catch (err) {
      setError(errorMessage(err))
      setSaving(false)
    }
  }

  return (
    <Modal
      wide
      title="AI task breakdown"
      onClose={onClose}
      footer={
        result ? (
          <>
            <button className="btn" onClick={() => setResult(null)}>Back</button>
            <button className="btn btn-primary" onClick={save} disabled={saving}>
              {saving && <span className="spinner" />} Save {items.length} subtasks as tasks
            </button>
          </>
        ) : (
          <>
            <button className="btn" onClick={onClose}>Cancel</button>
            <button className="btn btn-accent" onClick={generate} disabled={loading}>
              {loading ? <span className="spinner" /> : <Sparkles size={16} />} {loading ? 'Thinking...' : 'Generate subtasks'}
            </button>
          </>
        )
      }
    >
      {error && <div className="alert error">{error}</div>}
      {!result ? (
        <>
          <p className="muted mb-16">Describe a large goal. The AI splits it into small, actionable subtasks you can review before saving.</p>
          <div className="field">
            <label>Your goal</label>
            <textarea
              className="textarea"
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              placeholder="e.g. Build and deploy a personal portfolio website with a blog and contact form"
              autoFocus
              maxLength={2000}
            />
          </div>
          <div className="row">
            <div className="field">
              <label>Deadline (optional)</label>
              <input type="date" className="input" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
            </div>
            <div className="field">
              <label>Add to goal</label>
              <select className="select" value={linkGoal} onChange={(e) => setLinkGoal(e.target.value)}>
                <option value="">No goal</option>
                {goals.map((g) => <option key={g.id} value={g.id}>{g.title}</option>)}
              </select>
            </div>
            <div className="field" style={{ maxWidth: 120 }}>
              <label>Max subtasks</label>
              <select className="select" value={count} onChange={(e) => setCount(e.target.value)}>
                {[3, 4, 5, 6, 8, 10].map((n) => (
                  <option key={n} value={n}>{n}</option>
                ))}
              </select>
            </div>
          </div>
        </>
      ) : (
        <>
          {result.summary && <div className="alert info">{result.summary}</div>}
          <div className="small muted mb-16">Edit, reprioritise or remove any subtask before saving.</div>
          {items.map((it, i) => (
            <div key={i} className="row" style={{ marginBottom: 10, alignItems: 'flex-start' }}>
              <div className="source-num" style={{ marginTop: 8 }}>{i + 1}</div>
              <div style={{ flex: 1 }}>
                <input className="input" value={it.title} onChange={(e) => update(i, 'title', e.target.value)} />
                {it.description && <div className="small muted mt-8">{it.description}</div>}
              </div>
              <select className="select" style={{ width: 110 }} value={it.priority} onChange={(e) => update(i, 'priority', e.target.value)}>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
              {it.estimated_hours ? <span className="badge" style={{ marginTop: 8 }}>{it.estimated_hours} h</span> : null}
              <button className="btn btn-ghost btn-icon" onClick={() => setItems(items.filter((_, idx) => idx !== i))} title="Remove">
                <Trash2 size={15} />
              </button>
            </div>
          ))}
          <button className="btn btn-sm" onClick={() => setItems([...items, { title: '', description: '', priority: 'medium' }])}>
            <Plus size={14} /> Add subtask
          </button>
        </>
      )}
    </Modal>
  )
}
