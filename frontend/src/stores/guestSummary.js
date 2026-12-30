export function lightweight(sessions) {
  return sessions.slice(0, 10).map(({id, type, title, messages}) => ({
    id, type, title,
    messages:messages.slice(-30).map(message => {
      const {type, content, run_id, status, tool, scope, routeInfo, rewrittenQuery, toolStatuses, allEmpty} = message
      const summary = {type, content, run_id, status, tool, scope, routeInfo, rewrittenQuery, toolStatuses, allEmpty}
      if (type === 'user' && message.hasImage) {
        summary.hasImage = true
        const clue = message.visionSummary
        if (typeof clue === 'string' && !/data:image|base64,|blob:/i.test(clue)) {
          summary.visionSummary = Array.from(clue.replace(/\s+/g,' ').trim()).slice(0,120).join('')
        }
      }
      if (type === 'system') {
        summary.hasGraph = Boolean(message.localGraph?.result?.nodes?.length || message.localGraph?.nodes?.length || message.hasGraph)
        summary.evidenceSummary = (message.evidence ?? message.evidenceSummary ?? []).map(
          ({ref, title, source_type, locator, checked_at, urls}) =>
            ({ref, title, source_type, locator, checked_at, urls:urls?.slice(0,2) ?? []}))
      }
      return summary
    }),
  }))
}
