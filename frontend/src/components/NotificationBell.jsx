import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, Bell, CheckCheck, CheckCircle2, Info, OctagonAlert } from 'lucide-react'
import { notificationApi } from '../api/client'
import { useLiveContext } from '../context/LiveContext'
import { timeAgo } from '../utils'

const ICON = { critical: OctagonAlert, warning: AlertTriangle, success: CheckCircle2, info: Info }

export default function NotificationBell() {
  const { notifications, loadNotifications } = useLiveContext()
  const [open, setOpen] = useState(false)
  const ref = useRef()
  const navigate = useNavigate()

  useEffect(() => {
    const close = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const go = async (n) => {
    if (!n.is_read) await notificationApi.read(n.id).catch(() => {})
    loadNotifications()
    setOpen(false)
    if (n.entity_type === 'task') navigate('/tasks')
    else if (n.entity_type === 'goal') navigate('/goals')
    else if (n.entity_type === 'document') navigate(`/knowledge?insights=${n.entity_id}`)
  }

  const readAll = async () => {
    await notificationApi.readAll().catch(() => {})
    loadNotifications()
  }

  return (
    <div className="bell" ref={ref}>
      <button className="btn btn-ghost btn-icon" onClick={() => setOpen(!open)} aria-label="Notifications" title="Notifications">
        <Bell size={18} />
        {notifications.unread > 0 && <span className="bell-count">{notifications.unread > 9 ? '9+' : notifications.unread}</span>}
      </button>
      {open && (
        <div className="bell-pop">
          <div className="row bell-head">
            <b>Notifications</b>
            <div className="spacer" />
            {notifications.unread > 0 && <button className="btn btn-ghost btn-sm" onClick={readAll}><CheckCheck size={14} /> Mark all read</button>}
          </div>
          <div className="bell-list">
            {notifications.items.length === 0 && <div className="small muted" style={{ padding: 16 }}>No notifications yet. The AI monitor alerts you when a deadline becomes risky, a task is due soon or a document is analysed.</div>}
            {notifications.items.map((n) => {
              const Icon = ICON[n.severity] || Info
              return (
                <button key={n.id} className={`bell-item ${n.is_read ? '' : 'unread'}`} onClick={() => go(n)}>
                  <Icon size={15} className={`sev ${n.severity}`} />
                  <span className="grow" style={{ minWidth: 0, textAlign: 'left' }}>
                    <span className="t">{n.title}</span>
                    {n.detail && <span className="d">{n.detail}</span>}
                    <span className="w">{timeAgo(n.created_at)}</span>
                  </span>
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
