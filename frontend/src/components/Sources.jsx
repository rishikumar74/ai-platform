import { FileText } from 'lucide-react'

const STOP = new Set('the a an and or of to in on for is are was what how why when which who with does do can from this that my your'.split(' '))

export function highlight(text, query) {
  const words = [...new Set((query || '').toLowerCase().match(/[a-z0-9]{3,}/g) || [])].filter((w) => !STOP.has(w))
  if (!words.length) return text
  const re = new RegExp(`\\b(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})\\w*`, 'gi')
  const parts = []
  let last = 0
  text.replace(re, (m, _g, idx) => {
    parts.push(text.slice(last, idx), <mark key={idx}>{m}</mark>)
    last = idx + m.length
    return m
  })
  parts.push(text.slice(last))
  return parts
}

export default function Sources({ sources, query }) {
  if (!sources?.length) return null
  return (
    <div>
      {sources.map((s, i) => (
        <div key={`${s.document_id}-${s.chunk_index}`} className="source">
          <div className="source-head">
            <span className="source-num">{i + 1}</span>
            <FileText size={14} className="muted" />
            <span className="source-file">{s.filename}</span>
            <span className="badge">Chunk {s.chunk_index + 1}</span>
            <span className="score" title="Cosine similarity between the question and this chunk">
              <span className="bar"><div style={{ width: `${Math.max(4, Math.min(100, s.score * 100))}%` }} /></span>
              {s.score.toFixed(2)}
            </span>
          </div>
          <div className="source-text">{highlight(s.text, query)}</div>
        </div>
      ))}
    </div>
  )
}
