import { useCallback, useEffect, useState } from 'react'
import { Brain, Pin, PinOff, Plus, Save, Trash2 } from 'lucide-react'
import { errorMessage, memoryApi } from '../api/client'
import { useToast } from '../context/ToastContext'
import { useLive } from '../context/LiveContext'
import { Empty } from '../components/Common'
import { timeAgo } from '../utils'

const KINDS = ['preference', 'decision', 'requirement', 'plan', 'note']

export default function Memory() {
  const toast = useToast()
  const [items, setItems] = useState(null)
  const [prefs, setPrefs] = useState({ capacity_hours: '', day_start: '' })
  const [form, setForm] = useState({ kind: 'preference', content: '' })
  const [filter, setFilter] = useState('')

  const load = useCallback(() => {
    memoryApi.list().then(setItems).catch((e) => toast.error(errorMessage(e)))
    memoryApi.prefs().then((p) => setPrefs({ capacity_hours: p.capacity_hours ?? '', day_start: p.day_start ?? '' })).catch(() => {})
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load() }, [load])
  useLive(['memory'], load)

  const savePrefs = async (e) => {
    e.preventDefault()
    try {
      await memoryApi.savePrefs({ capacity_hours: prefs.capacity_hours === '' ? null : Number(prefs.capacity_hours), day_start: prefs.day_start || null })
      toast.success('Planning preferences saved. Plans and predictions now use them.')
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }
  const add = async (e) => {
    e.preventDefault()
    if (form.content.trim().length < 2) return
    try {
      await memoryApi.add(form)
      setForm({ ...form, content: '' })
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }
  const pin = async (m) => { await memoryApi.update(m.id, { pinned: !m.pinned }).catch(() => {}); load() }
  const remove = async (m) => {
    if (!window.confirm('Forget this? The AI will no longer use it.')) return
    await memoryApi.remove(m.id).catch((e) => toast.error(errorMessage(e)))
    load()
  }

  const shown = (items || []).filter((m) => !filter || m.kind === filter)
  return (
    <>
      <div className="page-head">
        <div>
          <h1>AI Memory</h1>
          <p>Everything the AI remembers about you: preferences, decisions, requirements and previous plans. It is used in plans, answers and the agent. You control it: edit, pin or delete anything.</p>
        </div>
      </div>
      <div className="grid grid-main">
        <div className="card">
          <div className="card-head">
            <h2>What the AI remembers</h2>
            <select className="select" style={{ width: 160, height: 32 }} value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="">All kinds</option>
              {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </div>
          {items === null ? <div className="empty"><span className="spinner" /></div> : shown.length === 0 ? (
            <Empty icon={Brain} title="Nothing remembered yet" text="Approving plans, meeting decisions and your own notes appear here." />
          ) : shown.map((m) => (
            <div key={m.id} className="list-item">
              <span className={`badge ${m.kind === 'preference' ? 'accent' : m.kind === 'decision' ? 'dark' : ''}`}>{m.kind}</span>
              <div className="grow">
                <div className="title" style={{ whiteSpace: 'normal' }}>{m.key ? `${m.key === 'capacity_hours' ? 'Focused hours per day' : 'Day starts at'}: ${m.content}` : m.content}</div>
                <div className="sub">From {m.source} · {timeAgo(m.updated_at)}</div>
              </div>
              <button className="btn btn-ghost btn-icon" title={m.pinned ? 'Unpin' : 'Pin (always used first)'} onClick={() => pin(m)}>{m.pinned ? <PinOff size={14} /> : <Pin size={14} />}</button>
              <button className="btn btn-ghost btn-icon btn-danger" title="Forget" onClick={() => remove(m)}><Trash2 size={14} /></button>
            </div>
          ))}
        </div>
        <div className="grid" style={{ alignContent: 'start' }}>
          <form className="card card-pad" onSubmit={savePrefs}>
            <h3>Planning preferences</h3>
            <p className="small muted mt-8">Used by the daily plan, risk prediction and what-if simulator.</p>
            <div className="field mt-16"><label>Focused work hours per day</label><input type="number" step="0.5" min={0.5} max={16} className="input" value={prefs.capacity_hours} onChange={(e) => setPrefs({ ...prefs, capacity_hours: e.target.value })} placeholder="Automatic (from your pace)" /></div>
            <div className="field"><label>Work day starts at</label><input type="time" className="input" value={prefs.day_start} onChange={(e) => setPrefs({ ...prefs, day_start: e.target.value })} /></div>
            <button className="btn btn-primary"><Save size={15} /> Save preferences</button>
          </form>
          <form className="card card-pad" onSubmit={add}>
            <h3>Teach the AI something</h3>
            <div className="field mt-16"><label>Kind</label><select className="select" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></div>
            <div className="field"><label>Content</label><textarea className="textarea" rows={3} value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} placeholder="e.g. I study best in the morning; my guide wants weekly updates on Monday" maxLength={2000} /></div>
            <button className="btn"><Plus size={15} /> Remember</button>
          </form>
        </div>
      </div>
    </>
  )
}
