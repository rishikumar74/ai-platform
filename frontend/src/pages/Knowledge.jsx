import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import { Eye, FileText, History, Lightbulb, MessageSquareText, Search, Trash2, UploadCloud } from 'lucide-react'
import { docApi, errorMessage } from '../api/client'
import { useLive } from '../context/LiveContext'
import VoiceButton from '../components/VoiceButton'
import DocumentInsights from '../components/DocumentInsights'
import { useToast } from '../context/ToastContext'
import { Empty } from '../components/Common'
import Modal from '../components/Modal'
import Sources from '../components/Sources'
import { formatBytes, timeAgo } from '../utils'

const EXAMPLES = [
  'How many days of paid leave do employees get?',
  'What is the deployment checklist?',
  'What font and spacing should the project report use?',
  'What is the budget for the TaskFlow app?',
]

export default function Knowledge() {
  const toast = useToast()
  const [docs, setDocs] = useState(null)
  const [history, setHistory] = useState([])
  const [uploading, setUploading] = useState(null) // {name, progress}
  const [drag, setDrag] = useState(false)
  const [question, setQuestion] = useState('')
  const [selected, setSelected] = useState('all')
  const [asking, setAsking] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [viewing, setViewing] = useState(null) // {doc, chunks}
  const fileRef = useRef()
  const [insightStatus, setInsightStatus] = useState({})
  const [params, setParams] = useSearchParams()
  const insightsFor = params.get('insights')

  const load = useCallback(async () => {
    try {
      const [d, h] = await Promise.all([docApi.list(), docApi.history()])
      setDocs(d)
      setHistory(h)
    } catch (err) {
      setError(errorMessage(err))
    }
    docApi.insightStatus().then((rows) => setInsightStatus(Object.fromEntries(rows.map((r) => [r.document_id, r.status])))).catch(() => {})
  }, [])
  useEffect(() => { load() }, [load])
  useLive(['documents'], load) // document analysis finishes in the background and shows up live

  const upload = async (files) => {
    for (const file of files) {
      const ext = file.name.split('.').pop().toLowerCase()
      if (!['pdf', 'txt', 'docx'].includes(ext)) {
        toast.error(`${file.name}: only PDF, TXT and DOCX are supported`)
        continue
      }
      setUploading({ name: file.name, progress: 0 })
      try {
        const doc = await docApi.upload(file, (p) => setUploading({ name: file.name, progress: p }))
        toast.success(`${doc.filename} indexed into ${doc.num_chunks} chunks. Extracting requirements and deadlines in the background...`)
      } catch (err) {
        toast.error(`${file.name}: ${errorMessage(err)}`)
      }
    }
    setUploading(null)
    load()
  }

  const remove = async (doc) => {
    if (!window.confirm(`Delete "${doc.filename}" and its embeddings?`)) return
    try {
      await docApi.remove(doc.id)
      toast.success('Document deleted')
      load()
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const view = async (doc) => {
    try {
      setViewing({ doc, chunks: await docApi.chunks(doc.id) })
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const ask = async (q = question) => {
    const text = q.trim()
    if (text.length < 3) return setError('Type a question of at least 3 characters.')
    setQuestion(text)
    setAsking(true)
    setError('')
    try {
      const res = await docApi.ask({ question: text, document_ids: selected === 'all' ? null : [Number(selected)] })
      setResult(res)
      docApi.history().then(setHistory)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setAsking(false)
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Document Q&amp;A</h1>
          <p>Upload documents, then ask questions. Answers are generated only from the most relevant chunks, with sources.</p>
        </div>
      </div>

      <div className="grid grid-main">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="card-head">
              <div>
                <h2>Ask your documents</h2>
                <div className="sub">Semantic search over {docs?.length || 0} document{docs?.length === 1 ? '' : 's'}</div>
              </div>
              <select className="select" style={{ width: 220, height: 34 }} value={selected} onChange={(e) => setSelected(e.target.value)}>
                <option value="all">All documents</option>
                {docs?.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}
              </select>
            </div>
            <div className="card-body">
              <form className="row" onSubmit={(e) => { e.preventDefault(); ask() }}>
                <div className="search" style={{ flex: 1 }}>
                  <Search size={15} />
                  <input className="input" style={{ width: '100%', height: 40 }} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a question about your documents..." maxLength={1000} />
                </div>
                <VoiceButton onText={(t) => ask(t)} title="Ask by voice" />
                <button className="btn btn-primary" style={{ height: 40 }} disabled={asking}>
                  {asking ? <span className="spinner" /> : <MessageSquareText size={16} />} Ask
                </button>
              </form>
              {!result && !asking && (
                <div className="row mt-16" style={{ flexWrap: 'wrap', gap: 8 }}>
                  {EXAMPLES.map((q) => (
                    <button key={q} className="btn btn-sm" onClick={() => ask(q)}>{q}</button>
                  ))}
                </div>
              )}
              {error && <div className="alert error mt-16">{error}</div>}
            </div>
          </div>

          {asking && (
            <div className="card card-pad">
              <div className="row muted"><span className="spinner" /> Retrieving relevant chunks and generating the answer...</div>
            </div>
          )}

          {result && !asking && (
            <>
              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>Answer</h2>
                    <div className="sub">{result.question}</div>
                  </div>
                  <span className={`badge ${result.llm_used ? 'accent' : ''}`}>{result.llm_used ? 'LLM generated' : 'Extractive (no LLM key)'}</span>
                </div>
                <div className="card-body answer">
                  <ReactMarkdown>{result.answer}</ReactMarkdown>
                </div>
              </div>
              {result.sources.length > 0 && (
                <div className="card">
                  <div className="card-head">
                    <div>
                      <h2>Sources used</h2>
                      <div className="sub">The {result.sources.length} chunks retrieved from the vector database and sent to the model</div>
                    </div>
                  </div>
                  <div className="card-body">
                    <Sources sources={result.sources} query={result.question} />
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div className="grid" style={{ alignContent: 'start' }}>
          <div
            className={`dropzone ${drag ? 'drag' : ''}`}
            onClick={() => !uploading && fileRef.current.click()}
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload([...e.dataTransfer.files]) }}
          >
            <input ref={fileRef} type="file" hidden multiple accept=".pdf,.txt,.docx" onChange={(e) => { upload([...e.target.files]); e.target.value = '' }} />
            {uploading ? (
              <>
                <span className="spinner" style={{ color: 'var(--accent)' }} />
                <div className="big">{uploading.progress < 100 ? `Uploading ${uploading.progress}%` : 'Extracting, chunking and embedding...'}</div>
                <div className="small">{uploading.name}</div>
              </>
            ) : (
              <>
                <UploadCloud size={26} className="muted" />
                <div className="big">Upload documents</div>
                <div className="small">Drag and drop or click. PDF, TXT, DOCX up to 15 MB.</div>
              </>
            )}
          </div>

          <div className="card">
            <div className="card-head"><h2>Your documents</h2><span className="sub">{docs?.length || 0} files</span></div>
            {docs === null ? (
              <div className="empty"><span className="spinner" /></div>
            ) : docs.length === 0 ? (
              <Empty icon={FileText} title="No documents yet" text="Upload a file to build your knowledge base." />
            ) : (
              docs.map((d) => (
                <div key={d.id} className="list-item">
                  <div className="icon-box"><FileText size={16} /></div>
                  <div className="grow">
                    <div className="title" title={d.filename}>{d.filename}</div>
                    <div className="sub">{d.file_type.toUpperCase()} · {formatBytes(d.size_bytes)} · {d.num_chunks} chunks
                      {insightStatus[d.id] === 'ready' ? ' · analysed' : insightStatus[d.id] === 'failed' ? ' · analysis failed' : ' · analysing...'}</div>
                  </div>
                  <button className="btn btn-ghost btn-icon" title="Workflow insights: requirements, deadlines, actions, risks" onClick={() => setParams({ insights: d.id })}><Lightbulb size={15} /></button>
                  <button className="btn btn-ghost btn-icon" title="View chunks" onClick={() => view(d)}><Eye size={15} /></button>
                  <button className="btn btn-ghost btn-icon btn-danger" title="Delete" onClick={() => remove(d)}><Trash2 size={15} /></button>
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-head"><h2>Recent questions</h2><History size={16} className="muted" /></div>
            {history.length === 0 ? (
              <Empty title="No questions yet" />
            ) : (
              history.slice(0, 6).map((h) => (
                <div key={h.id} className="list-item" style={{ cursor: 'pointer' }} onClick={() => setResult({ ...h, query_id: h.id })}>
                  <div className="grow">
                    <div className="title">{h.question}</div>
                    <div className="sub">{h.sources.length} sources · {timeAgo(h.created_at)}</div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {insightsFor && (
        <DocumentInsights docId={Number(insightsFor)} onClose={() => setParams({})} />
      )}
      {viewing && (
        <Modal wide title={viewing.doc.filename} onClose={() => setViewing(null)}>
          <p className="muted small mb-16">
            {viewing.chunks.length} chunks · {viewing.doc.num_chars.toLocaleString()} characters. Each chunk is embedded and stored in the FAISS index.
          </p>
          {viewing.chunks.map((c) => (
            <div key={c.chunk_index} className="source">
              <div className="source-head"><span className="source-num">{c.chunk_index + 1}</span><span className="small muted">{c.text.length} chars</span></div>
              <div className="source-text">{c.text}</div>
            </div>
          ))}
        </Modal>
      )}
    </>
  )
}
