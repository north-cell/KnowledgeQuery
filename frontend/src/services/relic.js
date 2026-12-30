import {parseMuseumName, trustedImage} from './stream.js'

export function cleanField(value) {
  if (Array.isArray(value)) return value.map(cleanField).filter(Boolean).join('、')
  if (!['number','string'].includes(typeof value)) return ''
  const text = String(value).trim()
  return /^(暂无|不明|未知|无|无图片|null|none|-)$/i.test(text) ||
    /github\.com|source_key|source_row|element_id|matrials/i.test(text) ? '' : text
}

export function materials(props) {
  const parts = [props.material_name, props.matrials]
    .flatMap(value => cleanField(value).split(/[,，、;；|/]/)).map(cleanField).filter(Boolean)
  return [...new Set(parts)].join('、')
}

export const isKind = (node, label) => node?.labels?.includes(label)
export function nodeName(node) {
  const p = node?.properties || {}
  const name = cleanField(p.name)
  if (isKind(node, 'Museum')) return parseMuseumName(cleanField(p.museum_name) || name).name || '博物馆'
  return name || (isKind(node, 'Image') ? '馆藏影像' : '未定名文物')
}

export function adjacent(result, node, edgeType, label) {
  const ids = new Set()
  for (const r of result.relationships || []) {
    if (r.type !== edgeType) continue
    if (r.source === node.id) ids.add(r.target)
    if (r.target === node.id) ids.add(r.source)
  }
  return result.nodes.filter(n => ids.has(n.id) && isKind(n, label))
}

export function imageUrl(result, node) {
  const direct = node.properties?.img_url
  if (trustedImage(direct)) return direct
  return adjacent(result, node, 'HAS_IMAGE', 'Image').map(n => n.properties?.img_url).find(trustedImage)
}
