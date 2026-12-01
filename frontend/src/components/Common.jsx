import { Check } from 'lucide-react'
import { deadlineLabel, formatDate, timeAgo } from '../utils'

export function StatCard({ label, value, note, icon: Icon, tone = '' }) {
  return (
    <div className="card stat">
      <div className="stat-top">
        <span>{label}</span>
        {Icon && <span className={`stat-icon ${tone}`}><Icon size={16} /></span>}
      </div>
      <div className="stat-value">{value}</div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  )
}

export function PriorityBadge({ priority }) {
  return <span className={`badge ${priority}`}>{priority[0].toUpperCase() + priority.slice(1)}</span>
}

export function Deadline({ task }) {
  if (!task.deadline) return null
  if (task.status === 'completed') return <span className="deadline">Due {formatDate(task.deadline)}</span>
  return <span className={`deadline ${task.is_overdue ? 'overdue' : ''}`}>{deadlineLabel(task.deadline)}</span>
}

export function CheckBox({ checked, onClick, title }) {
  return (
    <button className={`check ${checked ? 'on' : ''}`} onClick={onClick} title={title || (checked ? 'Mark as not done' : 'Mark as done')}>
      {checked && <Check size={13} strokeWidth={3} />}
    </button>
  )
}

export function Empty({ icon: Icon, title, text, action }) {
  return (
    <div className="empty">
      {Icon && <Icon size={28} />}
      <div className="title">{title}</div>
      {text && <div className="small">{text}</div>}
      {action && <div className="mt-16">{action}</div>}
    </div>
  )
}

export function ActivityList({ items }) {
  if (!items.length) return <Empty title="No activity yet" text="Your actions will appear here." />
  return items.map((a) => (
    <div key={a.id} className="activity-item">
      <div className="dotline"><span className={`d ${a.entity_type}`} /></div>
      <div>
        <div className="txt">{a.description}</div>
        <div className="when">{timeAgo(a.created_at)}</div>
      </div>
    </div>
  ))
}

const FORECAST = {
  on_track: ['green', 'On track'],
  at_risk: ['medium', 'At risk'],
  behind: ['red', 'Behind schedule'],
  done: ['dark', 'Done'],
  no_data: ['', 'Not enough data'],
}

export function ForecastBadge({ forecast }) {
  const [tone, label] = FORECAST[forecast] || FORECAST.no_data
  return <span className={`badge ${tone}`} title="Predicted from your completion velocity">{label}</span>
}

const RISK = { overdue: ['red', 'Overdue'], high: ['high', 'High risk'], medium: ['medium', 'Medium risk'], low: ['green', 'Low risk'] }

export function RiskBadge({ risk }) {
  const [tone, label] = RISK[risk] || ['', risk]
  return <span className={`badge ${tone}`}>{label}</span>
}
