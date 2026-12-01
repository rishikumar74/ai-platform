import axios from 'axios'

// Requests go to /api and the Vite dev server proxies them to FastAPI (see vite.config.js).
const api = axios.create({ baseURL: '/api', timeout: 120000 })

const TOKEN_KEY = 'nexus_token'
export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

api.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (res) => res,
  (error) => {
    if (error.response?.status === 401 && !error.config.url.includes('/auth/login')) {
      setToken(null)
      if (!window.location.pathname.startsWith('/login')) window.location.href = '/login?expired=1'
    }
    return Promise.reject(error)
  },
)

/** Turn any axios error into a readable sentence for the UI. */
export function errorMessage(error) {
  if (!error.response) {
    return 'Cannot reach the backend server. Make sure it is running on http://127.0.0.1:8000.'
  }
  const detail = error.response.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join('; ')
  if (error.response.status === 500) return 'Server error. Check the backend console for details.'
  return `Request failed (${error.response.status}).`
}

export const authApi = {
  login: (data) => api.post('/auth/login', data).then((r) => r.data),
  register: (data) => api.post('/auth/register', data).then((r) => r.data),
  me: () => api.get('/auth/me').then((r) => r.data),
  updateProfile: (data) => api.put('/auth/me', data).then((r) => r.data),
}

export const taskApi = {
  list: (params) => api.get('/tasks', { params }).then((r) => r.data),
  create: (data) => api.post('/tasks', data).then((r) => r.data),
  update: (id, data) => api.put(`/tasks/${id}`, data).then((r) => r.data),
  toggle: (id) => api.patch(`/tasks/${id}/toggle`).then((r) => r.data),
  remove: (id) => api.delete(`/tasks/${id}`),
  breakdown: (data) => api.post('/tasks/breakdown', data).then((r) => r.data),
  saveBreakdown: (data) => api.post('/tasks/breakdown/save', data).then((r) => r.data),
  start: (id) => api.post(`/tasks/${id}/start`).then((r) => r.data),
}

export const docApi = {
  list: () => api.get('/documents').then((r) => r.data),
  upload: (file, onProgress) => {
    const form = new FormData()
    form.append('file', file)
    return api
      .post('/documents/upload', form, {
        onUploadProgress: (e) => onProgress && e.total && onProgress(Math.round((e.loaded / e.total) * 100)),
      })
      .then((r) => r.data)
  },
  chunks: (id) => api.get(`/documents/${id}/chunks`).then((r) => r.data),
  remove: (id) => api.delete(`/documents/${id}`),
  ask: (data) => api.post('/documents/ask', data).then((r) => r.data),
  history: () => api.get('/documents/ask/history').then((r) => r.data),
  insights: (id) => api.get(`/documents/${id}/insights`).then((r) => r.data),
  insightStatus: () => api.get('/insights/documents').then((r) => r.data),
  analyze: (id) => api.post(`/documents/${id}/analyze`).then((r) => r.data),
  plan: (id, data) => api.post(`/documents/${id}/plan`, data || {}).then((r) => r.data),
}

export const agentApi = {
  sessions: () => api.get('/agent/sessions').then((r) => r.data),
  session: (id) => api.get(`/agent/sessions/${id}`).then((r) => r.data),
  removeSession: (id) => api.delete(`/agent/sessions/${id}`),
  run: (data) => api.post('/agent/run', data).then((r) => r.data),
}

export const analyticsApi = {
  summary: (days = 14) => api.get('/analytics/summary', { params: { days } }).then((r) => r.data),
  predictions: () => api.get('/analytics/predictions').then((r) => r.data),
  activity: (limit = 15) => api.get('/analytics/activity', { params: { limit } }).then((r) => r.data),
}

export const goalApi = {
  list: () => api.get('/goals').then((r) => r.data),
  create: (data) => api.post('/goals', data).then((r) => r.data),
  update: (id, data) => api.put(`/goals/${id}`, data).then((r) => r.data),
  remove: (id) => api.delete(`/goals/${id}`),
  executionPlan: (id, data) => api.post(`/goals/${id}/execution-plan`, data || {}).then((r) => r.data),
  replan: (id) => api.post(`/goals/${id}/replan`).then((r) => r.data),
}

export const searchApi = {
  search: (params) => api.get('/search', { params }).then((r) => r.data),
}

export const adminApi = {
  stats: () => api.get('/admin/stats').then((r) => r.data),
  users: () => api.get('/admin/users').then((r) => r.data),
  updateUser: (id, data) => api.patch(`/admin/users/${id}`, data).then((r) => r.data),
  removeUser: (id) => api.delete(`/admin/users/${id}`),
}

// ---------- v3: intelligence layer ----------
export const intelApi = {
  commandCenter: () => api.get('/intel/command-center').then((r) => r.data),
  priorities: () => api.get('/intel/priorities').then((r) => r.data),
  risk: () => api.get('/intel/risk').then((r) => r.data),
  whatIf: (data) => api.post('/intel/what-if', data).then((r) => r.data),
  ask: (question) => api.post('/intel/ask', { question }).then((r) => r.data),
  changes: (hours = 24) => api.get('/intel/changes', { params: { hours } }).then((r) => r.data),
  dailyPlan: () => api.get('/intel/daily-plan').then((r) => r.data),
  regenerateDaily: () => api.post('/intel/daily-plan/regenerate').then((r) => r.data),
  saveDaily: (data) => api.put('/intel/daily-plan', data).then((r) => r.data),
  weeklyReview: () => api.get('/intel/weekly-review').then((r) => r.data),
  coach: () => api.get('/intel/coach').then((r) => r.data),
  coachReschedule: () => api.post('/intel/coach/reschedule').then((r) => r.data),
}

export const planApi = {
  list: (params) => api.get('/plans', { params }).then((r) => r.data),
  get: (id) => api.get(`/plans/${id}`).then((r) => r.data),
  approve: (id, exclude = []) => api.post(`/plans/${id}/approve`, { exclude }).then((r) => r.data),
  reject: (id, reason = '') => api.post(`/plans/${id}/reject`, { reason }).then((r) => r.data),
}

export const meetingApi = {
  process: (data) => api.post('/meetings/process', data).then((r) => r.data),
  list: () => api.get('/meetings').then((r) => r.data),
}

export const memoryApi = {
  list: () => api.get('/memory').then((r) => r.data),
  add: (data) => api.post('/memory', data).then((r) => r.data),
  update: (id, data) => api.put(`/memory/${id}`, data).then((r) => r.data),
  remove: (id) => api.delete(`/memory/${id}`),
  prefs: () => api.get('/memory/preferences').then((r) => r.data),
  savePrefs: (data) => api.put('/memory/preferences', data).then((r) => r.data),
}

export const notificationApi = {
  list: (limit = 30) => api.get('/notifications', { params: { limit } }).then((r) => r.data),
  read: (id) => api.post(`/notifications/${id}/read`),
  readAll: () => api.post('/notifications/read-all'),
}

/** URL for the live Server-Sent Events stream (EventSource cannot send headers, so the token is a query param). */
export const streamUrl = () => `/api/stream?token=${encodeURIComponent(getToken() || '')}`

export const systemApi = {
  health: () => api.get('/health').then((r) => r.data),
}

export default api
