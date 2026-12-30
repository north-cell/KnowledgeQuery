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
