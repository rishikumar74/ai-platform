import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, Bot, CalendarClock, CheckCircle2, Clock, Coffee, FileText, Lightbulb, ListTodo, MessageSquareText, Play, Plus, Radar, RefreshCw, Sparkles, Target, Zap } from 'lucide-react'
import { analyticsApi, docApi, errorMessage, goalApi, intelApi, taskApi } from '../api/client'
import { useLive, useLiveContext } from '../context/LiveContext'
import AskNexus from '../components/AskNexus'
import useAiActions from '../components/AiActions'
import { AiLabel, Confidence, PriorityChip, ProbBar, RiskPill, RiskRow, pct } from '../components/Intel'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { ActivityList, CheckBox, Deadline, Empty, ForecastBadge, PriorityBadge, StatCard } from '../components/Common'
import TaskFormModal from '../components/TaskFormModal'
import BreakdownModal from '../components/BreakdownModal'
import { formatBytes, formatDate, parseUtc, timeAgo } from '../utils'

const SEV_DOT = { critical: 'red', warning: 'amber', success: 'green', info: 'grey' }

export default function Dashboard() {
  const { user } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [stats, setStats] = useState(null)
  const [tasks, setTasks] = useState([])
  const [docs, setDocs] = useState([])
  const [activity, setActivity] = useState([])
  const [goals, setGoals] = useState([])
  const [error, setError] = useState('')
  const [modal, setModal] = useState(null)
  const [cc, setCc] = useState(null)
  const [plan, setPlan] = useState(null)
  const [changes, setChanges] = useState([])
  const { feed } = useLiveContext()

  const loadIntel = useCallback(async () => {
    try {
      const [c, p, ch] = await Promise.all([intelApi.commandCenter(), intelApi.dailyPlan(), intelApi.changes(48)])
      setCc(c)
      setPlan(p)
      setChanges(ch)
    } catch {
      /* the classic dashboard still works if the intelligence layer fails */
    }
  }, [])

  const load = useCallback(async () => {
    try {
      const [s, t, d, a, g] = await Promise.all([analyticsApi.summary(), taskApi.list({ status: 'pending' }), docApi.list(), analyticsApi.activity(20), goalApi.list()])
      setGoals(g.filter((x) => x.status === 'active'))
      setStats(s)
      setTasks(t)
      setDocs(d)
      setActivity(a)
      setError('')
    } catch (err) {
      setError(errorMessage(err))
    }
    loadIntel()
  }, [loadIntel])

  useEffect(() => { load() }, [load])
  // Real-time: refresh when anything relevant changes (here, in another tab, or by the AI monitor)
  useLive(['tasks', 'goals', 'documents', 'plans', 'notifications', 'memory'], load, 600)
  const ai = useAiActions(load)

  // "What changed": server history merged with live events that arrived since
  const changeFeed = useMemo(() => {
    const live = feed.filter((f) => !['semantic_search', 'rag_query', 'ai_ask', 'what_if', 'daily_plan_saved', 'agent_run', 'task_updated'].includes(f.kind))
    const all = [...live, ...changes]
    const seen = new Set()
    return all.filter((c) => {
      const k = `${c.title}|${String(c.created_at).slice(0, 19)}`
      if (seen.has(k)) return false
      seen.add(k)
      return true
    }).sort((a, b) => parseUtc(b.created_at) - parseUtc(a.created_at)).slice(0, 10)
  }, [feed, changes])

  const toggle = async (task) => {
    try {
      await taskApi.toggle(task.id)
      toast.success(`Completed "${task.title}"`)
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const aiActivity = activity.filter((a) => a.entity_type === 'ai').slice(0, 5)
  const focus = [...tasks]
    .sort((a, b) => (b.is_overdue - a.is_overdue) || ((a.deadline || '9999') > (b.deadline || '9999') ? 1 : -1))
    .slice(0, 6)

  if (error) return <div className="alert error">{error}</div>
  if (!stats) return <div className="loading-page"><span className="spinner" /></div>

  const t = stats.tasks
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{greeting}, {user.full_name.split(' ')[0]}</h1>
          <p>
            You have {t.pending} open task{t.pending === 1 ? '' : 's'}
            {t.overdue ? `, ${t.overdue} overdue` : ''} and {t.due_this_week} due this week.
          </p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => setModal('task')}><Plus size={16} /> New task</button>
          <button className="btn" onClick={() => setModal('breakdown')}><Sparkles size={16} /> AI breakdown</button>
          <button className="btn btn-primary" onClick={() => navigate('/agent')}><Bot size={16} /> Ask the agent</button>
        </div>
      </div>

      <div className="stats">
        <StatCard label="Total tasks" value={t.total} icon={ListTodo} note={`${t.in_progress} in progress`} />
        <StatCard label="Completed" value={t.completed} icon={CheckCircle2} tone="green" note={`${t.completion_rate}% completion`} />
        <StatCard label="Pending" value={t.pending} icon={Clock} tone="amber" note={`${t.due_this_week} due in 7 days`} />
        <StatCard label="Overdue" value={t.overdue} icon={AlertTriangle} tone="red" note={t.overdue ? 'Needs attention' : 'All on track'} />
        <StatCard label="Documents" value={stats.documents.total} icon={FileText} note={`${stats.documents.chunks} indexed chunks`} />
        <StatCard label="AI queries" value={stats.ai.total} icon={MessageSquareText} tone="accent" note={`${stats.ai.by_type.rag} document questions`} />
      </div>

      <AskNexus compact />

      {cc && <CommandCenter cc={cc} run={ai.run} onNewTask={() => setModal('breakdown')} navigate={navigate} />}

      <div className="grid grid-main mb-16">
        <div className="grid" style={{ alignContent: 'start' }}>
          <TodayPlan plan={plan} />
          <Recommendations recs={cc?.recommendations || []} run={ai.run} />
        </div>
        <div className="grid" style={{ alignContent: 'start' }}>
          <DeadlineRisk risk={cc?.deadline_risk} />
          <WhatChanged items={changeFeed} />
        </div>
      </div>

      <div className="grid grid-main">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-head">
              <div>
                <h2>Focus list</h2>
                <div className="sub">Overdue first, then nearest deadline</div>
              </div>
              <Link to="/tasks" className="btn btn-sm">All tasks</Link>
            </div>
            {focus.length === 0 ? (
              <Empty icon={CheckCircle2} title="Nothing pending" text="Create a task or let the AI break down a goal." />
            ) : (
              focus.map((task) => (
                <div key={task.id} className="list-item">
                  <CheckBox checked={false} onClick={() => toggle(task)} />
                  <div className="grow">
                    <div className="title">{task.title}</div>
                    <div className="task-meta">
                      <PriorityBadge priority={task.priority} />
                      <Deadline task={task} />
                      {task.subtasks.length > 0 && (
                        <span className="small muted">
                          {task.subtasks.filter((s) => s.status === 'completed').length}/{task.subtasks.length} subtasks
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Recent AI activity</h2>
                <div className="sub">Document questions, breakdowns and agent runs</div>
              </div>
              <Link to="/knowledge" className="btn btn-sm">Ask documents</Link>
            </div>
            {aiActivity.length === 0 ? (
              <Empty icon={Bot} title="No AI activity yet" text="Ask a question about your documents or run the agent." />
            ) : (
              aiActivity.map((a) => (
                <div key={a.id} className="list-item">
                  <div className="icon-box accent">{a.action === 'agent_run' ? <Bot size={16} /> : a.action === 'ai_breakdown' ? <Sparkles size={16} /> : <MessageSquareText size={16} />}</div>
                  <div className="grow">
                    <div className="title">{a.description}</div>
                    <div className="sub">{timeAgo(a.created_at)}</div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card card-pad">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2>Completion</h2>
              <span className="stat-value" style={{ margin: 0, fontSize: 22 }}>{t.completion_rate}%</span>
            </div>
            <div className="progress big mt-16"><div style={{ width: `${t.completion_rate}%` }} /></div>
            <div className="row small muted mt-8" style={{ justifyContent: 'space-between' }}>
              <span>{t.completed} done</span>
              <span>{t.pending} remaining</span>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Goal execution</h2>
                <div className="sub">Progress and AI-predicted risk of missing the target</div>
              </div>
              <Link to="/goals" className="btn btn-sm">All goals</Link>
            </div>
            {goals.length === 0 ? (
              <Empty icon={Target} title="No active goals" text="Group your tasks under a goal." />
            ) : (
              goals.slice(0, 4).map((g) => (
                <div key={g.id} className="goal-mini">
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span className="title" style={{ fontWeight: 500, color: 'var(--black)' }}>{g.title}</span>
                    <ForecastBadge forecast={g.forecast} />
                  </div>
                  <div className="row mt-8">
                    <div className="progress" style={{ flex: 1 }}><div style={{ width: `${g.progress}%` }} /></div>
                    <span className="small muted">{g.progress}%</span>
                  </div>
                  {(() => {
                    const gr = cc?.deadline_risk?.goals?.find((x) => x.goal_id === g.id)
                    if (!gr || gr.probability === null) return null
                    return (
                      <div className="row small mt-8" style={{ gap: 8 }}>
                        <span className="muted">Risk of missing target</span>
                        <ProbBar value={gr.probability} />
                        <b>{pct(gr.probability)}</b>
                        <div className="spacer" />
                        {gr.probability >= 0.3
                          ? <button className="btn btn-sm" onClick={() => ai.run({ type: 'replan_goal', goal_id: g.id })}><RefreshCw size={13} /> Replan</button>
                          : <button className="btn btn-sm" onClick={() => ai.run({ type: 'goal_plan', goal_id: g.id })}><Sparkles size={13} /> Plan</button>}
                      </div>
                    )
                  })()}
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <h2>Documents</h2>
              <Link to="/knowledge" className="btn btn-sm">Manage</Link>
            </div>
            {docs.length === 0 ? (
              <Empty icon={FileText} title="No documents" text="Upload PDF, TXT or DOCX files." />
            ) : (
              docs.slice(0, 4).map((d) => (
                <div key={d.id} className="list-item">
                  <div className="icon-box"><FileText size={16} /></div>
                  <div className="grow">
                    <div className="title">{d.filename}</div>
                    <div className="sub">{d.num_chunks} chunks · {formatBytes(d.size_bytes)}</div>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <h2>Recent activity</h2>
              <Link to="/analytics" className="btn btn-sm">Analytics</Link>
            </div>
            <div style={{ padding: '6px 0' }}>
              <ActivityList items={activity.slice(0, 6)} />
            </div>
          </div>
        </div>
      </div>

      {ai.element}
      {modal === 'task' && (
        <TaskFormModal onClose={() => setModal(null)} onSaved={() => { setModal(null); toast.success('Task created'); load() }} />
      )}
      {modal === 'breakdown' && (
        <BreakdownModal onClose={() => setModal(null)} onSaved={() => { setModal(null); toast.success('AI plan saved to your tasks'); load() }} />
      )}
    </>
  )
}


/* ------------------------------------------------------------------ AI Command Center */
function CommandCenter({ cc, run, onNewTask, navigate }) {
  const n = cc.next_action
  return (
    <div className="card cc mb-16">
      <div className="card-head">
        <div className="row" style={{ gap: 10 }}>
          <span className="cc-mark"><Zap size={16} /></span>
          <div>
            <h2>AI Command Center</h2>
            <div className="sub">{cc.headline}</div>
          </div>
        </div>
        <div className="row cc-actions" style={{ gap: 6, flexWrap: 'wrap' }}>
          <button className="btn btn-sm" onClick={() => navigate('/planner')}><CalendarClock size={14} /> Create plan</button>
          {n && n.status === 'todo' && <button className="btn btn-sm" onClick={() => run({ type: 'start_task', task_id: n.task_id })}><Play size={14} /> Start task</button>}
          <button className="btn btn-sm" onClick={() => run({ type: 'propose_reschedule' })}><RefreshCw size={14} /> Reschedule</button>
          <button className="btn btn-sm" onClick={onNewTask}><Sparkles size={14} /> Generate tasks</button>
          <button className="btn btn-sm btn-primary" onClick={() => navigate('/agent')}><Bot size={14} /> Ask AI</button>
        </div>
      </div>
      <div className="cc-grid">
        <div className="cc-cell">
          <div className="cc-label"><AlertTriangle size={13} /> Attention needed</div>
          {cc.attention.length === 0 ? <div className="small muted">Nothing urgent. Nice.</div> : cc.attention.map((a) => (
            <div key={a.task_id} className="cc-item">
              <span className={`sev-dot ${a.severity === 'critical' ? 'red' : 'amber'}`} />
              <div style={{ minWidth: 0 }}><div className="t ellipsis">{a.title}</div><div className="d">{a.detail}</div></div>
            </div>
          ))}
        </div>
        <div className="cc-cell cc-next">
          <div className="cc-label"><ArrowRight size={13} /> Recommended next action</div>
          {n ? (
            <>
              <div className="cc-next-title">{n.title}</div>
              <div className="row mt-8" style={{ gap: 6, flexWrap: 'wrap' }}>
                <PriorityChip p={n} />
                {n.deadline && <span className="badge">due {formatDate(n.deadline)}</span>}
                <span className="badge">{n.remaining_hours} h left</span>
              </div>
              <p className="small mt-8">{n.why}</p>
              <div className="row mt-8" style={{ gap: 8 }}>
                {n.status === 'todo' ? <button className="btn btn-sm btn-accent" onClick={() => run({ type: 'start_task', task_id: n.task_id })}><Play size={13} /> Start now</button> : <span className="badge accent">In progress</span>}
                <Confidence value={n.confidence} />
              </div>
              {cc.up_next?.length > 0 && <div className="small muted mt-8">Then: {cc.up_next.map((u) => u.title).join(' → ')}</div>}
            </>
          ) : <div className="small muted">No open work. Add a task or a goal.</div>}
        </div>
        <div className="cc-cell">
          <div className="cc-label"><Radar size={13} /> Deadline risk <AiLabel /></div>
          {cc.deadline_risk.tasks.length === 0 ? <div className="small muted">No upcoming deadline is at risk.</div> : cc.deadline_risk.tasks.slice(0, 4).map((r) => (
            <div key={r.task_id} className="cc-item">
              <div className="grow" style={{ minWidth: 0 }}><div className="t ellipsis">{r.title}</div><div className="d">due {formatDate(r.deadline)}</div></div>
              <RiskPill risk={r.risk} probability={r.probability} />
            </div>
          ))}
        </div>
        <div className="cc-cell">
          <div className="cc-label"><Zap size={13} /> Important changes (24 h)</div>
          {cc.changes.length === 0 ? <div className="small muted">No important changes.</div> : cc.changes.slice(0, 4).map((c, i) => (
            <div key={i} className="cc-item">
              <span className={`sev-dot ${SEV_DOT[c.severity]}`} />
              <div style={{ minWidth: 0 }}><div className="t ellipsis">{c.title}</div><div className="d">{timeAgo(c.created_at)}</div></div>
            </div>
          ))}
        </div>
        <div className="cc-cell">
          <div className="cc-label"><Lightbulb size={13} /> AI recommendations</div>
          {cc.recommendations.length === 0 ? <div className="small muted">No recommendations right now.</div> : cc.recommendations.slice(0, 3).map((r) => (
            <button key={r.id} className="cc-rec" onClick={() => run(r.action)} title={r.detail}>
              <span className="t">{r.title}</span>
              <span className="d">{r.action?.label} →</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

function TodayPlan({ plan }) {
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Today's AI plan</h2>
          <div className="sub">{plan ? `${plan.focus_hours} h of focused work${plan.saved ? ' · your saved plan' : ' · suggested'}` : 'Loading...'}</div>
        </div>
        <Link to="/planner" className="btn btn-sm">Edit plan</Link>
      </div>
      {!plan ? <div className="empty"><span className="spinner" /></div> : plan.blocks.length === 0 ? (
        <Empty icon={CalendarClock} title="Nothing to plan" text="No open, unblocked work left for today." />
      ) : (
        <div className="timeline">
          {plan.blocks.filter((b) => b.kind === 'task').slice(0, 6).map((b, i) => (
            <div key={i} className={`tl-item ${b.status === 'completed' ? 'done' : ''}`}>
              <span className="tl-time">{b.start}–{b.end}</span>
              <span className="tl-dot" />
              <span className="tl-title">{b.title}</span>
            </div>
          ))}
          {plan.blocks.some((b) => b.kind === 'break') && <div className="small muted" style={{ padding: '6px 20px 12px' }}><Coffee size={12} /> Breaks included</div>}
        </div>
      )}
    </div>
  )
}

function Recommendations({ recs, run }) {
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Recommendations</h2>
          <div className="sub">Proactive suggestions from your tasks, goals, documents and workload</div>
        </div>
      </div>
      {recs.length === 0 ? <Empty icon={Lightbulb} title="All clear" text="The AI has no suggestions right now." /> : recs.map((r) => (
        <div key={r.id} className="list-item rec-item">
          <div className={`icon-box ${r.severity === 'warning' ? 'amber' : 'accent'}`}><Lightbulb size={16} /></div>
          <div className="grow">
            <div className="title">{r.title}</div>
            <div className="sub">{r.detail}</div>
          </div>
          {r.action && <button className="btn btn-sm" onClick={() => run(r.action)}>{r.action.label}</button>}
        </div>
      ))}
    </div>
  )
}

function DeadlineRisk({ risk }) {
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Deadline risk</h2>
          <div className="sub">Probability of missing each deadline <AiLabel /></div>
        </div>
        <Link to="/what-if" className="btn btn-sm">What-if</Link>
      </div>
      {!risk ? <div className="empty"><span className="spinner" /></div> : (
        <>
          <div className="risk-summary">
            <div><div className="v">{pct(risk.overall.p_any_late)}</div><div className="l">chance to miss at least one upcoming deadline</div></div>
            <div><div className="v">{risk.overall.already_overdue}</div><div className="l">already overdue</div></div>
          </div>
          {risk.tasks.length === 0 ? <div className="small muted" style={{ padding: '0 20px 16px' }}>No deadline is at risk.</div> : risk.tasks.map((r) => <RiskRow key={r.task_id} r={r} />)}
          <div className="small muted" style={{ padding: '10px 20px 14px' }} title={risk.method}>Monte Carlo simulation of your workload · <Confidence value={risk.confidence} /></div>
        </>
      )}
    </div>
  )
}

function WhatChanged({ items }) {
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>What changed</h2>
          <div className="sub">Live: updates as it happens, no refresh needed</div>
        </div>
        <span className="live-badge"><span className="pulse" /> Live</span>
      </div>
      <div style={{ padding: '6px 0' }}>
        {items.length === 0 ? <Empty title="Nothing new" text="Changes from you and the AI appear here instantly." /> : items.map((c, i) => (
          <div key={`${c.title}-${i}`} className={`activity-item ${c.live ? 'flash' : ''}`}>
            <div className="dotline"><span className={`d sev-${c.severity || 'info'}`} /></div>
            <div style={{ minWidth: 0 }}>
              <div className="txt">{c.title}</div>
              {c.detail && <div className="when" style={{ color: 'var(--text)' }}>{c.detail}</div>}
              <div className="when">{c.source === 'ai' ? 'AI · ' : ''}{timeAgo(c.created_at)}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
