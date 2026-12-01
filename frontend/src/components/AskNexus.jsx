import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { CheckSquare, FileText, MessageCircleQuestion, Send, Target, Zap } from 'lucide-react'
import { errorMessage, intelApi } from '../api/client'
import VoiceButton from './VoiceButton'
import { AiLabel, Confidence } from './Intel'

const QUESTIONS = [
  'What should I work on now?',
  'Am I on track for my goals?',
  'What are my biggest risks this week?',
  'What is blocking my project?',
  'What changed since yesterday?',
  'Which document contains the requirements for my Review 2 slides?',
]
const EV_ICON = { task: CheckSquare, goal: Target, document: FileText, event: Zap }

/** Cross-context question box: answers from tasks, goals, deadlines, documents, memory and activity, with evidence. */
export default function AskNexus({ compact = false }) {
  const [q, setQ] = useState('')
  const [res, setRes] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const ask = async (text = q) => {
    const t = text.trim()
    if (t.length < 3) return
    setQ(t)
    setLoading(true)
    setError('')
    try {
      setRes(await intelApi.ask(t))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="card ask-card">
      <div className="card-body">
        <form className="row" onSubmit={(e) => { e.preventDefault(); ask() }}>
          <div className="search" style={{ flex: 1 }}>
            <MessageCircleQuestion size={15} />
            <input className="input" style={{ width: '100%', height: 42 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask Nexus anything about your work: tasks, goals, deadlines, documents..." maxLength={1000} />
          </div>
          <VoiceButton onText={(t) => ask(t)} size={42} title="Ask by voice" />
          <button className="btn btn-primary" style={{ height: 42 }} disabled={loading}>{loading ? <span className="spinner" /> : <Send size={16} />} Ask</button>
        </form>
        {!res && !loading && (
          <div className="row mt-8" style={{ flexWrap: 'wrap', gap: 6 }}>
            {QUESTIONS.slice(0, compact ? 4 : 6).map((x) => <button key={x} className="btn btn-sm" onClick={() => ask(x)}>{x}</button>)}
          </div>
        )}
        {error && <div className="alert error mt-8">{error}</div>}
        {loading && <div className="row small muted mt-16"><span className="spinner" /> Reading tasks, goals, deadlines, documents and activity...</div>}
        {res && !loading && (
          <div className="ask-answer">
            <div className="answer"><ReactMarkdown>{res.answer}</ReactMarkdown></div>
            {res.evidence?.length > 0 && (
              <details className="evidence" open={!compact}>
                <summary>Evidence used · {res.evidence.length}</summary>
                <div className="ev-list">
                  {res.evidence.map((e, i) => {
                    const Icon = EV_ICON[e.type] || Zap
                    return (
                      <div key={i} className="ev">
                        <span className="ev-ref">{e.ref}</span>
                        <Icon size={13} />
                        <span className="grow" style={{ minWidth: 0 }}><b>{e.label}</b>{e.detail ? <span className="muted"> · {e.detail}</span> : null}</span>
                      </div>
                    )
                  })}
                </div>
              </details>
            )}
            <div className="row small muted mt-8" style={{ gap: 10, flexWrap: 'wrap' }}>
              <span>Looked at: {res.intents.join(', ').replace('where_doc', 'documents').replace('on_track', 'goal progress')}</span>
              <AiLabel text={res.llm_used ? 'LLM answer from your data' : 'Computed answer (offline)'} />
              <Confidence value={res.confidence} />
              <button className="btn btn-ghost btn-sm" onClick={() => { setRes(null); setQ('') }}>New question</button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
