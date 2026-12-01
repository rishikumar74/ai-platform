import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ChevronDown, ChevronRight, Clock, Link2, ListTodo, Lock, Pencil, Play, Plus, Search, Sparkles, Target, Trash2 } from 'lucide-react'
import { errorMessage, goalApi, intelApi, taskApi } from '../api/client'
import { useLive } from '../context/LiveContext'
import { PriorityChip } from '../components/Intel'
import VoiceButton from '../components/VoiceButton'
import { useToast } from '../context/ToastContext'
import { CheckBox, Deadline, Empty, PriorityBadge } from '../components/Common'
import TaskFormModal from '../components/TaskFormModal'
import BreakdownModal from '../components/BreakdownModal'

const FILTERS = [
  { key: '', label: 'All' },
  { key: 'pending', label: 'Pending' },
  { key: 'in_progress', label: 'In progress' },
  { key: 'overdue', label: 'Overdue' },
  { key: 'completed', label: 'Completed' },
]

export default function Tasks() {
  const toast = useToast()
  const [tasks, setTasks] = useState(null)
  const [allTasks, setAllTasks] = useState([])
  const [filter, setFilter] = useState('')
  const [priority, setPriority] = useState('')
  const [search, setSearch] = useState('')
  const [params, setParams] = useSearchParams()
  const goalFilter = params.get('goal') || ''
  const [goals, setGoals] = useState([])
  useEffect(() => { goalApi.list().then(setGoals).catch(() => {}) }, [])
  const setGoalFilter = (v) => setParams(v ? { goal: v } : {})
  const [expanded, setExpanded] = useState({})
  const [modal, setModal] = useState(null) // {type:'new'|'edit'|'sub'|'breakdown', task}
  const [error, setError] = useState('')
  const [prio, setPrio] = useState({}) // task id -> AI priority (score, why, factors, confidence)
  const [aiOrder, setAiOrder] = useState(false)

  const load = useCallback(async () => {
    try {
      const params = {}
      if (filter) params.status = filter
      if (priority) params.priority = priority
      if (search.trim()) params.search = search.trim()
      if (goalFilter) params.goal_id = goalFilter
      const [list, all] = await Promise.all([taskApi.list(params), taskApi.list(goalFilter ? { goal_id: goalFilter } : undefined)])
      setTasks(list)
      setAllTasks(all)
      setError('')
    } catch (err) {
      setError(errorMessage(err))
    }
    intelApi.priorities().then((p) => setPrio(Object.fromEntries(p.tasks.map((t) => [t.task_id, t])))).catch(() => {})
  }, [filter, priority, search, goalFilter])
  useLive(['tasks', 'goals'], () => load())

  useEffect(() => {
    const t = setTimeout(load, search ? 250 : 0)
    return () => clearTimeout(t)
  }, [load, search])

  const counts = useMemo(() => {
    const c = { '': allTasks.length, pending: 0, in_progress: 0, overdue: 0, completed: 0 }
    allTasks.forEach((t) => {
      if (t.status === 'completed') c.completed++
      else c.pending++
      if (t.status === 'in_progress') c.in_progress++
      if (t.is_overdue) c.overdue++
    })
    return c
  }, [allTasks])

  const run = async (fn, msg) => {
    try {
      await fn()
      if (msg) toast.success(msg)
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const titles = useMemo(() => {
    const m = {}
    allTasks.forEach((t) => { m[t.id] = t.title; t.subtasks.forEach((s) => { m[s.id] = s.title }) })
    return m
  }, [allTasks])

  const ordered = useMemo(() => {
    if (!tasks || !aiOrder) return tasks
    const score = (t) => (t.status === 'completed' ? -1 : prio[t.id]?.score ?? Math.max(-0.5, ...t.subtasks.map((s) => prio[s.id]?.score ?? -0.5)))
    return [...tasks].sort((a, b) => score(b) - score(a))
  }, [tasks, aiOrder, prio])

  const remove = (task) => {
    const extra = task.subtasks?.length ? ` and its ${task.subtasks.length} subtasks` : ''
    if (window.confirm(`Delete "${task.title}"${extra}?`)) run(() => taskApi.remove(task.id), 'Task deleted')
  }

  const onSaved = (msg) => () => {
    setModal(null)
    toast.success(msg)
    load()
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Tasks</h1>
          <p>Create, organise and complete your work. Use AI breakdown for large goals.</p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => setModal({ type: 'breakdown' })}>
            <Sparkles size={16} /> AI breakdown
          </button>
          <button className="btn btn-primary" onClick={() => setModal({ type: 'new' })}>
            <Plus size={16} /> New task
          </button>
        </div>
      </div>

      {error && <div className="alert error">{error}</div>}

      <div className="card">
        <div className="toolbar">
          <div className="tabs">
            {FILTERS.map((f) => (
              <button key={f.key} className={`tab ${filter === f.key ? 'active' : ''}`} onClick={() => setFilter(f.key)}>
                {f.label}
                <span className="count">{counts[f.key]}</span>
              </button>
            ))}
          </div>
          <div className="spacer" />
          <select className="select" style={{ width: 180 }} value={goalFilter} onChange={(e) => setGoalFilter(e.target.value)}>
            <option value="">All goals</option>
            {goals.map((g) => <option key={g.id} value={g.id}>{g.title}</option>)}
          </select>
          <select className="select" style={{ width: 140 }} value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="">All priorities</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <button className={`btn btn-sm ${aiOrder ? 'btn-accent' : ''}`} onClick={() => setAiOrder(!aiOrder)} title="Sort by the AI priority score (deadline, importance, dependencies, effort, goal)">
            <Sparkles size={14} /> AI order
          </button>
          <div className="search">
            <Search size={15} />
            <input className="input" placeholder="Search tasks" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <VoiceButton onText={setSearch} size={36} title="Search tasks by voice" />
        </div>

        {tasks === null ? (
          <div className="loading-page" style={{ minHeight: 200 }}><span className="spinner" /></div>
        ) : tasks.length === 0 ? (
          <Empty
            icon={ListTodo}
            title="No tasks found"
            text={filter || priority || search ? 'Try a different filter.' : 'Create your first task to get started.'}
            action={<button className="btn btn-primary" onClick={() => setModal({ type: 'new' })}><Plus size={16} /> New task</button>}
          />
        ) : (
          ordered.map((task) => {
            const done = task.subtasks.filter((s) => s.status === 'completed').length
            const open = expanded[task.id] ?? (task.subtasks.length > 0 && task.status !== 'completed')
            return (
              <div key={task.id} className="task">
                <div className="task-row">
                  <CheckBox checked={task.status === 'completed'} onClick={() => run(() => taskApi.toggle(task.id))} />
                  <div className="grow">
                    <div className="row" style={{ gap: 8 }}>
                      <span className={`task-title ${task.status === 'completed' ? 'done' : ''}`} onClick={() => setModal({ type: 'edit', task })}>
                        {task.title}
                      </span>
                      {task.ai_generated && <span className="badge accent"><Sparkles size={11} /> AI</span>}
                      {task.status !== 'completed' && <PriorityChip p={prio[task.id]} compact />}
                    </div>
                    {task.description && <div className="task-desc">{task.description}</div>}
                    <div className="task-meta">
                      <PriorityBadge priority={task.priority} />
                      <Deadline task={task} />
                      <TaskExtras task={task} titles={titles} />
                      {task.goal_title && !goalFilter && (
                        <span className="badge" title="Goal"><Target size={11} /> {task.goal_title}</span>
                      )}
                      {task.subtasks.length > 0 && (
                        <button className="btn btn-ghost btn-sm" style={{ height: 22, padding: '0 6px' }} onClick={() => setExpanded({ ...expanded, [task.id]: !open })}>
                          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          {done}/{task.subtasks.length} subtasks
                        </button>
                      )}
                      {task.subtasks.length > 0 && (
                        <div className="progress" style={{ width: 80 }}>
                          <div style={{ width: `${(done / task.subtasks.length) * 100}%` }} />
                        </div>
                      )}
                    </div>
                  </div>
                  <select
                    className="status-select"
                    value={task.status}
                    onChange={(e) => run(() => taskApi.update(task.id, { status: e.target.value }))}
                  >
                    <option value="todo">To do</option>
                    <option value="in_progress">In progress</option>
                    <option value="completed">Completed</option>
                  </select>
                  <div className="task-actions">
                    {task.status === 'todo' && <button className="btn btn-ghost btn-icon" title="Start task (marks it in progress)" onClick={() => run(() => taskApi.start(task.id), `Started "${task.title}"`)}><Play size={15} /></button>}
                    <button className="btn btn-ghost btn-icon" title="Add subtask" onClick={() => setModal({ type: 'sub', task })}><Plus size={15} /></button>
                    <button className="btn btn-ghost btn-icon" title="Edit" onClick={() => setModal({ type: 'edit', task })}><Pencil size={15} /></button>
                    <button className="btn btn-ghost btn-icon btn-danger" title="Delete" onClick={() => remove(task)}><Trash2 size={15} /></button>
                  </div>
                </div>
                {open && task.subtasks.length > 0 && (
                  <div className="subtasks">
                    {task.subtasks.map((s) => (
                      <div key={s.id} className="subtask">
                        <CheckBox checked={s.status === 'completed'} onClick={() => run(() => taskApi.toggle(s.id))} />
                        <span className={`task-title ${s.status === 'completed' ? 'done' : ''}`} style={{ fontWeight: 400, flex: 1 }} onClick={() => setModal({ type: 'edit', task: s })}>
                          {s.title}
                        </span>
                        {s.status !== 'completed' && <PriorityChip p={prio[s.id]} compact />}
                        <TaskExtras task={s} titles={titles} />
                        <PriorityBadge priority={s.priority} />
                        <Deadline task={s} />
                        <div className="task-actions" style={{ opacity: 1 }}>
                          <button className="btn btn-ghost btn-icon" title="Edit" onClick={() => setModal({ type: 'edit', task: s })}><Pencil size={14} /></button>
                          <button className="btn btn-ghost btn-icon btn-danger" title="Delete" onClick={() => remove(s)}><Trash2 size={14} /></button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          })
        )}
      </div>

      {modal?.type === 'new' && <TaskFormModal defaultGoalId={goalFilter} onClose={() => setModal(null)} onSaved={onSaved('Task created')} />}
      {modal?.type === 'edit' && <TaskFormModal task={modal.task} onClose={() => setModal(null)} onSaved={onSaved('Task updated')} />}
      {modal?.type === 'sub' && <TaskFormModal parentId={modal.task.id} onClose={() => setModal(null)} onSaved={onSaved('Subtask added')} />}
      {modal?.type === 'breakdown' && <BreakdownModal goalId={goalFilter || null} onClose={() => setModal(null)} onSaved={onSaved('AI plan saved to your tasks')} />}
    </>
  )
}

/** v3: effort, dependency and blocked indicators. */
function TaskExtras({ task, titles }) {
  return (
    <>
      {task.estimated_hours ? (
        <span className="badge" title={task.actual_hours ? `Actual: ${task.actual_hours} h` : 'Estimated effort'}><Clock size={11} /> {task.actual_hours ? `${task.actual_hours}/${task.estimated_hours}` : task.estimated_hours} h</span>
      ) : null}
      {task.is_blocked && (
        <span className="badge red" title={`Waiting on: ${task.depends_on.map((d) => titles[d] || `#${d}`).join(', ')}`}><Lock size={11} /> Blocked</span>
      )}
      {!task.is_blocked && task.depends_on?.length > 0 && task.status !== 'completed' && (
        <span className="badge" title={`After: ${task.depends_on.map((d) => titles[d] || `#${d}`).join(', ')}`}><Link2 size={11} /> {task.depends_on.length} dep</span>
      )}
      {task.blocks?.length > 0 && task.status !== 'completed' && (
        <span className="badge medium" title={`Blocks: ${task.blocks.map((d) => titles[d] || `#${d}`).join(', ')}`}>Blocks {task.blocks.length}</span>
      )}
    </>
  )
}
