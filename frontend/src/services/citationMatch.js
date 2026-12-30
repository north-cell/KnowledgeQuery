export function matchesSentence(sentence, answer = '') {
  const text = answer.replace(/\[\d+\]/g, '')
  const line = sentence.trim().replace(/[。！？；]$/, '')
  return line.length > 1 && (text.includes(line) ||
    line.match(/\d+(?:\.\d+)?|[\u4e00-\u9fff]{2,}/g)?.some(word => text.includes(word)))
}
