import { useEffect, useState } from 'react'
import { ArrowRight, FlaskConical, Play } from 'lucide-react'
import { errorMessage, goalApi, intelApi } from '../api/client'
import { AiLabel, Confidence, ProbBar, pct } from '../components/Intel'
import { Empty } from '../components/Common'
import { formatDate } from '../utils'

const SCENARIOS = [
  { type: 'delay_task', label: 'Delay a task', help: 'Start a task N days later' },
  { type: 'change_hours', label: 'Change daily hours', help: 'Work more or fewer focused hours per day' },
  { type: 'skip_task', label: 'Skip a task', help: 'Drop a task completely' },
  { type: 'move_deadline', label: 'Move a deadline', help: 'Move one task deadline earlier or later' },
  { type: 'move_goal', label: 'Move a goal date', help: 'Move a goal target date' },
  { type: 'add_task', label: 'Add new work', help: 'What if a new task lands on you?' },
]

export default function WhatIf() {
  const [type, setType] = useState('delay_task')
  const [tasks, setTasks] = useState([])
  const [goals, setGoals] = useState([])
  const [risk, setRisk] = useState(null)
  const [form, setForm] = useState({ task_id: '', goal_id: '', days: 2, hours_per_day: 3, title: 'New assignment', hours: 4, deadline_days: 3, priority: 'high' })
  const [res, setRes] = useState(null)
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    intelApi.priorities().then((p) => {
      setTasks(p.tasks)
      setForm((f) => ({ ...f, task_id: f.task_id || (p.tasks.find((t) => t.days_left !== null && t.days_left >= 0) || p.tasks[0])?.task_id || '', hours_per_day: Math.max(1, Math.round(p.capacity_hours - 1)) }))
    }).catch((e) => setError(errorMessage(e)))
    goalApi.list().then((g) => {
      const act = g.filter((x) => x.status === 'active' && x.target_date)
      setGoals(act)
      setForm((f) => ({ ...f, goal_id: act[0]?.id || '' }))
    }).catch(() => {})
    intelApi.risk().then(setRisk).catch(() => {})
  }, [])

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const run = async (e) => {
    e?.preventDefault()
    setLoading(true)
    setError('')
    const body = { type }
    if (['delay_task', 'skip_task', 'move_deadline'].includes(type)) body.task_id = Number(form.task_id)
    if (['delay_task', 'move_deadline', 'move_goal'].includes(type)) body.days = Number(form.days)
    if (type === 'move_goal') body.goal_id = Number(form.goal_id)
    if (type === 'change_hours') body.hours_per_day = Number(form.hours_per_day)
    if (type === 'add_task') Object.assign(body, { title: form.title, hours: Number(form.hours), deadline_days: Number(form.deadline_days), priority: form.priority })
    try {
      const r = await intelApi.whatIf(body)
      setRes(r)
      setHistory((h) => [r, ...h].slice(0, 6))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const taskSelect = (
    <div className="field">
      <label>Task</label>
      <select className="select" value={form.task_id} onChange={set('task_id')}>
        {tasks.map((t) => <option key={t.task_id} value={t.task_id}>{t.title}{t.deadline ? ` (due ${formatDate(t.deadline)})` : ''}</option>)}
      </select>
    </div>
  )

  return (
    <>
      <div className="page-head">
        <div>
          <h1>What-If Simulator</h1>
          <p>Test a change before you make it. The same Monte Carlo model that predicts your deadline risk replays your workload with the change applied.</p>
        </div>
      </div>
      <div className="grid grid-main">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-head"><h2>Scenario</h2></div>
            <div className="card-body">
              <div className="scenario-grid">
                {SCENARIOS.map((s) => (
                  <button key={s.type} type="button" className={`scenario ${type === s.type ? 'active' : ''}`} onClick={() => setType(s.type)}>
                    <b>{s.label}</b><span>{s.help}</span>
                  </button>
                ))}
              </div>
              <form onSubmit={run} className="mt-16">
                {['delay_task', 'skip_task', 'move_deadline'].includes(type) && taskSelect}
                {type === 'move_goal' && (
                  <div className="field"><label>Goal</label>
                    <select className="select" value={form.goal_id} onChange={set('goal_id')}>{goals.map((g) => <option key={g.id} value={g.id}>{g.title} (target {formatDate(g.target_date)})</option>)}</select>
                  </div>
                )}
                {['delay_task', 'move_deadline', 'move_goal'].includes(type) && (
                  <div className="field"><label>{type === 'delay_task' ? 'Delay by (days)' : 'Move by (days, negative = earlier)'}</label>
                    <input type="number" className="input" value={form.days} min={type === 'delay_task' ? 1 : -60} max={120} onChange={set('days')} />
                  </div>
                )}
                {type === 'change_hours' && (
                  <div className="field"><label>Focused hours per day</label>
                    <input type="number" step="0.5" className="input" value={form.hours_per_day} min={0.5} max={16} onChange={set('hours_per_day')} />
                    <span className="hint">Current: {risk?.capacity_hours} h/day ({risk?.capacity_source})</span>
                  </div>
                )}
                {type === 'add_task' && (
                  <>
                    <div className="field"><label>Title</label><input className="input" value={form.title} onChange={set('title')} /></div>
                    <div className="row">
                      <div className="field"><label>Effort (hours)</label><input type="number" step="0.5" className="input" value={form.hours} onChange={set('hours')} /></div>
                      <div className="field"><label>Due in (days)</label><input type="number" className="input" value={form.deadline_days} onChange={set('deadline_days')} /></div>
                      <div className="field"><label>Priority</label><select className="select" value={form.priority} onChange={set('priority')}><option>high</option><option>medium</option><option>low</option></select></div>
                    </div>
                  </>
                )}
                {error && <div className="alert error">{error}</div>}
                <button className="btn btn-primary" disabled={loading || (tasks.length === 0 && type !== 'change_hours' && type !== 'add_task')}>
                  {loading ? <span className="spinner" /> : <Play size={15} />} Simulate
                </button>
              </form>
            </div>
          </div>

          {res && <Result res={res} />}
        </div>

        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card card-pad">
            <h3>Current situation <AiLabel /></h3>
            {risk ? (
              <>
                <div className="row mt-16" style={{ gap: 10 }}><span className="stat-value" style={{ margin: 0 }}>{pct(risk.overall.p_any_late)}</span><span className="small muted">chance to miss at least one upcoming deadline</span></div>
                <div className="small muted mt-8">{risk.overall.already_overdue} already overdue · {risk.capacity_hours} h/day · estimates run {risk.estimate_ratio}x</div>
                {risk.goals.filter((g) => g.probability !== null).map((g) => (
                  <div key={g.goal_id} className="row mt-8 small" style={{ gap: 8 }}><span className="grow ellipsis">{g.title}</span><ProbBar value={g.probability} /><b>{pct(g.probability)}</b></div>
                ))}
              </>
            ) : <div className="spinner" />}
            <p className="small muted mt-16">{risk?.method}</p>
          </div>
          {history.length > 1 && (
            <div className="card">
              <div className="card-head"><h3>Compared scenarios</h3></div>
              {history.map((h, i) => (
                <div key={i} className="list-item">
                  <div className="grow"><div className="title" style={{ whiteSpace: 'normal' }}>{h.description}</div><div className="sub">{h.focus_label}: {pct(h.before)} → {pct(h.after)}</div></div>
                  <span className={`badge ${h.verdict === 'recommended' ? 'green' : h.verdict === 'not_recommended' ? 'red' : ''}`}>{h.verdict.replace('_', ' ')}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  )
}

function Result({ res }) {
  const up = res.after > res.before
  return (
    <div className="card">
      <div className="card-head">
        <div><h2>Result</h2><div className="sub">{res.description}</div></div>
        <div className="row" style={{ gap: 8 }}><AiLabel /><Confidence value={res.confidence} /></div>
      </div>
      <div className="card-body">
        <div className="compare">
          <div className="cmp-box"><div className="l">Now</div><div className="v">{pct(res.before)}</div><ProbBar value={res.before} /></div>
          <ArrowRight size={22} className="muted" />
          <div className={`cmp-box ${up ? 'worse' : res.after < res.before ? 'better' : ''}`}><div className="l">With this change</div><div className="v">{pct(res.after)}</div><ProbBar value={res.after} /></div>
        </div>
        <div className="small muted mt-8" style={{ textAlign: 'center' }}>{res.focus_label}</div>
        <div className={`alert mt-16 ${res.verdict === 'recommended' ? 'success' : res.verdict === 'not_recommended' ? 'error' : ''}`}><b>Recommendation:</b> {res.recommendation}</div>
        <div className="row small mt-8" style={{ gap: 16, flexWrap: 'wrap' }}>
          <span>Any deadline missed: <b>{pct(res.overall_before.p_any_late)} → {pct(res.overall_after.p_any_late)}</b></span>
          <span>Expected misses: <b>{res.overall_before.expected_missed} → {res.overall_after.expected_missed}</b></span>
        </div>
        {res.changes.length > 0 ? (
          <div className="table-wrap mt-16">
            <table className="table" style={{ border: '1px solid var(--line)', borderRadius: 9 }}>
              <thead><tr><th>Task</th><th>Risk now</th><th>With change</th></tr></thead>
              <tbody>
                {res.changes.map((c) => (
                  <tr key={c.task_id}>
                    <td style={{ fontWeight: 500 }}>{c.title}</td>
                    <td>{pct(c.before)}</td>
                    <td style={{ color: c.removed ? 'var(--muted)' : (c.after ?? 0) > (c.before ?? 0) ? 'var(--red)' : 'var(--green)', fontWeight: 600 }}>{c.removed ? 'dropped' : pct(c.after)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty icon={FlaskConical} title="No task changes noticeably" />}
        <p className="small muted mt-16">{res.method}</p>
      </div>
    </div>
  )
}
