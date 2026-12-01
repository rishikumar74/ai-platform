import { useCallback, useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Database, FileText, ListTodo, MessageSquareText, Search, Trash2, Users } from 'lucide-react'
import { adminApi, errorMessage } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { StatCard } from '../components/Common'
import { formatBytes, formatDate, timeAgo } from '../utils'

const axisProps = { tick: { fontSize: 12, fill: '#737373' }, axisLine: false, tickLine: false }

export default function Admin() {
  const { user: me } = useAuth()
  const toast = useToast()
  const [stats, setStats] = useState(null)
  const [users, setUsers] = useState([])
  const [filter, setFilter] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const [s, u] = await Promise.all([adminApi.stats(), adminApi.users()])
      setStats(s)
      setUsers(u)
    } catch (err) {
      setError(errorMessage(err))
    }
  }, [])
  useEffect(() => { load() }, [load])

  const update = async (u, data, msg) => {
    try {
      await adminApi.updateUser(u.id, data)
      toast.success(msg)
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const remove = async (u) => {
    if (!window.confirm(`Delete ${u.email} and all their tasks, documents and history? This cannot be undone.`)) return
    try {
      await adminApi.removeUser(u.id)
      toast.success('User deleted')
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  if (error) return <div className="alert error">{error}</div>
  if (!stats) return <div className="loading-page"><span className="spinner" /></div>

  const shown = users.filter((u) => `${u.full_name} ${u.email}`.toLowerCase().includes(filter.toLowerCase()))
  const signups = stats.signups.map((d) => ({ ...d, label: formatDate(d.date) }))

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Admin Panel</h1>
          <p>Manage users and monitor the whole platform: storage, vector database, AI usage and activity.</p>
        </div>
      </div>

      <div className="stats">
        <StatCard label="Users" value={stats.users.total} icon={Users} note={`${stats.users.active} active · ${stats.users.admins} admin`} />
        <StatCard label="Tasks" value={stats.tasks.total} icon={ListTodo} note={`${stats.tasks.completed} completed · ${stats.tasks.overdue} overdue`} />
        <StatCard label="Documents" value={stats.documents} icon={FileText} note={`${stats.chunks} vector chunks`} />
        <StatCard label="AI queries" value={stats.ai.total} icon={MessageSquareText} tone="accent" note={`${stats.ai.by_type.rag || 0} Q&A · ${stats.ai.by_type.agent || 0} agent`} />
        <StatCard label="Searches" value={stats.ai.by_type.search || 0} icon={Search} note={`${stats.goals} goals across users`} />
      </div>

      <div className="card mb-16">
        <div className="card-head">
          <div>
            <h2>User management</h2>
            <div className="sub">Change roles, disable access or remove accounts</div>
          </div>
          <div className="search">
            <Search size={15} />
            <input className="input" placeholder="Filter users" value={filter} onChange={(e) => setFilter(e.target.value)} />
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>User</th><th>Role</th><th>Active</th><th>Tasks</th><th>Docs</th><th>AI</th><th>Joined</th><th>Last login</th><th /></tr>
            </thead>
            <tbody>
              {shown.map((u) => {
                const self = u.id === me.id
                return (
                  <tr key={u.id} style={{ opacity: u.is_active ? 1 : 0.55 }}>
                    <td>
                      <div style={{ fontWeight: 500, color: 'var(--black)' }}>{u.full_name}{self && <span className="small muted"> (you)</span>}</div>
                      <div className="small muted">{u.email}</div>
                    </td>
                    <td>
                      <select className="status-select" value={u.role} disabled={self} onChange={(e) => update(u, { role: e.target.value }, `${u.email} is now ${e.target.value}`)}>
                        <option value="user">User</option>
                        <option value="admin">Admin</option>
                      </select>
                    </td>
                    <td>
                      <button
                        className={`switch ${u.is_active ? 'on' : ''}`}
                        disabled={self}
                        title={u.is_active ? 'Disable account' : 'Enable account'}
                        onClick={() => update(u, { is_active: !u.is_active }, u.is_active ? 'Account disabled' : 'Account enabled')}
                      />
                    </td>
                    <td>{u.completed}/{u.tasks}</td>
                    <td>{u.documents}</td>
                    <td>{u.ai_queries}</td>
                    <td className="small muted">{formatDate(u.created_at)}</td>
                    <td className="small muted">{u.last_login_at ? timeAgo(u.last_login_at) : 'Never'}</td>
                    <td>
                      {!self && (
                        <button className="btn btn-ghost btn-icon btn-danger" title="Delete user" onClick={() => remove(u)}><Trash2 size={15} /></button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-3">
        <div className="card">
          <div className="card-head"><h2>Data storage</h2><Database size={16} className="muted" /></div>
          <div className="kv"><span className="k">Database</span><span className="v">{stats.storage.database} · {formatBytes(stats.storage.database_bytes)}</span></div>
          <div className="kv"><span className="k">Uploaded files</span><span className="v">{stats.documents} · {formatBytes(stats.storage.uploads_bytes)}</span></div>
          <div className="kv"><span className="k">Vector database</span><span className="v">{stats.system.vector_db}</span></div>
          <div className="kv"><span className="k">Vector indexes</span><span className="v">{stats.storage.vector_indexes} · {stats.chunks} vectors · {formatBytes(stats.storage.vectors_bytes)}</span></div>
        </div>
        <div className="card">
          <div className="card-head"><h2>AI and API</h2></div>
          <div className="kv"><span className="k">LLM</span><span className="v">{stats.system.llm_configured ? stats.system.llm_model : 'Not configured'}</span></div>
          <div className="kv"><span className="k">Provider</span><span className="v">{stats.system.llm_base_url.replace('https://', '')}</span></div>
          <div className="kv"><span className="k">Embeddings</span><span className="v">{stats.system.embedding}</span></div>
          {stats.system.embedding_fallback && <div className="kv"><span className="k">Note</span><span className="v" style={{ color: 'var(--amber)' }}>Fallback embeddings in use</span></div>}
          <div className="kv"><span className="k">Backend API</span><span className="v"><a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">Open API docs</a></span></div>
        </div>
        <div className="card">
          <div className="card-head"><h2>New users</h2><span className="sub">Last 14 days</span></div>
          <div className="card-body" style={{ height: 200 }}>
            <ResponsiveContainer>
              <BarChart data={signups} margin={{ top: 6, right: 0, left: -28, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#f0f0f0" />
                <XAxis dataKey="label" {...axisProps} interval="preserveStartEnd" minTickGap={24} />
                <YAxis allowDecimals={false} {...axisProps} />
                <Tooltip contentStyle={{ borderRadius: 8, border: '1px solid #e5e5e5', fontSize: 12 }} cursor={{ fill: 'rgba(0,0,0,0.03)' }} />
                <Bar dataKey="users" name="Sign-ups" fill="#2563eb" radius={[4, 4, 0, 0]} maxBarSize={22} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card mt-16">
        <div className="card-head"><h2>Platform activity</h2><span className="sub">All users</span></div>
        {stats.recent_activity.map((a) => (
          <div key={a.id} className="list-item">
            <div className="grow">
              <div className="title" style={{ fontWeight: 400 }}><b>{a.user}</b> · {a.description}</div>
            </div>
            <span className="small muted">{timeAgo(a.created_at)}</span>
          </div>
        ))}
      </div>
    </>
  )
}
