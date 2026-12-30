import test from 'node:test'
import assert from 'node:assert/strict'
import {renderAnswer} from '../src/services/markdownAnswer.js'
import {accountError} from '../src/services/accountError.js'
import {trusted} from '../src/services/stream.js'
import {lightweight} from '../src/stores/guestSummary.js'

test('MarkdownAnswer enables only known refs outside code and links', () => {
  const text = '说明[1][2][99] `arr[1]` [链接[1]](https://example.org)\n\n```js\narr[1]\n```'
  assert.doesNotMatch(renderAnswer(text), /<button/)
  const html = renderAnswer(text, [{ref:'1'},{ref:2}])
  assert.deepEqual(html.match(/data-cite="\d+"/g), ['data-cite="1"', 'data-cite="2"'])
  assert.match(html, /\[99\]/)
  assert.match(html, /<code>arr\[1\]<\/code>/)
  assert.match(html, /链接\[1\]<\/a>/)
})

test('MarkdownAnswer escapes forged markup and rejects script links', () => {
  const html = renderAnswer('<script>alert(1)</script> <img src=x onerror=alert(1)> <button onclick="bad()" data-cite="1">x</button> [点我](javascript:alert(1))', [{ref:'1'}])
  assert.doesNotMatch(html, /<(script|img|button|a\s)|<[^>]*\son\w+=/i)
})

test('allow only official museum websites', () => {
  for (const host of ['www.chnmuseum.cn','m.chnmuseum.cn','en.chnmuseum.cn','chnmuseum.cn',
    'www.britishmuseum.org','britishmuseum.org','artmuseum.princeton.edu','harvardartmuseums.org','www.harvardartmuseums.org']) {
    assert.ok(trusted('https://' + host + '/item'))
  }
  for (const url of ['data:text/plain,hello','javascript:alert(1)','https://github.com/test','https://bad.org',
    'https://user:pass@www.chnmuseum.cn','https://www.chnmuseum.cn.bad.org']) assert.equal(trusted(url),false)
})

test('guest summaries survive resaving with no excerpts, graphs or event history', () => {
  const item = {ref:'1', title:'鼎', source_type:'public_knowledge', locator:'L2', checked_at:'2026-12-21', urls:['a','b','c']}
  const message = {type:'system', content:'鼎[1]', evidence:[{...item, excerpt:'secret'}],
    localGraph:{nodes:['secret']}, localEvents:[{payload:'secret'}]}
  const result = lightweight(Array(12).fill({messages:Array(35).fill(message)}))
  assert.equal(result.length,10)
  assert.equal(result[0].messages.length,30)
  assert.equal(result[0].messages[0].hasGraph,true)
  assert.deepEqual(result[0].messages[0].evidenceSummary,[{...item,urls:['a','b']}])
  assert.deepEqual(lightweight(result),result)
  assert.doesNotMatch(JSON.stringify(result), /secret|excerpt|localGraph|localEvents/)
})

test('account errors support FastAPI and both API envelopes', () => {
  assert.equal(accountError({detail:[{msg:'Value error, 输入有误'}]}),'输入有误')
  assert.equal(accountError({error:{message:'错误'}}),'错误')
  assert.equal(accountError({message:'失败'}),'失败')
  assert.equal(accountError({},'默认'),'默认')
})
