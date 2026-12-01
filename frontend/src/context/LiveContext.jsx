import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { notificationApi, streamUrl } from '../api/client'

/**
 * Real-time sync. One EventSource per tab receives {topics, activity, events} for every change the
 * backend commits (yours, the AI monitor's, or another tab's). Pages subscribe to the topics they
 * show and refetch only then; nothing polls.
 */
const LiveContext = createContext(null)

export function LiveProvider({ children }) {
  const [connected, setConnected] = useState(false)
  const [notifications, setNotifications] = useState({ items: [], unread: 0 })
  const [feed, setFeed] = useState([]) // newest live activity / events, for "What changed"
  const subs = useRef(new Set())

  const loadNotifications = useCallback(() => notificationApi.list().then(setNotifications).catch(() => {}), [])

  useEffect(() => {
    loadNotifications()
    let es
    let retry
    let delay = 1000
    const open = () => {
      es = new EventSource(streamUrl())
      es.addEventListener('hello', () => { setConnected(true); delay = 1000 })
      es.onmessage = (e) => {
        let msg
        try { msg = JSON.parse(e.data) } catch { return }
        if (msg.type !== 'change') return
        if (msg.activity?.length || msg.events?.length) {
          const items = [
            ...msg.events.map((x) => ({ ...x, source: 'ai', live: true })),
            ...msg.activity.map((x) => ({ ...x, title: x.description, kind: x.action, source: 'activity', live: true })),
          ]
          setFeed((f) => [...items, ...f].slice(0, 40))
        }
        if (msg.topics.includes('notifications')) loadNotifications()
        subs.current.forEach((s) => {
          if (s.topics.some((t) => msg.topics.includes(t))) s.fire(msg)
        })
      }
      es.onerror = () => {
        setConnected(false)
        es.close()
        retry = setTimeout(open, delay)
        delay = Math.min(delay * 2, 30000) // back off while the backend is down
      }
    }
    open()
    return () => { clearTimeout(retry); es?.close() }
  }, [loadNotifications])

  const subscribe = useCallback((topics, cb) => {
    const entry = { topics, fire: cb }
    subs.current.add(entry)
    return () => subs.current.delete(entry)
  }, [])

  return (
    <LiveContext.Provider value={{ connected, subscribe, notifications, loadNotifications, feed }}>{children}</LiveContext.Provider>
  )
}

export const useLiveContext = () => useContext(LiveContext)

/** Call `callback` (debounced) whenever one of `topics` changes on the server. */
export function useLive(topics, callback, delay = 400) {
  const live = useContext(LiveContext)
  const cbRef = useRef(callback)
  cbRef.current = callback
  const key = topics.join(',')
  useEffect(() => {
    if (!live) return undefined
    let t
    const off = live.subscribe(key.split(','), (msg) => {
      clearTimeout(t)
      t = setTimeout(() => cbRef.current(msg), delay)
    })
    return () => { clearTimeout(t); off() }
  }, [live, key, delay])
}
