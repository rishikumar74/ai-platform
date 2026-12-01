import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, CalendarDays, CheckCircle2, Circle, GitBranch, ListChecks, Package, RefreshCw, ScrollText, Sparkles } from 'lucide-react'
import { docApi, errorMessage } from '../api/client'
import { useLive } from '../context/LiveContext'
import Modal from './Modal'
import { ProposalCard } from './Intel'
import { formatDate } from '../utils'

const SECTIONS = [
  { key: 'requirements', label: 'Requirements', icon: ScrollText },
  { key: 'deliverables', label: 'Deliverables', icon: Package },
  { key: 'action_items', label: 'Action items', icon: ListChecks },
]

/** Document -> Workflow: what a document asks for, which of it is already covered by tasks, and a task proposal for the rest. */
export default function DocumentInsights({ docId, onClose }) {
  const [data, setData] = useState(null)
  const [selected, setSelected] = useState(new Set())
  const [plan, setPlan] = useState(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => docApi.insights(docId).then((d) => {
    setData(d)
    if (d.status === 'ready') setSelected(new Set(SECTIONS.flatMap((s) => d[s.key].filter((x) => !x.match).map((x) => x.key))))
  }).catch((e) => setError(errorMessage(e))), [docId])
  useEffect(() => { load() }, [load])
  useLive(['documents'], () => { if (data?.status !== 'ready') load() })

  const analyze = async () => {
    setBusy('analyze')
    setError('')
    try {
      const d = await docApi.analyze(docId)
      setData(d)
      setSelected(new Set(SECTIONS.flatMap((s) => d[s.key].filter((x) => !x.match).map((x) => x.key))))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy('')
    }
  }
  const propose = async () => {
    setBusy('plan')
    setError('')
    try {
      setPlan(await docApi.plan(docId, { keys: [...selected] }))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy('')
    }
  }
  const toggle = (k) => {
    const n = new Set(selected)
    n.has(k) ? n.delete(k) : n.add(k)
    setSelected(n)
  }

  return (
    <Modal wide title={data ? `Workflow insights: ${data.filename}` : 'Workflow insights'} onClose={onClose}>
      {error && <div className="alert error">{error}</div>}
      {!data ? <div className="empty"><span className="spinner" /></div> : data.status !== 'ready' ? (
        <div className="empty">
          {data.status === 'failed' ? <AlertTriangle size={26} /> : <span className="spinner" />}
          <div className="title">{data.status === 'failed' ? 'Analysis failed' : 'Analysing this document...'}</div>
          <div className="small">Requirements, deliverables, deadlines, action items, dependencies and risks are extracted automatically after upload.</div>
          <button className="btn mt-16" onClick={analyze} disabled={!!busy}>{busy ? <span className="spinner" /> : <RefreshCw size={14} />} Analyse now</button>
        </div>
      ) : plan ? (
        <>
          <ProposalCard plan={plan} onDone={() => load()} />
          <button className="btn btn-ghost btn-sm mt-8" onClick={() => setPlan(null)}>Back to insights</button>
        </>
      ) : (
        <>
          <div className="row small muted mb-16" style={{ gap: 10, flexWrap: 'wrap' }}>
            <span className={`badge ${data.llm_used ? 'accent' : ''}`}>{data.llm_used ? 'LLM extraction' : 'Rule-based extraction'}</span>
            <span>{data.method}</span>
            {data.analysed_chars < data.total_chars && <span>(first {data.analysed_chars.toLocaleString()} of {data.total_chars.toLocaleString()} characters)</span>}
          </div>
          {data.summary && <p className="small mb-16">{data.summary}</p>}
          <div className={`alert ${data.uncovered_count ? '' : 'success'} mb-16`}>
            {data.uncovered_count ? <><b>{data.uncovered_count}</b> item{data.uncovered_count === 1 ? ' is' : 's are'} not represented by any task yet (matched by meaning against all your tasks).</> : 'Everything this document asks for is already covered by your tasks.'}
          </div>
          {SECTIONS.map((s) => data[s.key]?.length > 0 && (
            <div key={s.key} className="ins-section">
              <div className="ins-head"><s.icon size={14} /> {s.label} ({data[s.key].length})</div>
              {data[s.key].map((it) => (
                <label key={it.key} className={`ins-item ${it.match ? 'covered' : ''}`}>
                  {!it.match ? <input type="checkbox" checked={selected.has(it.key)} onChange={() => toggle(it.key)} /> : <CheckCircle2 size={15} className="ok" />}
                  <span className="grow">
                    <span>{it.text}</span>
                    {it.due && <span className="small muted"> · due {it.due}</span>}
                    <span className="small ins-cov">{it.match ? `Covered by task "${it.match.task_title}"${it.match.task_status === 'completed' ? ' (done)' : ''}` : <><Circle size={10} /> Not a task yet</>}</span>
                  </span>
                </label>
              ))}
            </div>
          ))}
          <div className="grid grid-3 mt-16">
            <MiniList icon={CalendarDays} title="Deadlines" items={data.deadlines.map((d) => `${d.date ? formatDate(d.date, { year: 'numeric' }) : d.phrase || ''}: ${d.text}`)} />
            <MiniList icon={GitBranch} title="Dependencies" items={data.dependencies.map((d) => d.text)} />
            <MiniList icon={AlertTriangle} title="Risks" items={data.risks.map((r) => `${r.severity ? `[${r.severity}] ` : ''}${r.text}`)} />
          </div>
          <div className="row mt-16" style={{ justifyContent: 'flex-end', gap: 8, flexWrap: 'wrap' }}>
            <button className="btn btn-sm" onClick={analyze} disabled={!!busy}>{busy === 'analyze' ? <span className="spinner" /> : <RefreshCw size={14} />} Re-analyse</button>
            <button className="btn btn-sm btn-accent" onClick={propose} disabled={!!busy || selected.size === 0}>
              {busy === 'plan' ? <span className="spinner" /> : <Sparkles size={14} />} Create plan from {selected.size} selected item{selected.size === 1 ? '' : 's'}
            </button>
          </div>
        </>
      )}
    </Modal>
  )
}

function MiniList({ icon: Icon, title, items }) {
  return (
    <div className="mini-list">
      <div className="ins-head"><Icon size={14} /> {title} ({items.length})</div>
      {items.length ? <ul>{items.slice(0, 8).map((x, i) => <li key={i}>{x}</li>)}</ul> : <div className="small muted">None found</div>}
    </div>
  )
}
