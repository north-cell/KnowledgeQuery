import MarkdownIt from 'markdown-it'
import hljs from 'highlight.js'
import xss from 'xss'

const markdown = new MarkdownIt({
  html:false,
  highlight(code, lang) {
    return lang && hljs.getLanguage(lang) ? hljs.highlight(code, {language:lang}).value : ''
  }
})
markdown.disable('image')
const filter = new xss.FilterXSS({
  whiteList:{...xss.whiteList, button:['type','class','data-cite','aria-label'], span:['class']},
  stripIgnoreTag:true
})

markdown.core.ruler.after('inline', 'citations', ({tokens, env, Token}) => {
  for (const block of tokens) {
    if (block.type !== 'inline') continue
    let inLink = false
    block.children = block.children.flatMap(token => {
      if (token.type === 'link_open') inLink = true
      if (token.type === 'link_close') inLink = false
      if (inLink || token.type !== 'text') return token
      const output = []
      const text = content => Object.assign(new Token('text','',0), {content})
      let start = 0
      for (const match of token.content.matchAll(/\[([1-9]\d*)\]/g)) {
        const ref = match[1]
        if (!env.validRefs.has(ref)) continue
        if (match.index > start) output.push(text(token.content.slice(start,match.index)))
        output.push(Object.assign(new Token('citation','button',0), {content:ref}))
        start = match.index + match[0].length
      }
      if (!start) return token
      if (start < token.content.length) output.push(text(token.content.slice(start)))
      return output
    })
  }
})
markdown.renderer.rules.citation = (tokens, index) => {
  const n = tokens[index].content
  return `<button type="button" class="cite-badge" data-cite="${n}" aria-label="查看溯源依据 ${n}">[${n}]</button>`
}

export function renderAnswer(text, evidence = []) {
  const validRefs = new Set(evidence.map(e => String(e.ref)))
  return filter.process(markdown.render(text || '', {validRefs}))
}
