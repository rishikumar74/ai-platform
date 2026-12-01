import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowDown, ArrowUp, CalendarClock, CheckCircle2, Coffee, GraduationCap, Plus, RefreshCw, Save, Sparkles, Trash2, TrendingDown, TrendingUp, Minus } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import ReactMarkdown from 'react-markdown'
import { errorMessage, intelApi, taskApi } from '../api/client'
import { useToast } from '../context/ToastContext'
import { useLive } from '../context/LiveContext'
import { Empty } from '../components/Common'
import useAiActions from '../components/AiActions'
import { AiLabel, Confidence, RiskPill } from '../components/Intel'
import { formatDate } from '../utils'

const TABS = [
  { key: 'today', label: "Today's plan", icon: CalendarClock },
  { key: 'week', label: 'Weekly review', icon: GraduationCap },
  { key: 'coach', label: 'Progress coach', icon: Sparkles },
]

export default function Planner() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'today'
  return (
    <>
      <div className="page-head">
        <div>
          <h1>AI Planner</h1>
          <p>A time-blocked plan for today, an honest weekly review and a coach that compares what you planned with what you did.</p>
        </div>
        <div className="tabs">
          {TABS.map((t) => (
            <button key={t.key} className={`tab ${tab === t.key ? 'active' : ''}`} onClick={() => setParams({ tab: t.key })}>
              <t.icon size={14} /> {t.label}
            </button>
          ))}
        </div>
      </div>
      {tab === 'today' && <Today />}
      {tab === 'week' && <Week />}
      {tab === 'coach' && <Coach />}
    </>
  )
}

/* ------------------------------------------------------------------ Today (editable) */
function Today() {
  const toast = useToast()
  const [plan, setPlan] = useState(null)
  const [blocks, setBlocks] = useState([])
  const [dirty, setDirty] = useState(false)
  const [tasks, setTasks] = useState([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const apply = (p) => {
    setPlan(p)
    setBlocks(p.blocks)
    setDirty(false)
  }
  const load = useCallback(() => intelApi.dailyPlan().then(apply).catch((e) => setError(errorMessage(e))), [])
  useEffect(() => {
    load()
    taskApi.list({ status: 'pending' }).then((ts) => setTasks(ts.flatMap((t) => [t, ...t.subtasks.filter((s) => s.status !== 'completed')]))).catch(() => {})
  }, [load])
  // live: tick off blocks when tasks are completed elsewhere (only when not editing)
  useLive(['tasks'], () => { if (!dirty) load() })

  const edit = (i, key, value) => {
    setBlocks(blocks.map((b, idx) => (idx === i ? { ...b, [key]: value } : b)))
    setDirty(true)
  }
  const move = (i, d) => {
    const j = i + d
    if (j < 0 || j >= blocks.length) return
    const next = [...blocks]
    // swap contents but keep the time slots, so the day stays in order
    const a = { ...next[i] }, b = { ...next[j] }
    next[i] = { ...b, start: a.start, end: a.end }
    next[j] = { ...a, start: b.start, end: b.end }
    setBlocks(next)
    setDirty(true)
  }
  const remove = (i) => { setBlocks(blocks.filter((_, idx) => idx !== i)); setDirty(true) }
  const add = (taskId) => {
    const last = blocks[blocks.length - 1]
    const start = last ? last.end : plan?.day_start || '09:00'
    const [h, m] = start.split(':').map(Number)
    const end = `${String(Math.min(h + 1, 23)).padStart(2, '0')}:${String(m).padStart(2, '0')}`
    const t = tasks.find((x) => String(x.id) === String(taskId))
    setBlocks([...blocks, { start, end, kind: taskId === 'break' ? 'break' : 'task', task_id: t?.id || null, title: t ? t.title : taskId === 'break' ? 'Break' : 'Focus block', reason: 'Added by you' }])
    setDirty(true)
  }

  const save = async () => {
    setBusy('save')
    try {
      apply(await intelApi.saveDaily({ blocks: blocks.map(({ start, end, kind, task_id, title, hours, reason }) => ({ start, end, kind, task_id, title, hours, reason })) }))
      toast.success("Today's plan saved")
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy('')
    }
  }
  const regenerate = async () => {
    if (dirty && !window.confirm('Discard your edits and let the AI plan again?')) return
    setBusy('regen')
    try {
      apply(await intelApi.regenerateDaily())
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy('')
    }
  }
  const complete = async (b) => {
    try {
      await taskApi.toggle(b.task_id)
      toast.success(`Completed "${b.title}"`)
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  if (error) return <div className="alert error">{error}</div>
  if (!plan) return <div className="loading-page"><span className="spinner" /></div>
  return (
    <div className="grid grid-main">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>{formatDate(plan.date, { weekday: 'long' })}</h2>
            <div className="sub">{plan.saved ? `Your saved plan${dirty ? ' (unsaved changes)' : ''}` : 'Suggested by the AI. Edit anything, then save.'}</div>
          </div>
          <div className="row" style={{ gap: 6 }}>
            <button className="btn btn-sm" onClick={regenerate} disabled={!!busy}>{busy === 'regen' ? <span className="spinner" /> : <RefreshCw size={14} />} Re-plan</button>
            <button className="btn btn-sm btn-primary" onClick={save} disabled={!!busy || (!dirty && plan.saved)}>{busy === 'save' ? <span className="spinner" /> : <Save size={14} />} Save plan</button>
          </div>
        </div>
        {blocks.length === 0 ? (
          <Empty icon={CalendarClock} title="Nothing to schedule" text="No open, unblocked tasks. Add tasks or add a block below." />
        ) : (
          <div className="blocks">
            {blocks.map((b, i) => (
              <div key={i} className={`block ${b.kind} ${b.status === 'completed' ? 'done' : ''}`}>
                <div className="block-time">
                  <input type="time" value={b.start} onChange={(e) => edit(i, 'start', e.target.value)} />
                  <input type="time" value={b.end} onChange={(e) => edit(i, 'end', e.target.value)} />
                </div>
                <div className="grow" style={{ minWidth: 0 }}>
                  <div className="row" style={{ gap: 6 }}>
                    {b.kind === 'break' ? <Coffee size={14} className="muted" /> : b.status === 'completed' ? <CheckCircle2 size={15} style={{ color: 'var(--green)' }} /> : null}
                    <input className="block-title" value={b.title} onChange={(e) => edit(i, 'title', e.target.value)} />
                  </div>
                  {b.reason && b.kind === 'task' && <div className="small muted block-why">{b.reason}</div>}
                </div>
                <div className="row" style={{ gap: 2 }}>
                  {b.kind === 'task' && b.task_id && b.status !== 'completed' && (
                    <button className="btn btn-ghost btn-icon" title="Mark task done" onClick={() => complete(b)}><CheckCircle2 size={15} /></button>
                  )}
                  <button className="btn btn-ghost btn-icon" title="Move up" onClick={() => move(i, -1)}><ArrowUp size={14} /></button>
                  <button className="btn btn-ghost btn-icon" title="Move down" onClick={() => move(i, 1)}><ArrowDown size={14} /></button>
                  <button className="btn btn-ghost btn-icon btn-danger" title="Remove" onClick={() => remove(i)}><Trash2 size={14} /></button>
                </div>
              </div>
            ))}
          </div>
        )}
        <div className="row" style={{ padding: '12px 20px 16px', gap: 8 }}>
          <Plus size={15} className="muted" />
          <select className="select" style={{ maxWidth: 360 }} value="" onChange={(e) => e.target.value && add(e.target.value)}>
            <option value="">Add a block...</option>
            <option value="break">Break</option>
            <option value="free">Free focus block</option>
            {tasks.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
        </div>
      </div>
      <div className="grid" style={{ alignContent: 'start' }}>
        <div className="card card-pad">
          <h3>How this plan was made</h3>
          <p className="small mt-8">{plan.rationale}</p>
          <div className="small muted mt-8">Change your daily hours and start time in <Link to="/memory">AI Memory</Link>.</div>
        </div>
        {plan.later?.length > 0 && (
          <div className="card">
            <div className="card-head"><h3>If you have time</h3></div>
            {plan.later.map((l) => (
              <div key={l.task_id} className="list-item"><div className="grow"><div className="title">{l.title}</div><div className="sub">AI priority {l.score}{l.deadline ? ` · due ${formatDate(l.deadline)}` : ''}</div></div></div>
            ))}
          </div>
        )}
        {plan.blocked?.length > 0 && (
          <div className="card">
            <div className="card-head"><h3>Blocked (left out)</h3></div>
            {plan.blocked.map((l) => (
              <div key={l.task_id} className="list-item"><div className="grow"><div className="title">{l.title}</div><div className="sub">Waiting on {l.blocked_by.map((b) => `"${b.title}"`).join(', ')}</div></div></div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ Weekly review */
function Week() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { intelApi.weeklyReview().then(setData).catch((e) => setError(errorMessage(e))) }, [])
  if (error) return <div className="alert error">{error}</div>
  if (!data) return <div className="loading-page"><span className="spinner" /><span className="muted small" style={{ marginLeft: 10 }}>Reviewing your week...</span></div>
  const Trend = data.trend === 'up' ? TrendingUp : data.trend === 'down' ? TrendingDown : Minus
  const chart = data.per_day.map((d) => ({ ...d, label: formatDate(d.date, { weekday: 'short' }) }))
  return (
    <>
      <div className="card mb-16">
        <div className="card-head">
          <div>
            <h2>Week of {formatDate(data.period_start)} – {formatDate(data.period_end)}</h2>
            <div className="sub">{data.llm_used ? 'Narrative written by the LLM from the facts below' : 'Computed from your data'}</div>
          </div>
          <span className={`badge ${data.trend === 'up' ? 'green' : data.trend === 'down' ? 'red' : ''}`}><Trend size={12} /> {data.completed.length} done (last week {data.completed_previous_week})</span>
        </div>
        <div className="card-body answer"><ReactMarkdown>{data.narrative}</ReactMarkdown></div>
      </div>
      <div className="stats">
        <div className="card stat"><div className="stat-top">Completed</div><div className="stat-value">{data.completed.length}</div><div className="stat-note">about {data.hours_completed} h of work</div></div>
        <div className="card stat"><div className="stat-top">Overdue now</div><div className="stat-value">{data.overdue.length}</div></div>
        <div className="card stat"><div className="stat-top">Missed deadlines</div><div className="stat-value">{data.missed_deadlines.length}</div><div className="stat-note">due this week, finished late or not at all</div></div>
        <div className="card stat"><div className="stat-top">Estimate accuracy</div><div className="stat-value">{data.ratio_samples >= 2 ? `${data.estimate_ratio}x` : 'n/a'}</div><div className="stat-note">{data.ratio_samples >= 2 ? `actual / estimated hours, ${data.ratio_samples} tasks` : 'log actual hours on finished tasks'}</div></div>
      </div>
      <div className="grid grid-main">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-head"><h2>Patterns detected</h2><AiLabel text="AI analysis" /></div>
            {data.patterns.length === 0 ? <Empty title="No strong patterns yet" text="Patterns appear after a few weeks of data." /> : data.patterns.map((p, i) => (
              <div key={i} className="list-item"><div className="icon-box accent"><Sparkles size={15} /></div><div className="grow"><div className="title" style={{ whiteSpace: 'normal' }}>{p.text}</div><div className="sub">Based on: {p.evidence}</div></div></div>
            ))}
          </div>
          <div className="card">
            <div className="card-head"><h2>Recommendations for next week</h2></div>
            <div className="card-body">{data.recommendations.length ? <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>{data.recommendations.map((r, i) => <li key={i} style={{ marginBottom: 6 }}>{r}</li>)}</ol> : <span className="muted small">Keep going as you are.</span>}</div>
          </div>
          <div className="card">
            <div className="card-head"><h2>Completed per day</h2></div>
            <div className="card-body" style={{ height: 200 }}>
              <ResponsiveContainer>
                <BarChart data={chart} margin={{ top: 6, right: 0, left: -24, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke="#f0f0f0" />
                  <XAxis dataKey="label" tick={{ fontSize: 12, fill: '#737373' }} axisLine={false} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: '#737373' }} axisLine={false} tickLine={false} />
                  <Tooltip />
                  <Bar dataKey="completed" name="Completed" fill="#2563eb" radius={[4, 4, 0, 0]} maxBarSize={36} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-head"><h3>Accomplishments</h3></div>
            {data.accomplishments.length ? data.accomplishments.map((a, i) => <div key={i} className="list-item"><CheckCircle2 size={15} style={{ color: 'var(--green)' }} /><div className="grow title">{a}</div></div>) : <Empty title="Nothing completed this week" />}
          </div>
          <div className="card">
            <div className="card-head"><h3>Goal progress</h3></div>
            {data.goals.map((g) => (
              <div key={g.goal_id} className="goal-mini">
                <div className="row" style={{ justifyContent: 'space-between' }}><span style={{ fontWeight: 500 }}>{g.title}</span><RiskPill risk={g.risk} probability={g.probability} /></div>
                <div className="row mt-8"><div className="progress" style={{ flex: 1 }}><div style={{ width: `${g.progress}%` }} /></div><span className="small muted">{g.progress}%</span></div>
                <div className="small muted mt-8">{g.completed_this_week} tasks completed this week</div>
              </div>
            ))}
          </div>
          <div className="card">
            <div className="card-head"><h3>Bottlenecks</h3></div>
            {data.bottlenecks.length ? data.bottlenecks.map((b) => <div key={b.task_id} className="list-item"><div className="grow"><div className="title">{b.title}</div><div className="sub">{b.detail}{b.overdue ? ' · overdue' : ''}</div></div></div>) : <Empty title="No bottlenecks" />}
          </div>
          {data.missed_deadlines.length > 0 && (
            <div className="card">
              <div className="card-head"><h3>Missed deadlines</h3></div>
              {data.missed_deadlines.map((m) => <div key={m.task_id} className="list-item"><div className="grow"><div className="title">{m.title}</div><div className="sub">due {formatDate(m.deadline)} · {m.status === 'completed' ? 'finished late' : 'still open'}</div></div></div>)}
            </div>
          )}
        </div>
      </div>
    </>
  )
}

/* ------------------------------------------------------------------ Coach */
function Coach() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => intelApi.coach().then(setData).catch((e) => setError(errorMessage(e))), [])
  useEffect(() => { load() }, [load])
  useLive(['tasks', 'plans'], load)
  const ai = useAiActions(load)
  if (error) return <div className="alert error">{error}</div>
  if (!data) return <div className="loading-page"><span className="spinner" /></div>
  const maxH = Math.max(...data.workload.map((d) => d.cumulative_need), ...data.workload.map((d) => d.cumulative_capacity), 1)
  return (
    <div className="grid grid-main">
      <div className="grid" style={{ alignContent: 'start' }}>
        <div className={`card card-pad coach-head ${data.status}`}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2>{data.status === 'on_track' ? 'You are on track' : 'You are falling behind'}</h2>
            <div className="row" style={{ gap: 8 }}><AiLabel /><Confidence value={data.confidence} /></div>
          </div>
          <p className="small mt-8">{data.summary}</p>
        </div>
        <div className="card">
          <div className="card-head"><h2>Suggested adjustments</h2></div>
          {data.suggestions.map((s, i) => (
            <div key={i} className="list-item rec-item">
              <div className="icon-box accent"><Sparkles size={15} /></div>
              <div className="grow"><div className="title">{s.title}</div><div className="sub">{s.detail}</div></div>
              {s.action && <button className="btn btn-sm" onClick={() => ai.run(s.action)}>{{ propose_reschedule: 'Review new dates', start_task: 'Switch to it', breakdown: 'Split with AI', what_if: 'Try what-if', regenerate_daily: 'Re-plan today' }[s.action.type] || 'Do it'}</button>}
            </div>
          ))}
        </div>
        <div className="card">
          <div className="card-head"><div><h2>Workload vs capacity (next 7 days)</h2><div className="sub">Cumulative hours due (incl. overdue) vs hours available at {data.capacity_hours} h/day</div></div></div>
          <div className="card-body">
            {data.workload.map((d) => (
              <div key={d.date} className="wl-row">
                <span className="wl-day">{formatDate(d.date, { weekday: 'short' })}</span>
                <div className="wl-bars">
                  <span className={`wl-need ${d.overloaded ? 'over' : ''}`} style={{ width: `${(d.cumulative_need / maxH) * 100}%` }} />
                  <span className="wl-cap" style={{ width: `${(d.cumulative_capacity / maxH) * 100}%` }} />
                </div>
                <span className="small" style={{ width: 110, textAlign: 'right' }}>{d.cumulative_need} / {d.cumulative_capacity} h</span>
              </div>
            ))}
            <div className="legend mt-8"><span><i style={{ background: 'var(--accent)' }} />Work due</span><span><i style={{ background: 'var(--line)' }} />Capacity</span><span><i style={{ background: 'var(--red)' }} />Overloaded</span></div>
          </div>
        </div>
      </div>
      <div className="grid" style={{ alignContent: 'start' }}>
        <div className="card">
          <div className="card-head"><h3>Planned vs actual</h3></div>
          {!data.plan_check ? (
            <Empty icon={CalendarClock} title="No saved plan yet" text="Save a daily plan; the coach will compare it with what you actually finished." />
          ) : (
            <div className="card-body">
              <div className="small muted">{formatDate(data.plan_check.date, { weekday: 'long' })}</div>
              <div className="stat-value" style={{ marginTop: 4 }}>{Math.round(data.plan_check.adherence * 100)}%</div>
              <div className="small muted">{data.plan_check.done_tasks} of {data.plan_check.planned_tasks} planned tasks done · {data.plan_check.done_hours} of {data.plan_check.planned_hours} h</div>
              {data.plan_check.not_done.length > 0 && (
                <>
                  <div className="small mt-16"><b>Not done yet</b></div>
                  <ul className="small" style={{ paddingLeft: 18 }}>{data.plan_check.not_done.map((t) => <li key={t.task_id}>{t.title}</li>)}</ul>
                </>
              )}
            </div>
          )}
        </div>
        <div className="card card-pad">
          <h3>Your pace</h3>
          <div className="stat-value">{data.pace_hours_per_day} h/day</div>
          <div className="small muted">of finished work over the last 14 days (estimated hours of completed tasks)</div>
        </div>
      </div>
      {ai.element}
    </div>
  )
}
