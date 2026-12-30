import { reactive } from 'vue'
import { readStorage, saveStorage } from './auth'

export const SESSION_TYPE_TITLES = {1:'新对话', 2:'新知识库问答', 3:'新知识图谱问答'}
export const questionTitle = content => Array.from(content).slice(0, 22).join('')

const key = 'guest_sessions_v1'

function lightweight(sessions) {
  return sessions.slice(0, 10).map(({id, type, title, messages}) => ({
    id, type, title,
    messages:messages.slice(-30).map(({type, content, run_id, status, tool, scope}) =>
      ({type, content, run_id, status, tool, scope})),
  }))
}

function restore() {
  try {
    const sessions = JSON.parse(readStorage(key) || '[]')
    return lightweight(sessions.filter(s => typeof s.id === 'string' && [1,2,3].includes(s.type)
      && typeof s.title === 'string' && Array.isArray(s.messages)
      && s.messages.every(m => ['user','system'].includes(m.type) && typeof m.content === 'string')))
  } catch {
    saveStorage(key, null)
    return []
  }
}

export const guestSessions = reactive(restore())

export function newGuestSession(title, type) {
  return {id:crypto.randomUUID(), title, type, messages:[]}
}

export function persistGuestSessions() {
  guestSessions.splice(10)
  const records = lightweight(guestSessions)
  while (true) {
    try {
      localStorage.setItem(key, JSON.stringify(records))
      return
    } catch (error) {
      if (error.name !== 'QuotaExceededError' || !records.length) return
      records.pop()
    }
  }
}

export function nameGuestSession(id, content) {
  const session = guestSessions.find(item => item.id === id)
  if (session && !session.messages.length && session.title === SESSION_TYPE_TITLES[session.type]) {
    session.title = questionTitle(content)
    persistGuestSessions()
  }
}

export function saveGuestMessages(id, messages) {
  const index = guestSessions.findIndex(session => session.id === id)
  if (index < 0) return
  const [session] = guestSessions.splice(index, 1)
  session.messages = messages.slice(-30)
  guestSessions.unshift(session)
  persistGuestSessions()
}

export function recentHistory(messages) {
  const history = []
  let remaining = 4000
  for (const item of messages.slice(-6).reverse()) {
    if (!remaining || !item.content) break
    const content = Array.from(item.content).slice(-remaining)
    remaining -= content.length
    history.unshift({role:item.type === 'user' ? 'user' : 'assistant', content:content.join('')})
  }
  return history
}
