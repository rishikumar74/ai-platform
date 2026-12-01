import { useEffect, useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AlertTriangle, CalendarClock, CheckCircle2, Clock, FileText, Gauge, ListTodo, MessageSquareText, TrendingDown, TrendingUp } from 'lucide-react'
import { analyticsApi, errorMessage, intelApi } from '../api/client'
import { useLive } from '../context/LiveContext'
import { AiLabel, Confidence, RiskRow, pct } from '../components/Intel'
import { ActivityList, ForecastBadge, RiskBadge, StatCard } from '../components/Common'
import { formatDate } from '../utils'

// Chart colours (validated for colour-blind separation). Text always stays in neutral ink.
const C = { completed: '#2563eb', created: '#eb6834', ai: '#1baf7a', remaining: '#e5e5e5', pending: '#a3a3a3', grid: '#f0f0f0', axis: '#a3a3a3' }
const axisProps = { tick: { fontSize: 12, fill: '#737373' }, axisLine: false, tickLine: false }
const tooltipStyle = { contentStyle: { borderRadius: 8, border: '1px solid #e5e5e5', fontSize: 12, boxShadow: '0 4px 12px rgba(0,0,0,.08)' }, cursor: { fill: 'rgba(0,0,0,0.03)' } }

export default function Analytics() {
  const [data, setData] = useState(null)
  const [pred, setPred] = useState(null)
  const [activity, setActivity] = useState([])
  const [days, setDays] = useState(14)
  const [error, setError] = useState('')
  const [mc, setMc] = useState(null)
  const [stats, setStats] = useState(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    Promise.all([analyticsApi.summary(days), analyticsApi.activity(25), analyticsApi.predictions()])
      .then(([s, a, p]) => { setData(s); setActivity(a); setPred(p) })
      .catch((e) => setError(errorMessage(e)))
    intelApi.risk().then(setMc).catch(() => {})
    intelApi.priorities().then((p) => setStats({ ...p.stats, capacity: p.capacity_hours })).catch(() => {})
  }, [days, tick])
  useLive(['tasks', 'goals'], () => setTick((t) => t + 1), 1000)

  if (error) return <div className="alert error">{error}</div>
  if (!data || !pred) return <div className="loading-page"><span className="spinner" /></div>

  const t = data.tasks
  const ring = [{ name: 'Completed', value: t.completed }, { name: 'Remaining', value: t.pending }]
  const timeline = data.timeline.map((d) => ({ ...d, label: formatDate(d.date) }))
  const aiTypes = [
    { name: 'Document Q&A', value: data.ai.by_type.rag },
    { name: 'Semantic search', value: data.ai.by_type.search || 0 },
    { name: 'Task breakdown', value: data.ai.by_type.breakdown },
    { name: 'Agent runs', value: data.ai.by_type.agent },
    { name: 'Ask Nexus', value: data.ai.by_type.ask || 0 },
  ]

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Analytics</h1>
          <p>Progress on your tasks, knowledge base and AI usage.</p>
        </div>
        <div className="tabs">
          {[7, 14, 30].map((d) => (
            <button key={d} className={`tab ${days === d ? 'active' : ''}`} onClick={() => setDays(d)}>{d} days</button>
          ))}
        </div>
      </div>

      <div className="stats">
        <StatCard label="Total tasks" value={t.total} icon={ListTodo} />
        <StatCard label="Completed" value={t.completed} icon={CheckCircle2} tone="green" />
        <StatCard label="Pending" value={t.pending} icon={Clock} tone="amber" />
        <StatCard label="Overdue" value={t.overdue} icon={AlertTriangle} tone="red" />
        <StatCard label="Documents" value={data.documents.total} icon={FileText} note={`${data.documents.chunks} chunks`} />
        <StatCard label="AI queries" value={data.ai.total} icon={MessageSquareText} tone="accent" />
      </div>

      <div className="card mb-16">
        <div className="card-head">
          <div>
            <h2>Predictions</h2>
            <div className="sub">{pred.method}</div>
          </div>
        </div>
        <div className="stats" style={{ padding: '16px 20px 0', marginBottom: 0 }}>
          <StatCard
            label="Completion velocity"
            value={`${pred.velocity_per_week}/wk`}
            icon={pred.trend === 'down' ? TrendingDown : pred.trend === 'up' ? TrendingUp : Gauge}
            tone="accent"
            note={`${pred.completed_last_7} done this week vs ${pred.completed_prev_7} last week`}
          />
          <StatCard
            label="Backlog cleared by"
            value={pred.pending === 0 ? 'Done' : pred.forecast_clear_date ? formatDate(pred.forecast_clear_date) : 'n/a'}
            icon={CalendarClock}
            note={pred.pending === 0 ? 'No pending tasks' : pred.days_to_clear ? `${pred.pending} tasks, about ${pred.days_to_clear} days at current pace` : 'Complete a few tasks to get a forecast'}
          />
          <StatCard
            label="At risk of missing deadline"
            value={pred.risk_counts.high + pred.risk_counts.medium}
            icon={AlertTriangle}
            tone="red"
            note={`${pred.risk_counts.high} high, ${pred.risk_counts.medium} medium, ${pred.risk_counts.overdue} already overdue`}
          />
        </div>
        <div className="grid grid-main" style={{ padding: 20, gap: 20 }}>
          <div>
            <h3 className="mb-16">Deadline risk by task</h3>
            {pred.task_risks.length === 0 ? (
              <div className="muted small">No open tasks with deadlines.</div>
            ) : (
              <div className="table-wrap">
                <table className="table" style={{ border: '1px solid var(--line)', borderRadius: 9 }}>
                  <thead><tr><th>Task</th><th>Due</th><th>Risk</th><th>Why</th></tr></thead>
                  <tbody>
                    {pred.task_risks.map((r) => (
                      <tr key={r.task_id}>
                        <td style={{ fontWeight: 500, color: 'var(--black)' }}>{r.title}</td>
                        <td className="small muted" style={{ whiteSpace: 'nowrap' }}>{formatDate(r.deadline)}</td>
                        <td><RiskBadge risk={r.risk} /></td>
                        <td className="small muted">{r.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          <div>
            <h3 className="mb-16">Goal forecasts</h3>
            {pred.goals.length === 0 ? (
              <div className="muted small">No active goals yet.</div>
            ) : (
              pred.goals.map((g) => (
                <div key={g.goal_id} style={{ marginBottom: 14 }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span style={{ fontWeight: 500, color: 'var(--black)' }}>{g.title}</span>
                    <ForecastBadge forecast={g.forecast} />
                  </div>
                  <div className="progress mt-8"><div style={{ width: `${g.progress}%` }} /></div>
                  <div className="small muted mt-8">
                    {g.completed_tasks}/{g.total_tasks} tasks{g.days_left !== null ? ` · ${g.days_left} days to target` : ''}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {mc && (
        <div className="grid grid-main mb-16">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>Deadline risk probability <AiLabel /></h2>
                <div className="sub">{mc.method}</div>
              </div>
              <Confidence value={mc.confidence} />
            </div>
            <div className="risk-summary">
              <div><div className="v">{pct(mc.overall.p_any_late)}</div><div className="l">chance to miss at least one upcoming deadline</div></div>
              <div><div className="v">{mc.overall.expected_missed}</div><div className="l">expected missed deadlines</div></div>
              <div><div className="v">{mc.overall.already_overdue}</div><div className="l">already overdue</div></div>
            </div>
            {mc.tasks.length === 0 ? <div className="small muted" style={{ padding: 20 }}>No open tasks with deadlines.</div> : mc.tasks.slice(0, 10).map((r) => <RiskRow key={r.task_id} r={r} />)}
          </div>
          <div className="grid" style={{ alignContent: 'start' }}>
            <div className="card">
              <div className="card-head"><h2>Goal risk</h2></div>
              <div className="card-body">
                {mc.goals.length === 0 ? <div className="small muted">No active goals.</div> : mc.goals.map((g) => (
                  <div key={g.goal_id} style={{ marginBottom: 14 }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}><span style={{ fontWeight: 500 }}>{g.title}</span><b>{g.probability === null ? 'n/a' : pct(g.probability)}</b></div>
                    <div className="small muted mt-8">{g.reasons.join(' · ')}</div>
                    {g.expected_finish && <div className="small muted">Expected finish {formatDate(g.expected_finish)} · target {g.target_date ? formatDate(g.target_date) : 'none'}</div>}
                  </div>
                ))}
              </div>
            </div>
            {stats && (
              <div className="card">
                <div className="card-head"><h2>Estimation & workload</h2></div>
                <div className="card-body">
                  <div className="kv-row"><span>Actual vs estimated hours</span><b>{stats.ratio_samples >= 2 ? `${stats.estimate_ratio}x` : 'not enough data'}</b></div>
                  <div className="kv-row"><span>Estimate spread used in simulation</span><b>{Math.round(stats.estimate_sigma * 100)}%</b></div>
                  <div className="kv-row"><span>Tasks with actual hours logged</span><b>{stats.ratio_samples}</b></div>
                  <div className="kv-row"><span>Average completion time</span><b>{stats.avg_cycle_days ? `${stats.avg_cycle_days} days` : 'n/a'}</b></div>
                  <div className="kv-row"><span>Finished work, last 14 days</span><b>{stats.observed_hours_per_day} h/day</b></div>
                  <div className="kv-row"><span>Capacity used for planning</span><b>{stats.capacity} h/day</b></div>
                  <div className="small muted mt-8">Log actual hours on finished tasks: future estimates are scaled by how long your work really takes.</div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      <div className="grid grid-3 mb-16">
        <div className="card">
          <div className="card-head"><h2>Task completion</h2></div>
          <div className="card-body">
            <div className="ring-wrap" style={{ height: 200 }}>
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={ring} dataKey="value" innerRadius={62} outerRadius={82} startAngle={90} endAngle={-270} stroke="#fff" strokeWidth={2}>
                    <Cell fill={C.completed} />
                    <Cell fill={C.remaining} />
                  </Pie>
                  <Tooltip {...tooltipStyle} />
                </PieChart>
              </ResponsiveContainer>
              <div className="ring-center"><div><div className="v">{t.completion_rate}%</div><div className="l">completed</div></div></div>
            </div>
            <div className="legend" style={{ justifyContent: 'center' }}>
              <span><i style={{ background: C.completed }} />Completed {t.completed}</span>
              <span><i style={{ background: C.remaining }} />Remaining {t.pending}</span>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-head"><h2>Tasks by status</h2></div>
          <div className="card-body" style={{ height: 250 }}>
            <ResponsiveContainer>
              <BarChart data={data.by_status} margin={{ top: 10, right: 0, left: -24, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={C.grid} />
                <XAxis dataKey="name" {...axisProps} />
                <YAxis allowDecimals={false} {...axisProps} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="value" name="Tasks" fill={C.completed} radius={[4, 4, 0, 0]} maxBarSize={44} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <div className="card-head"><h2>Tasks by priority</h2></div>
          <div className="card-body" style={{ height: 250 }}>
            <ResponsiveContainer>
              <BarChart data={data.by_priority} margin={{ top: 10, right: 0, left: -24, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={C.grid} />
                <XAxis dataKey="name" {...axisProps} />
                <YAxis allowDecimals={false} {...axisProps} />
                <Tooltip {...tooltipStyle} />
                <Legend iconType="square" iconSize={10} wrapperStyle={{ fontSize: 12, color: '#737373' }} />
                <Bar dataKey="completed" name="Completed" stackId="a" fill={C.completed} stroke="#fff" strokeWidth={2} maxBarSize={44} />
                <Bar dataKey="pending" name="Pending" stackId="a" fill={C.pending} stroke="#fff" strokeWidth={2} radius={[4, 4, 0, 0]} maxBarSize={44} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid grid-main">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-head">
              <div><h2>Task activity</h2><div className="sub">Tasks created and completed per day</div></div>
            </div>
            <div className="card-body" style={{ height: 280 }}>
              <ResponsiveContainer>
                <LineChart data={timeline} margin={{ top: 10, right: 10, left: -24, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke={C.grid} />
                  <XAxis dataKey="label" {...axisProps} interval="preserveStartEnd" minTickGap={20} />
                  <YAxis allowDecimals={false} {...axisProps} />
                  <Tooltip {...tooltipStyle} cursor={{ stroke: '#d4d4d4' }} />
                  <Legend iconType="plainline" wrapperStyle={{ fontSize: 12, color: '#737373' }} />
                  <Line type="linear" dataKey="created" name="Created" stroke={C.created} strokeWidth={2} dot={false} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} />
                  <Line type="linear" dataKey="completed" name="Completed" stroke={C.completed} strokeWidth={2} dot={false} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div><h2>AI usage</h2><div className="sub">AI queries per day and by type</div></div>
            </div>
            <div className="card-body">
              <div style={{ height: 200 }}>
                <ResponsiveContainer>
                  <AreaChart data={timeline} margin={{ top: 10, right: 10, left: -24, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={C.grid} />
                    <XAxis dataKey="label" {...axisProps} interval="preserveStartEnd" minTickGap={20} />
                    <YAxis allowDecimals={false} {...axisProps} />
                    <Tooltip {...tooltipStyle} cursor={{ stroke: '#d4d4d4' }} />
                    <Area type="linear" dataKey="ai_queries" name="AI queries" stroke={C.ai} strokeWidth={2} fill={C.ai} fillOpacity={0.12} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              <div className="divider" />
              {aiTypes.map((a) => (
                <div key={a.name} className="row" style={{ marginBottom: 8 }}>
                  <span className="small" style={{ width: 120 }}>{a.name}</span>
                  <div className="progress" style={{ flex: 1 }}>
                    <div style={{ width: `${data.ai.total ? (a.value / data.ai.total) * 100 : 0}%`, background: C.ai }} />
                  </div>
                  <span className="small" style={{ width: 28, textAlign: 'right', fontWeight: 600 }}>{a.value}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="card" style={{ alignSelf: 'start' }}>
          <div className="card-head"><h2>Recent activity</h2></div>
          <div style={{ padding: '6px 0', maxHeight: 640, overflowY: 'auto' }}>
            <ActivityList items={activity} />
          </div>
        </div>
      </div>
    </>
  )
}
