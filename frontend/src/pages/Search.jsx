import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileText, MessageSquareText, Search as SearchIcon } from 'lucide-react'
import { docApi, errorMessage, searchApi } from '../api/client'
import { Empty } from '../components/Common'
import { highlight } from '../components/Sources'
import VoiceButton from '../components/VoiceButton'

const EXAMPLES = ['rules for releasing to production', 'how long can I be absent without notice', 'report formatting requirements', 'money allocated for the mobile app']

export default function SearchPage() {
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [k, setK] = useState(8)
  const [doc, setDoc] = useState('')
  const [docs, setDocs] = useState([])
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => { docApi.list().then(setDocs).catch(() => {}) }, [])

  const run = async (query = q) => {
    const text = query.trim()
    if (text.length < 2) return setError('Type at least 2 characters.')
    setQ(text)
    setLoading(true)
    setError('')
    try {
      setData(await searchApi.search({ q: text, k, document_id: doc || undefined }))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Semantic Search</h1>
          <p>Search your documents by meaning, not exact words. Results come straight from the vector database, ranked by similarity.</p>
        </div>
      </div>

      <div className="card mb-16">
        <div className="card-body">
          <form className="row" style={{ flexWrap: 'wrap' }} onSubmit={(e) => { e.preventDefault(); run() }}>
            <div className="search" style={{ flex: 1, minWidth: 240 }}>
              <SearchIcon size={15} />
              <input className="input" style={{ width: '100%', height: 42 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Describe what you are looking for..." maxLength={500} autoFocus />
            </div>
            <VoiceButton onText={(t) => run(t)} size={42} />
            <select className="select" style={{ width: 200, height: 42 }} value={doc} onChange={(e) => setDoc(e.target.value)}>
              <option value="">All documents</option>
              {docs.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}
            </select>
            <select className="select" style={{ width: 120, height: 42 }} value={k} onChange={(e) => setK(Number(e.target.value))}>
              {[5, 8, 12, 20].map((n) => <option key={n} value={n}>Top {n}</option>)}
            </select>
            <button className="btn btn-primary" style={{ height: 42 }} disabled={loading}>
              {loading ? <span className="spinner" /> : <SearchIcon size={16} />} Search
            </button>
          </form>
          {!data && (
            <div className="row mt-16" style={{ flexWrap: 'wrap', gap: 8 }}>
              {EXAMPLES.map((e) => <button key={e} className="btn btn-sm" onClick={() => run(e)}>{e}</button>)}
            </div>
          )}
          {error && <div className="alert error mt-16">{error}</div>}
        </div>
      </div>

      {data ? (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>{data.results.length} matching passage{data.results.length === 1 ? '' : 's'}</h2>
              <div className="sub">Found in {data.took_ms} ms · embeddings: {data.embedding}</div>
            </div>
            <button className="btn btn-sm" onClick={() => navigate('/knowledge')}><MessageSquareText size={14} /> Ask a question instead</button>
          </div>
          {data.results.length === 0 ? (
            <Empty icon={FileText} title="No matches" text="Upload documents on the Document Q&A page, or try other words." />
          ) : (
            data.results.map((r, i) => (
              <div key={`${r.document_id}-${r.chunk_index}`} className="result">
                <span className="rank">{i + 1}</span>
                <div className="body">
                  <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <FileText size={14} className="muted" />
                    <span className="source-file">{r.filename}</span>
                    <span className="badge">Chunk {r.chunk_index + 1}</span>
                    <span className="score" title="Cosine similarity between your query and this passage">
                      <span className="bar"><div style={{ width: `${Math.max(4, Math.min(100, r.score * 100))}%` }} /></span>
                      {(r.score * 100).toFixed(0)}% match
                    </span>
                  </div>
                  <div className="text">{highlight(r.text, data.query)}</div>
                </div>
              </div>
            ))
          )}
        </div>
      ) : (
        <div className="how">
          <div className="how-step"><div className="n">STEP 1</div><div className="t">Embed the query</div><div className="d">Your text becomes a vector using the same model as the documents.</div></div>
          <div className="how-step"><div className="n">STEP 2</div><div className="t">Vector search</div><div className="d">FAISS compares it with every stored chunk by cosine similarity.</div></div>
          <div className="how-step"><div className="n">STEP 3</div><div className="t">Rank</div><div className="d">The closest chunks are returned, best first, with their score.</div></div>
          <div className="how-step"><div className="n">STEP 4</div><div className="t">No LLM needed</div><div className="d">Search works offline. Use Document Q&A for written answers.</div></div>
        </div>
      )}
    </>
  )
}
