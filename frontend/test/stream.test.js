import test from 'node:test'
import assert from 'node:assert/strict'
import events from './guide.json' with {type:'json'}
import {frames, accept, trusted, legacy} from '../src/services/stream.js'

test('Chinese byte splits, CRLF, heartbeat, embedded blank lines and merged frames', async () => {
  const bytes = new TextEncoder().encode(': ping\r\n\r\n'+events.map(e=>'id: '+e.seq+'\r\ndata: '+JSON.stringify(e)+'\r\n\r\n').join(''))
  for (const chunks of [[bytes], Array.from(bytes,b=>Uint8Array.of(b))]) {
    const stream = new ReadableStream({start(c){chunks.forEach(b=>c.enqueue(b));c.close()}})
    assert.deepEqual((await Array.fromAsync(frames(stream))).map(JSON.parse),events)
  }
})
test('session switch, replay, gap and stop',()=>{
  const run={sid:1,run_id:'r1',seq:0}
  assert.equal(accept(run,2,events[0]),false)
  assert.equal(accept(run,1,events[0]),true)
  assert.equal(accept(run,1,events[0]),false)
  assert.throws(()=>accept(run,1,events[2]))
  assert.equal(accept(run,1,events[1]),true)
  run.closed=true
  assert.equal(accept(run,1,events[2]),false)
})
test('museum URLs only',()=>{
  assert.ok(trusted('https://www.chnmuseum.cn/a'))
  for(const url of ['javascript:alert(1)','https://www.chnmuseum.cn.evil.org','https://www.chnmuseum.cn@evil.org']) assert.ok(!trusted(url))
})
test('legacy stream markers and trailing text',async()=>{
  const stream=new Response('data: [START]\n\ndata:  你好\n\ndata: [DONE]\n\ndata: 尾').body
  assert.deepEqual(await Array.fromAsync(legacy(stream)),[' 你好','尾'])
})
