export function formatDate(value, opts = {}) {
  if (!value) return ''
  const d = typeof value === 'string' && value.length === 10 ? new Date(value + 'T00:00:00') : new Date(value)
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', ...opts })
}

/** Backend timestamps are UTC without a "Z"; add it so the browser converts to local time. */
export function parseUtc(value) {
  if (!value) return null
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z')
}

export function timeAgo(value) {
  const d = parseUtc(value)
  if (!d) return ''
  const s = Math.floor((Date.now() - d.getTime()) / 1000)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  if (s < 86400 * 7) return `${Math.floor(s / 86400)} d ago`
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

export function daysUntil(dateStr) {
  if (!dateStr) return null
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const d = new Date(dateStr + 'T00:00:00')
  return Math.round((d - today) / 86400000)
}

export function deadlineLabel(dateStr) {
  const n = daysUntil(dateStr)
  if (n === null) return ''
  if (n < 0) return `${-n} day${n === -1 ? '' : 's'} overdue`
  if (n === 0) return 'Due today'
  if (n === 1) return 'Due tomorrow'
  return `Due ${formatDate(dateStr)}`
}

export function formatBytes(b) {
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  return `${(b / 1024 / 1024).toFixed(1)} MB`
}

export const initials = (name = '') =>
  name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')

export const STATUS_LABELS = { todo: 'To do', in_progress: 'In progress', completed: 'Completed' }
