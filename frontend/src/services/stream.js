export async function* frames(body, trailing = false) {
  const decoder = new TextDecoder()
  let buffer = ''
  for await (const bytes of body) {
    buffer += decoder.decode(bytes, { stream: true })
    const blocks = buffer.split(/\r?\n\r?\n/)
    buffer = blocks.pop()
    for (const block of blocks) {
      const line = block.split(/\r?\n/).find(s => s.startsWith('data:'))
      if (line) yield line.replace(/^data: ?/, '')
    }
  }
  if (trailing && buffer.startsWith('data: ')) yield buffer.slice(6)
}

export async function* legacy(body) {
  for await (const data of frames(body, true)) {
    if (!['[START]', '[DONE]'].includes(data)) yield data
  }
}

export function accept(run, sid, event) {
  if (run.closed || run.sid !== sid || event.run_id !== run.run_id || event.seq <= run.seq) return false
  if (event.seq !== run.seq + 1) throw new Error('missing event')
  run.seq = event.seq
  return true
}

export function trusted(value) {
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password &&
      ['www.chnmuseum.cn', 'm.chnmuseum.cn', 'en.chnmuseum.cn', 'chnmuseum.cn',
        'britishmuseum.org', 'www.britishmuseum.org', 'artmuseum.princeton.edu',
        'harvardartmuseums.org', 'www.harvardartmuseums.org'].includes(url.host)
  } catch { return false }
}

const imageHosts = new Set(['media.britishmuseum.org', 'media.artmuseum.princeton.edu', 'nrs.hvrd.art'])

export function trustedImage(value) {
  if (typeof value !== 'string' || value.length > 400 || /[\x00-\x20\\]/.test(value) ||
      !/^https:\/\/[^/@?#]+(?:[/?#]|$)/i.test(value)) return false
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && !url.username && !url.password && !url.port &&
      imageHosts.has(url.hostname)
  } catch { return false }
}

export function parseMuseumName(raw) {
  const text = String(raw ?? '').trim()
  const match = text.match(/^(.+?)\s*[(（](.+)[)）]$/)
  return match ? {name:match[1].trim(), subtitle:match[2].trim()} : {name:text, subtitle:''}
}

const museums = [
  [/大英博物馆|British Museum/i, 'https://www.britishmuseum.org/'],
  [/普林斯顿|Princeton/i, 'https://artmuseum.princeton.edu/'],
  [/哈佛|Harvard/i, 'https://harvardartmuseums.org/'],
]

export function museumOfficialUrl(raw) {
  const url = museums.find(([pattern]) => pattern.test(raw))?.[1]
  return trusted(url) ? url : ''
}
