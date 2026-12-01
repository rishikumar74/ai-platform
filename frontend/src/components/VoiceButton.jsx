import { Mic, MicOff, Square } from 'lucide-react'
import useVoice from '../hooks/useVoice'

/**
 * Microphone button for voice search. Put it next to any input: the recognised text is passed to
 * onText (usually "fill the box and submit"). While listening, the live transcript shows as a hint.
 */
export default function VoiceButton({ onText, size = 40, title = 'Search by voice' }) {
  const v = useVoice(onText)
  if (!v.supported) {
    return (
      <button type="button" className="btn btn-icon voice-btn" style={{ width: size, height: size }} disabled title="Voice input needs Chrome, Edge or Safari">
        <MicOff size={16} />
      </button>
    )
  }
  return (
    <span className="voice-wrap">
      <button
        type="button"
        className={`btn btn-icon voice-btn ${v.listening ? 'listening' : ''}`}
        style={{ width: size, height: size }}
        onClick={v.listening ? v.stop : v.start}
        title={v.listening ? 'Stop listening' : title}
        aria-label={v.listening ? 'Stop listening' : title}
      >
        {v.listening ? <Square size={14} /> : <Mic size={16} />}
      </button>
      {(v.listening || v.error) && (
        <span className={`voice-hint ${v.error ? 'err' : ''}`}>{v.error || v.interim || 'Listening... speak now'}</span>
      )}
    </span>
  )
}
