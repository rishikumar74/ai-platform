import { useCallback, useEffect, useRef, useState } from 'react'

const Recognition = typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null

/**
 * Voice input with the browser's built-in Web Speech API (Chrome, Edge, Safari). Audio is processed
 * by the browser's speech service; nothing extra is installed and no audio reaches our backend.
 * onText(finalText) fires when the user stops speaking; interim text is exposed for live display.
 */
export default function useVoice(onText, lang = 'en-IN') {
  const [listening, setListening] = useState(false)
  const [interim, setInterim] = useState('')
  const [error, setError] = useState('')
  const rec = useRef(null)
  const cb = useRef(onText)
  cb.current = onText

  useEffect(() => () => rec.current?.abort(), [])

  const start = useCallback(() => {
    if (!Recognition) {
      setError('Voice input is not supported in this browser. Use Chrome or Edge.')
      return
    }
    setError('')
    const r = new Recognition()
    r.lang = lang
    r.interimResults = true
    r.maxAlternatives = 1
    r.continuous = false
    let finalText = ''
    r.onresult = (e) => {
      let text = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) finalText += e.results[i][0].transcript
        else text += e.results[i][0].transcript
      }
      setInterim(finalText + text)
    }
    r.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') setError('Microphone permission was denied. Allow it in the browser address bar.')
      else if (e.error === 'no-speech') setError('No speech heard. Try again.')
      else if (e.error === 'network') setError('Voice recognition needs an internet connection in this browser.')
      else if (e.error !== 'aborted') setError(`Voice input error: ${e.error}`)
    }
    r.onend = () => {
      setListening(false)
      setInterim('')
      if (finalText.trim()) cb.current(finalText.trim())
    }
    rec.current = r
    try {
      r.start()
      setListening(true)
    } catch {
      setListening(false)
    }
  }, [lang])

  const stop = useCallback(() => rec.current?.stop(), [])

  return { supported: !!Recognition, listening, interim, error, start, stop }
}
