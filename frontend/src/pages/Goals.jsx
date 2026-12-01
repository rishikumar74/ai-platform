import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CalendarDays, CheckCircle2, ListChecks, ListTodo, Pencil, Plus, RefreshCw, RotateCcw, Sparkles, Target, Trash2 } from 'lucide-react'
import { errorMessage, goalApi, intelApi, planApi } from '../api/client'
import { useLive } from '../context/LiveContext'
import Modal from '../components/Modal'
import { AiLabel, ProbBar, ProposalCard, pct } from '../components/Intel'
import { useToast } from '../context/ToastContext'
import { Empty, ForecastBadge } from '../components/Common'
import GoalFormModal from '../components/GoalFormModal'
import BreakdownModal from '../components/BreakdownModal'
import { formatDate } from '../utils'

function daysText(n) {
  if (n === null || n === undefined) return 'No target date'
  if (n < 0) return `${-n} day${n === -1 ? '' : 's'} past target`
  if (n === 0) return 'Target is today'
  return `${n} day${n === 1 ? '' : 's'} left`
}

export default function Goals() {
  const toast = useToast()
  const navigate = useNavigate()
  const [goals, setGoals] = useState(null)
  const [modal, setModal] = useState(null)
  const [error, setError] = useState('')

  const [risk, setRisk] = useState({})
  const [pending, setPending] = useState([])
  const [busy, setBusy] = useState(null)
  const load = useCallback(() => {
    goalApi.list().then(setGoals).catch((e) => setError(errorMessage(e)))
    intelApi.risk().then((r) => setRisk(Object.fromEntries(r.goals.map((g) => [g.goal_id, g])))).catch(() => {})
    planApi.list({ status: 'proposed' }).then((p) => setPending(p.filter((x) => x.goal_id))).catch(() => {})
  }, [])
  useEffect(() => { load() }, [load])
  useLive(['tasks', 'goals', 'plans'], load)

  // Goal -> Execution engine: draft a phased plan or an adaptive replan; shown for approval
  const propose = async (g, kind) => {
    setBusy(`${kind}${g.id}`)
    try {
      const plan = kind === 'plan' ? await goalApi.executionPlan(g.id) : await goalApi.replan(g.id)
      setModal({ type: 'proposal', plan })
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  const act = async (fn, msg) => {
    try {
      await fn()
      toast.success(msg)
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const active = goals?.filter((g) => g.status === 'active') || []
  const done = goals?.filter((g) => g.status === 'completed') || []

  const card = (g) => (
    <div key={g.id} className="card goal-card">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div style={{ minWidth: 0 }}>
          <h2 className="goal-title">{g.title}</h2>
          {g.description && <p className="muted small mt-8">{g.description}</p>}
        </div>
        <ForecastBadge forecast={g.status === 'completed' ? 'done' : g.forecast} />
      </div>
      <div className="row mt-16" style={{ justifyContent: 'space-between' }}>
        <span className="stat-value" style={{ margin: 0, fontSize: 22 }}>{g.progress}%</span>
        <span className="small muted">{g.completed_tasks} of {g.total_tasks} tasks done</span>
      </div>
      <div className="progress big mt-8"><div style={{ width: `${g.progress}%` }} /></div>
      {g.status === 'active' && risk[g.id] && risk[g.id].probability !== null && (
        <div className="goal-risk mt-16">
          <div className="row small" style={{ gap: 8 }}>
            <span className="muted">Risk of missing the target</span>
            <ProbBar value={risk[g.id].probability} />
            <b>{pct(risk[g.id].probability)}</b>
            <AiLabel />
          </div>
          <div className="small muted mt-8">{risk[g.id].reasons.slice(0, 2).join(' · ')}{risk[g.id].expected_finish ? ` · likely done ${formatDate(risk[g.id].expected_finish)}` : ''}</div>
        </div>
      )}
      {pending.filter((p) => p.goal_id === g.id).map((p) => (
        <button key={p.id} className="pending-plan mt-8" onClick={() => setModal({ type: 'proposal', plan: p })}>
          <ListChecks size={13} /> {p.kind === 'adaptive' ? 'Adaptive replan' : 'Execution plan'} waiting for your approval
        </button>
      ))}
      <div className="row small muted mt-16" style={{ gap: 16, flexWrap: 'wrap' }}>
        <span className="row" style={{ gap: 5 }}><CalendarDays size={14} />{g.target_date ? formatDate(g.target_date, { year: 'numeric' }) : 'No target'}</span>
        <span>{daysText(g.days_left)}</span>
        {g.overdue_tasks > 0 && <span style={{ color: 'var(--red)' }}>{g.overdue_tasks} overdue</span>}
      </div>
      <div className="divider" />
      <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
        <button className="btn btn-sm" onClick={() => navigate(`/tasks?goal=${g.id}`)}><ListTodo size={14} /> Tasks</button>
        {g.status === 'active' && (
          <button className="btn btn-sm" onClick={() => propose(g, 'plan')} disabled={!!busy} title="Milestones, phases and tasks with deadlines and dependencies that fit your capacity">
            {busy === `plan${g.id}` ? <span className="spinner" /> : <Sparkles size={14} />} Execution plan
          </button>
        )}
        {g.status === 'active' && risk[g.id]?.probability >= 0.3 && (
          <button className="btn btn-sm" onClick={() => propose(g, 'replan')} disabled={!!busy} title="Revised deadlines and priorities because you are falling behind">
            {busy === `replan${g.id}` ? <span className="spinner" /> : <RefreshCw size={14} />} Adaptive replan
          </button>
        )}
        {g.status === 'active' && (
          <button className="btn btn-ghost btn-sm" onClick={() => setModal({ type: 'plan', goal: g })} title="Quick AI breakdown into subtasks (original feature)">Quick breakdown</button>
        )}
        <div className="spacer" />
        {g.status === 'active' ? (
          <button className="btn btn-ghost btn-icon" title="Mark goal achieved" onClick={() => act(() => goalApi.update(g.id, { status: 'completed' }), 'Goal marked as achieved')}><CheckCircle2 size={15} /></button>
        ) : (
          <button className="btn btn-ghost btn-icon" title="Reopen" onClick={() => act(() => goalApi.update(g.id, { status: 'active' }), 'Goal reopened')}><RotateCcw size={15} /></button>
        )}
        <button className="btn btn-ghost btn-icon" title="Edit" onClick={() => setModal({ type: 'edit', goal: g })}><Pencil size={15} /></button>
        <button
          className="btn btn-ghost btn-icon btn-danger"
          title="Delete"
          onClick={() => window.confirm(`Delete goal "${g.title}"? Its tasks are kept.`) && act(() => goalApi.remove(g.id), 'Goal deleted')}
        >
          <Trash2 size={15} />
        </button>
      </div>
    </div>
  )

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Goals</h1>
          <p>Group related tasks under a goal. Progress and on-time predictions update as you complete tasks.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setModal({ type: 'new' })}><Plus size={16} /> New goal</button>
      </div>
      {error && <div className="alert error">{error}</div>}
      {goals === null ? (
        <div className="loading-page"><span className="spinner" /></div>
      ) : goals.length === 0 ? (
        <div className="card">
          <Empty icon={Target} title="No goals yet" text="Create a goal, then let the AI plan the tasks for it." action={<button className="btn btn-primary" onClick={() => setModal({ type: 'new' })}><Plus size={16} /> New goal</button>} />
        </div>
      ) : (
        <>
          <div className="grid grid-3">{active.map(card)}</div>
          {done.length > 0 && (
            <>
              <h2 className="mt-16 mb-16" style={{ marginTop: 28 }}>Achieved</h2>
              <div className="grid grid-3">{done.map(card)}</div>
            </>
          )}
        </>
      )}

      {(modal?.type === 'new' || modal?.type === 'edit') && (
        <GoalFormModal goal={modal.goal} onClose={() => setModal(null)} onSaved={() => { setModal(null); toast.success(modal.goal ? 'Goal updated' : 'Goal created'); load() }} />
      )}
      {modal?.type === 'proposal' && (
        <Modal wide title="Review the AI plan" onClose={() => setModal(null)}>
          {modal.plan.payload?.schedule && (
            <div className="row small muted mb-16" style={{ gap: 16, flexWrap: 'wrap' }}>
              <span>Total effort: <b>{modal.plan.payload.schedule.total_hours} h</b></span>
              <span>Time for this goal: <b>{modal.plan.payload.schedule.hours_per_day_for_goal} h/day</b></span>
              {modal.plan.payload.schedule.finish_date && <span>Planned finish: <b>{formatDate(modal.plan.payload.schedule.finish_date)}</b></span>}
              <span className={`badge ${modal.plan.payload.schedule.fits ? 'green' : 'red'}`}>{modal.plan.payload.schedule.fits ? 'Fits before the target' : 'Tight: does not fit comfortably'}</span>
            </div>
          )}
          {modal.plan.payload?.risk_before !== undefined && modal.plan.payload?.risk_before !== null && (
            <div className="row small mb-16" style={{ gap: 10 }}>Goal risk <b>{pct(modal.plan.payload.risk_before)}</b> now → <b>{pct(modal.plan.payload.risk_after)}</b> with this plan <AiLabel /></div>
          )}
          <ProposalCard plan={modal.plan} onDone={() => { load(); setTimeout(() => setModal(null), 900) }} />
        </Modal>
      )}
      {modal?.type === 'plan' && (
        <BreakdownModal
          goalId={modal.goal.id}
          initialGoal={modal.goal.description ? `${modal.goal.title}: ${modal.goal.description}` : modal.goal.title}
          initialDeadline={modal.goal.target_date || ''}
          onClose={() => setModal(null)}
          onSaved={() => { setModal(null); toast.success('AI plan added to this goal'); load() }}
        />
      )}
    </>
  )
}
