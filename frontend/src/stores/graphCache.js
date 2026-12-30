import {ref, shallowReactive} from 'vue'

function sameIds(previous = [], next = []) {
  if (previous.length !== next.length) return false
  const ids = new Set(previous.map(item => item.id))
  return next.every(item => item.id != null && ids.delete(item.id))
}

export function hasInlineGraph(message, guest) {
  if (!message.run_id || message.type !== 'system') return false
  if (message.localGraph) return !!message.localGraph.result?.nodes?.length
  if (guest) return !!message.hasGraph
  return !!message.usage?.has_graph && (message.usage.graph_nodes ?? 1) > 0
}

export function createGraphCache(detail, viewport) {
  const entries = shallowReactive(new Map())
  const details = new Map()
  const expandedRunIds = ref([])
  const mobile = ref(!!viewport?.matches)
  const drawerGraphRunId = ref(null)
  const fullscreenRunId = ref(null)

  function trim() {
    mobile.value = !!viewport?.matches
    expandedRunIds.value = expandedRunIds.value.slice(mobile.value ? -1 : -2)
  }
  viewport?.addEventListener('change', trim)

  function collapse(id) {
    expandedRunIds.value = expandedRunIds.value.filter(other => other !== id)
  }
  function expand(id) {
    collapse(id)
    expandedRunIds.value.push(id)
    trim()
  }
  function clearCache() {
    entries.clear()
    details.clear()
    expandedRunIds.value = []
    drawerGraphRunId.value = fullscreenRunId.value = null
  }
  function seedGraph(id, graph) {
    if (!id || !graph) return graph
    const cached = entries.get(id)
    const previous = cached?.graph
    // The persisted snapshot can reorder the stream's nodes and edges. Keep
    // the original arrays so Cytoscape retains its viewport and positions.
    if (cached?.status === 'ready' && previous?.result && graph.result &&
        (!previous.cypher || previous.cypher === graph.cypher) &&
        sameIds(previous.result.nodes, graph.result.nodes) &&
        sameIds(previous.result.relationships, graph.result.relationships)) {
      if (previous.cypher || !graph.cypher) return previous
      graph = {...previous, cypher:graph.cypher}
    }
    entries.set(id, {graph, status:'ready', promise:Promise.resolve(graph)})
    return graph
  }

  // The drawer needs the same response for evidence and run metadata.
  // Pending runs must be refreshed, completed snapshots are immutable.
  function loadDetail(id) {
    if (details.has(id)) return details.get(id)
    const request = detail(id).then(({data}) => {
      if (details.get(id) === request) {
        if (['queued','running'].includes(data.status)) details.delete(id)
        if (data.graph) return {...data, graph:seedGraph(id, data.graph)}
      }
      return data
    }).catch(error => {
      if (details.get(id) === request) details.delete(id)
      throw error
    })
    details.set(id, request)
    return request
  }

  function loadGraph(id, local) {
    const cached = entries.get(id)
    if (cached && cached.status !== 'error') return cached.promise
    if (local) {
      seedGraph(id, local)
      return entries.get(id).promise
    }
    const entry = {status:'loading', graph:null}
    entry.promise = loadDetail(id).then(data => {
      if (entries.get(id) === entry) entries.set(id, {...entry, status:'ready', graph:data.graph})
      return entries.get(id)?.graph ?? data.graph
    }).catch(error => {
      if (entries.get(id) === entry) entries.set(id, {status:'error'})
      throw error
    })
    entries.set(id, entry)
    return entry.promise
  }

  return {entries, mobile, expandedRunIds, drawerGraphRunId, fullscreenRunId, expand, collapse,
    loadGraph, seedGraph, loadDetail, clearCache}
}

export const graphCache = createGraphCache(
  async id => (await import('../services/api.js')).agentApi.detail(id),
  globalThis.matchMedia?.('(max-width: 768px)')
)
