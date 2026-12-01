import { useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Check, ChevronDown, ChevronRight, CircleHelp, FileText, Info, Link2, ShieldCheck, X } from 'lucide-react'
import { errorMessage, planApi } from '../api/client'
import { useToast } from '../context/ToastContext'
import { formatDate } from '../utils'

const LEVEL_TONE = { critical: 'red', high: 'high', medium: 'medium', low: 'low' }
const RISK_TONE = { overdue: 'red', high: 'high', medium: 'medium', low: 'green', no_data: '' }

export const pct = (p) => (p === null || p === undefined ? 'n/a' : `${Math.round(p * 100)}%`)

/** "AI estimate" marker shown next to every prediction. */
export function AiLabel({ text = 'AI estimate' }) {
  return <span className="ai-label" title="Computed by the AI from your own data. It is a prediction, not a fact.">{text}</span>
}

export function Confidence({ value }) {
  if (value === undefined || value === null) return null
  const label = value >= 0.8 ? 'high' : value >= 0.6 ? 'medium' : 'low'
  return <span className="confidence" title="How much data the prediction is based on">Confidence {label} ({Math.round(value * 100)}%)</span>
}

/** Explainable priority: score + level, click for the reasons and contributing factors. */
export function PriorityChip({ p, compact = false }) {
  const [open, setOpen] = useState(false)
  if (!p) return null
  return (
    <span className="why-wrap">
      <button type="button" className={`badge ${LEVEL_TONE[p.level]} why-btn`} onClick={(e) => { e.stopPropagation(); setOpen(!open) }} title="Why this priority?">
        AI {p.score}{!compact && ` · ${p.level}`} <CircleHelp size={11} />
      </button>
      {open && (
        <div className="why-pop" onClick={(e) => e.stopPropagation()}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <b>Why this priority?</b>
            <button className="btn btn-ghost btn-icon" style={{ width: 24, height: 24 }} onClick={() => setOpen(false)}><X size={13} /></button>
          </div>
          <p className="small mt-8">{p.why}</p>
          <FactorList factors={p.factors} />
          <div className="small muted mt-8">Effort: {p.remaining_hours ?? p.est_hours} h left ({p.est_source})</div>
          <div className="mt-8"><Confidence value={p.confidence} /></div>
        </div>
      )}
    </span>
  )
}

export function FactorList({ factors }) {
  if (!factors?.length) return null
  const max = Math.max(...factors.map((f) => Math.abs(f.points)), 1)
  return (
    <div className="factors">
      {factors.map((f, i) => (
        <div key={i} className="factor">
          <span className="f-name">{f.detail}</span>
          <span className="f-bar"><span className={f.points < 0 ? 'neg' : ''} style={{ width: `${(Math.abs(f.points) / max) * 100}%` }} /></span>
          <span className="f-pts">{f.points > 0 ? '+' : ''}{Math.round(f.points)}</span>
        </div>
      ))}
    </div>
  )
}

export function RiskPill({ risk, probability }) {
  const label = risk === 'overdue' ? 'Overdue' : risk === 'no_data' ? 'No data' : `${pct(probability)} risk`
  return <span className={`badge ${RISK_TONE[risk] || ''}`}>{label}</span>
}

export function ProbBar({ value, tone }) {
  const v = Math.max(0, Math.min(1, value || 0))
  const t = tone || (v >= 0.6 ? 'red' : v >= 0.3 ? 'amber' : 'green')
  return <span className="prob-bar"><span className={t} style={{ width: `${Math.max(v * 100, 3)}%` }} /></span>
}

/** One risk row with reasons and suggested actions (collapsible). */
export function RiskRow({ r, onOpen }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="risk-row">
      <div className="row" style={{ gap: 10, cursor: 'pointer' }} onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <div className="grow" style={{ minWidth: 0 }}>
          <div className="title ellipsis">{r.title}</div>
          <div className="small muted">Due {formatDate(r.deadline)} · expected finish {formatDate(r.expected_finish)}</div>
        </div>
        <ProbBar value={r.probability} />
        <RiskPill risk={r.risk} probability={r.probability} />
      </div>
      {open && (
        <div className="risk-detail">
          <div className="small"><b>Why</b></div>
          <ul>{r.reasons.map((x, i) => <li key={i}>{x}</li>)}</ul>
          {r.actions?.length > 0 && (
            <>
              <div className="small"><b>Recommended</b></div>
              <ul>{r.actions.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </>
          )}
          <div className="row small muted" style={{ gap: 10 }}><AiLabel /> <Confidence value={r.confidence} />{onOpen && <button className="btn btn-sm" onClick={() => onOpen(r)}>Open task</button>}</div>
        </div>
      )}
    </div>
  )
}

const KIND_LABEL = { goal_execution: 'Goal execution plan', adaptive: 'Adaptive replan', document: 'Document workflow', meeting: 'Meeting actions', agent: 'Agent proposal' }

/**
 * Approval card for an AI proposal. The user can untick individual items before approving; nothing
 * is written until Approve is pressed.
 */
export function ProposalCard({ plan: initial, onDone, compact = false }) {
  const toast = useToast()
  const [plan, setPlan] = useState(initial)
  const [excluded, setExcluded] = useState(() => new Set())
  const [busy, setBusy] = useState('')
  const [result, setResult] = useState(initial.status === 'applied' ? initial.result : null)
  const actions = plan.payload?.actions || []
  const proposed = plan.status === 'proposed'

  const toggle = (key) => {
    const n = new Set(excluded)
    n.has(key) ? n.delete(key) : n.add(key)
    setExcluded(n)
  }

  const approve = async () => {
    setBusy('approve')
    try {
      const res = await planApi.approve(plan.id, [...excluded])
      setPlan(res.plan)
      setResult(res.result)
      toast.success(`Applied: ${res.result.summary}`)
      onDone?.(res)
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy('')
    }
  }
  const reject = async () => {
    const reason = window.prompt('Optional: why are you rejecting this plan? The AI will remember it.') ?? null
    if (reason === null) return
    setBusy('reject')
    try {
      setPlan(await planApi.reject(plan.id, reason))
      toast.success('Plan rejected. Nothing was changed.')
      onDone?.(null)
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className={`proposal ${plan.status}`}>
      <div className="proposal-head">
        <ShieldCheck size={16} />
        <div className="grow" style={{ minWidth: 0 }}>
          <div className="small muted">{KIND_LABEL[plan.kind] || 'AI proposal'}{plan.llm_used ? ' · LLM' : ' · computed'}</div>
          <div className="title">{plan.title}</div>
        </div>
        <span className={`badge ${plan.status === 'applied' ? 'green' : plan.status === 'rejected' ? '' : 'accent'}`}>
          {plan.status === 'proposed' ? 'Waiting for approval' : plan.status === 'applied' ? 'Approved' : 'Rejected'}
        </span>
      </div>
      {plan.rationale && <p className="small proposal-why"><Info size={13} /> {plan.rationale}</p>}
      {plan.payload?.advice?.length > 0 && <ul className="small advice">{plan.payload.advice.map((a, i) => <li key={i}>{a}</li>)}</ul>}
      {actions.map((a, i) => <ActionView key={i} action={a} payload={plan.payload} excluded={excluded} toggle={toggle} editable={proposed} compact={compact} />)}
      {result && <div className="alert success small mt-8">Applied: {result.summary}{result.notes?.length ? ` (saved "${result.notes[0].filename}" to Documents)` : ''}</div>}
      {proposed && (
        <div className="row proposal-actions">
          <span className="small muted grow">Nothing changes until you approve. Untick anything you do not want.</span>
          <button className="btn btn-sm" onClick={reject} disabled={!!busy}>{busy === 'reject' ? <span className="spinner" /> : <X size={14} />} Reject</button>
          <button className="btn btn-sm btn-accent" onClick={approve} disabled={!!busy}>{busy === 'approve' ? <span className="spinner" /> : <Check size={14} />} Approve & apply</button>
        </div>
      )}
    </div>
  )
}

function ActionView({ action, payload, excluded, toggle, editable, compact }) {
  const byKey = useMemo(() => Object.fromEntries((action.items || []).map((i) => [i.key, i])), [action])
  if (action.type === 'create_tasks') {
    const tops = action.items.filter((i) => !i.parent_key)
    const kids = (k) => action.items.filter((i) => i.parent_key === k)
    const row = (i, child) => (
      <label key={i.key} className={`p-item ${child ? 'child' : ''} ${excluded.has(i.key) ? 'off' : ''}`}>
        {editable && <input type="checkbox" checked={!excluded.has(i.key)} onChange={() => toggle(i.key)} />}
        <span className="grow" style={{ minWidth: 0 }}>
          <span className="p-title">{i.title}</span>
          {!compact && i.description && <span className="p-desc">{i.description}</span>}
          <span className="p-meta">
            <span className={`badge ${i.priority}`}>{i.priority}</span>
            {i.deadline && <span>due {formatDate(i.deadline)}</span>}
            {i.estimated_hours ? <span>{i.estimated_hours} h</span> : null}
            {i.owner && <span>owner: {i.owner}</span>}
            {i.depends_on?.length > 0 && <span className="dep"><Link2 size={11} /> after {i.depends_on.map((k) => `"${(byKey[k]?.title || k).slice(0, 30)}"`).join(', ')}</span>}
          </span>
        </span>
      </label>
    )
    return (
      <div className="p-section">
        <div className="p-label">Create {action.items.length} task{action.items.length === 1 ? '' : 's'}</div>
        {tops.map((t) => (
          <div key={t.key}>
            {row(t, false)}
            {kids(t.key).map((c) => row(c, true))}
          </div>
        ))}
      </div>
    )
  }
  if (action.type === 'reschedule') {
    const info = Object.fromEntries((payload.changes || []).map((c) => [c.task_id, c]))
    return (
      <div className="p-section">
        <div className="p-label">Move {action.changes.length} deadline{action.changes.length === 1 ? '' : 's'}</div>
        {action.changes.map((c) => (
          <label key={c.task_id} className={`p-item ${excluded.has(`t:${c.task_id}`) ? 'off' : ''}`}>
            {editable && <input type="checkbox" checked={!excluded.has(`t:${c.task_id}`)} onChange={() => toggle(`t:${c.task_id}`)} />}
            <span className="grow">
              <span className="p-title">{info[c.task_id]?.title || `Task #${c.task_id}`}</span>
              <span className="p-meta"><span>{info[c.task_id]?.old_deadline ? formatDate(info[c.task_id].old_deadline) : 'no date'} → <b>{formatDate(c.new_deadline)}</b></span></span>
              {info[c.task_id]?.reason && <span className="p-desc">{info[c.task_id].reason}</span>}
            </span>
          </label>
        ))}
      </div>
    )
  }
  if (action.type === 'set_priority') {
    const info = Object.fromEntries((payload.priorities || []).map((c) => [c.task_id, c]))
    return (
      <div className="p-section">
        <div className="p-label">Raise priority</div>
        {action.changes.map((c) => (
          <label key={c.task_id} className={`p-item ${excluded.has(`p:${c.task_id}`) ? 'off' : ''}`}>
            {editable && <input type="checkbox" checked={!excluded.has(`p:${c.task_id}`)} onChange={() => toggle(`p:${c.task_id}`)} />}
            <span className="grow"><span className="p-title">{info[c.task_id]?.title || `Task #${c.task_id}`}</span><span className="p-meta"><span>{info[c.task_id]?.old} → <b>{c.priority}</b></span></span></span>
          </label>
        ))}
      </div>
    )
  }
  if (action.type === 'update_goal') {
    return (
      <div className="p-section">
        <div className="p-label">Move goal target</div>
        <label className={`p-item ${excluded.has('goal') ? 'off' : ''}`}>
          {editable && <input type="checkbox" checked={!excluded.has('goal')} onChange={() => toggle('goal')} />}
          <span className="grow"><span className="p-meta"><span>{payload.old_target ? formatDate(payload.old_target) : 'none'} → <b>{formatDate(action.target_date)}</b></span></span></span>
        </label>
      </div>
    )
  }
  if (action.type === 'create_note') {
    return (
      <div className="p-section">
        <div className="p-label">Save a note to Documents</div>
        <label className={`p-item ${excluded.has(`note:${action.title}`) ? 'off' : ''}`}>
          {editable && <input type="checkbox" checked={!excluded.has(`note:${action.title}`)} onChange={() => toggle(`note:${action.title}`)} />}
          <span className="grow">
            <span className="p-title"><FileText size={13} /> {action.title}</span>
            <details className="p-desc"><summary>Preview</summary><div className="answer note-preview"><ReactMarkdown>{action.content}</ReactMarkdown></div></details>
          </span>
        </label>
      </div>
    )
  }
  if (action.type === 'save_memory') {
    return (
      <div className="p-section">
        <div className="p-label">Remember</div>
        <label className={`p-item ${excluded.has('memory') ? 'off' : ''}`}>
          {editable && <input type="checkbox" checked={!excluded.has('memory')} onChange={() => toggle('memory')} />}
          <span className="grow"><span className="p-desc" style={{ marginTop: 0 }}>({action.kind}) {action.content}</span></span>
        </label>
      </div>
    )
  }
  return null
}
