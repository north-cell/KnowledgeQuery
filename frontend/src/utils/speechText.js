const readable = /[\p{L}\p{N}]/u
const ending = /[。！？；.!?;]$/

export function cleanTextForSpeech(raw) {
  return String(raw ?? '')
    .replace(/```[\s\S]*?(?:```|$)/g, '')
    .replace(/\[用户已终止回答\]|【(?:基于知识图谱|AI回答)】/g, '')
    .replace(/\[\s*E?\d+(?:\s*[,，]\s*E?\d+)*\s*\]/gi, '')
    .replace(/!?\[([^\]\n]+)\]\(https?:\/\/[^)\n]+\)/gi, '$1')
    .replace(/https?:\/\/[^\s<]+/gi, '')
    .split(/\r?\n/)
    .map(rawLine => {
      let line = rawLine.trim().replace(/^(?:>\s*)+/, '')
      if (/^(?:[-*_]\s*){3,}$/.test(line) || /^\|?\s*:?-+:?(?:\s*\|\s*:?-+:?)*\s*\|?$/.test(line)) return ''
      const headingOrList = /^(?:#{1,6}\s*|[-+*]\s+|\d+[.)]\s+)/
      const needsStop = headingOrList.test(line)
      line = line.replace(headingOrList, '')
        .replace(/\*+|__|~~|`+/g, '')
        .replace(/^\||\|$/g, '').replace(/\s*\|\s*/g, '，')
        .replace(/[0-9#*]\uFE0F?\u20E3/gu, '')
        .replace(/[\p{Extended_Pictographic}\p{Emoji_Modifier}\p{Regional_Indicator}\uFE0F\u200D]/gu, '')
        .replace(/(^|\s)[#=~_·•★]+(?=\s|$)/g, '$1')
        .replace(/[ \t]+/g, ' ')
        .replace(/([，、：。！？；])(?:\s*[，、：。！？；])+/g, '$1')
        .replace(/([,.!?;:])(?:\s*\1)+/g, '$1')
        .trim()
      if (!readable.test(line)) return ''
      return needsStop && !ending.test(line) ? line + '。' : line
    })
    .filter(Boolean).join('\n')
}

export function splitSpeechChunks(text, maxLen = 120) {
  const chunks = []
  const limit = Math.max(1, Math.floor(maxLen) || 120)
  for (const sentence of String(text ?? '').match(/[^。！？；\n]+[。！？；]*/g) ?? []) {
    const trimmed = sentence.trim()
    if (!readable.test(trimmed)) continue
    if (Array.from(trimmed).length <= limit) {
      chunks.push(trimmed)
      continue
    }
    let chunk = []
    for (const phrase of trimmed.split(/(?<=[，、：])/)) {
      const chars = Array.from(phrase.trim())
      if (chunk.length && chunk.length + chars.length > limit) {
        chunks.push(chunk.join(''))
        chunk = []
      }
      for (let i = 0; i < chars.length; i += limit) {
        const part = chars.slice(i, i + limit)
        if (part.length === limit) chunks.push(part.join(''))
        else chunk.push(...part)
      }
    }
    if (chunk.length) chunks.push(chunk.join(''))
  }
  return chunks
}
