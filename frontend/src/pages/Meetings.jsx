import { useCallback, useEffect, useState } from 'react'
import { CircleHelp, Gavel, ListChecks, MessagesSquare, Repeat, Sparkles } from 'lucide-react'
import { errorMessage, meetingApi } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { Empty } from '../components/Common'
import { ProposalCard } from '../components/Intel'
import useVoice from '../hooks/useVoice'
import { timeAgo } from '../utils'

const SAMPLE = `Project sync with guide - Review 2 preparation

Guide: We agreed the demo must show document upload, Q&A and the agent end to end.
Decision: we will use FAISS for the vector store and SQLite for the database.
Rahul will update the architecture diagram by Thursday.
I'll prepare the Review 2 slides by Friday.
Action: book the lab slot for testing before 10 Oct.
Priya to write the testing chapter draft by 14 Oct.
Do we need to submit the plagiarism report before Review 3?
Who will present the live demo?
Follow up with the guide next week about the report format.`

export default function Meetings() {
  const { user } = useAuth()
  const [text, setText] = useState('')
  const [title, setTitle] = useState('')
  const [myName, setMyName] = useState(user?.full_name?.split(' ')[0] || '')
  const [current, setCurrent] = useState(null)
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const dictate = useVoice((t) => setText((x) => (x ? `${x}\n${t}` : t)))

  const load = useCallback(() => meetingApi.list().then(setHistory).catch(() => {}), [])
  useEffect(() => { load() }, [load])

  const process = async () => {
    if (text.trim().length < 20) return setError('Paste the meeting notes or transcript (at least a few lines).')
    setLoading(true)
    setError('')
    try {
      setCurrent(await meetingApi.process({ text, title, my_name: myName }))
      load()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const m = current?.payload?.meeting
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Meetings</h1>
          <p>Paste notes or a transcript (or dictate them). The AI extracts decisions, action items with owners and deadlines, open questions and follow-ups, then proposes tasks for your approval.</p>
        </div>
      </div>
      <div className="grid grid-main">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-body">
              <div className="row">
                <div className="field"><label>Meeting title (optional)</label><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} /></div>
                <div className="field" style={{ maxWidth: 200 }}><label>Your name</label><input className="input" value={myName} onChange={(e) => setMyName(e.target.value)} /><span className="hint">Items owned by others become follow-ups</span></div>
              </div>
              <div className="field">
                <label>Notes or transcript</label>
                <textarea className="textarea" rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste meeting notes, chat or transcript here..." maxLength={30000} />
                {dictate.listening && <span className="hint">Listening: {dictate.interim || '...'}</span>}
                {dictate.error && <span className="hint" style={{ color: 'var(--red)' }}>{dictate.error}</span>}
              </div>
              {error && <div className="alert error">{error}</div>}
              <div className="row" style={{ flexWrap: 'wrap' }}>
                <button className="btn btn-primary" onClick={process} disabled={loading}>{loading ? <span className="spinner" /> : <Sparkles size={15} />} Extract actions</button>
                {dictate.supported && <button className="btn" onClick={dictate.listening ? dictate.stop : dictate.start}>{dictate.listening ? 'Stop dictation' : 'Dictate notes'}</button>}
                <button className="btn btn-ghost" onClick={() => setText(SAMPLE)}>Load sample notes</button>
              </div>
            </div>
          </div>

          {current && m && (
            <>
              <div className="card">
                <div className="card-head"><div><h2>{m.title}</h2><div className="sub">{current.llm_used ? 'Extracted by the LLM' : 'Rule-based extraction (no LLM key)'}</div></div></div>
                <div className="card-body">
                  {m.summary && <p className="small mb-16">{m.summary}</p>}
                  <div className="grid grid-2">
                    <Section icon={Gavel} title="Decisions" items={m.decisions} />
                    <Section icon={CircleHelp} title="Open questions" items={m.open_questions} />
                    <Section icon={Repeat} title="Follow-ups" items={m.follow_ups} />
                    <Section icon={ListChecks} title="Action items" items={m.action_items.map((a) => `${a.title}${a.owner ? ` (${a.owner})` : ''}${a.due ? `, due ${a.due}` : ''}`)} />
                  </div>
                </div>
              </div>
              <ProposalCard plan={current} onDone={load} />
            </>
          )}
        </div>
        <div className="card" style={{ alignSelf: 'start' }}>
          <div className="card-head"><h3>Processed meetings</h3></div>
          {history.length === 0 ? <Empty icon={MessagesSquare} title="No meetings yet" /> : history.map((h) => (
            <div key={h.id} className="list-item" style={{ cursor: 'pointer' }} onClick={() => setCurrent(h)}>
              <div className="grow"><div className="title">{h.title}</div><div className="sub">{h.payload?.meeting?.action_items?.length || 0} action items · {timeAgo(h.created_at)}</div></div>
              <span className={`badge ${h.status === 'applied' ? 'green' : h.status === 'proposed' ? 'accent' : ''}`}>{h.status === 'proposed' ? 'pending' : h.status}</span>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}

function Section({ icon: Icon, title, items }) {
  return (
    <div className="mt-section">
      <div className="small" style={{ fontWeight: 600, marginBottom: 6 }}><Icon size={13} /> {title} ({items?.length || 0})</div>
      {items?.length ? <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{items.map((x, i) => <li key={i}>{x}</li>)}</ul> : <div className="small muted">None found</div>}
    </div>
  )
}
