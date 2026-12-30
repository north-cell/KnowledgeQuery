export const sourceLabels = {
  auto:'智能自动', public_kb:'国博资料库', overseas_kg:'海外图谱', personal_kb:'我的知识库',
}

export function recordStep(message, {type, payload}) {
  if (type === 'vision.analyzed') {
    message.visionInfo = payload
  } else if (type === 'query.rewritten') {
    message.rewrittenQuery = payload.changed ? payload.rewritten : ''
  } else if (type === 'route.decided') {
    message.routeInfo = payload
  } else if (type === 'tool.finished') {
    message.toolStatuses ??= {}
    message.toolStatuses[payload.name] = payload.status
    if (payload.scope) message.scope = payload.scope
  } else return
  const statuses = message.toolStatuses || {}
  const paths = message.routeInfo?.sources?.map(s => s === 'overseas_kg' ? 'neo4j.query' : 'search_docs')
    ?? ['search_docs','neo4j.query'].filter(key => key in statuses)
  message.allEmpty = paths.length > 0 && paths.every(key => statuses[key] === 'empty')
}

export function restoreUsage(message, usage) {
  if (!usage) return
  if (usage.vision) message.visionInfo = usage.vision
  const {route, source_mode, sources, fallback, reason} = usage
  if (route) message.routeInfo = {route, source_mode, sources, fallback, reason}
  if (usage.query_changed) message.rewrittenQuery = usage.rewritten_query
  if (usage.kb_id) message.scope = usage.kb_id === 'public' ? 'public' : 'personal'
  for (const [name, status] of Object.entries(usage.tool_statuses || {})) {
    recordStep(message, {type:'tool.finished', payload:{name, status}})
  }
}

export function badge(message) {
  if (message.routeInfo?.route === 'general_qa') return '文博科普回答'
  const statuses = message.toolStatuses || {}
  const hits = []
  if (statuses.search_docs === 'ok') hits.push(message.scope === 'personal' ? '我的知识库' : '国博资料库')
  if (statuses['neo4j.query'] === 'ok') hits.push(hits.length ? '海外图谱' : '海外三馆图谱')
  return hits.length ? '命中：' + hits.join(' · ') : ''
}

const national = ['孝端皇后九龙九凤冠有何特色？','介绍一下后母戊青铜方鼎','人面鱼纹彩陶盆是什么年代的？']
const overseas = ['大英博物馆的青花瓷算盘架是什么？','普林斯顿大学艺术博物馆的清芬斋墨锭','哈佛艺术博物馆的四蝉玉环']
export function recommendations(message, mode) {
  if ((message.allEmpty ?? (message.tool === 'empty')) && message.status === 'completed' && message.scope !== 'personal') {
    if (mode === 2 || message.routeInfo?.route === 'public_kb') return national
    if (mode === 3 || message.routeInfo?.route === 'overseas_kg') return overseas
    if (message.routeInfo?.route === 'both') return [national[1], overseas[0], national[2]]
  }
  return []
}

export function recentHistory(messages) {
  const history = []
  let remaining = 4000
  for (let i = messages.length - 1; i >= 0 && remaining && history.length < 6; i--) {
    const item = messages[i]
    if (item.status === 'failed' || messages[i+1]?.status === 'failed' && item.type === 'user') continue
    const text = item.content?.trim().replace(/\[用户已终止回答\]$/, '').trim()
    if (!text || item.type !== 'user' && text.includes('恕不臆测')) continue
    const clue = item.type === 'user' && item.visionSummary
    const chars = Array.from(clue ? `[用户上传文物图识别线索：${clue}] ${text}` : text)
    const content = (item.type === 'user' ? chars : chars.slice(0,500)).slice(-remaining)
    remaining -= content.length
    history.unshift({role:item.type === 'user' ? 'user' : 'assistant', content:content.join('')})
  }
  return history
}
