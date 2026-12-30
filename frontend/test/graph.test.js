import test from 'node:test'
import assert from 'node:assert/strict'
import {trusted, trustedImage, parseMuseumName, museumOfficialUrl} from '../src/services/stream.js'
import {cleanField, materials, imageUrl, adjacent} from '../src/services/relic.js'
import {createGraphCache, hasInlineGraph} from '../src/stores/graphCache.js'
import {lightweight} from '../src/stores/guestSummary.js'

const harvard = 'https://nrs.hvrd.art/urn-3:HUAM:34?width=3000&height=3000'
const bm = 'https://media.britishmuseum.org/item.jpg'

test('media and museum page allowlists stay separate, including extensionless images', () => {
  for (const url of [harvard, bm, 'https://nrs.hvrd.art:443/x', 'https://media.artmuseum.princeton.edu/art', bm.padEnd(400,'a')]) {
    assert.ok(trustedImage(url))
    assert.equal(trusted(url), false)
  }
  for (const url of [null, 'https://github.com/file', 'javascript:alert(1)', 'http://nrs.hvrd.art',
    'https://nrs.hvrd.art:8443/x', 'https://nrs.hvrd.art/x\x00', 'https://nrs.hvrd.art/x\x1f',
    'https://user:pass@nrs.hvrd.art', 'https://@nrs.hvrd.art', 'https://nrs.hvrd.art.example.com',
    'https://www.britishmuseum.org', 'https://[', harvard.padEnd(401,'x')]) assert.equal(trustedImage(url), false)
})

test('museum names and official links', () => {
  assert.deepEqual(parseMuseumName(' 大英博物馆 (British Museum) '), {name:'大英博物馆',subtitle:'British Museum'})
  assert.deepEqual(parseMuseumName('哈佛艺术博物馆（Harvard Art Museums）'), {name:'哈佛艺术博物馆',subtitle:'Harvard Art Museums'})
  assert.deepEqual(parseMuseumName('馆'), {name:'馆',subtitle:''})
  for (const [name,host] of [['大英博物馆','www.britishmuseum.org'],['普林斯顿大学艺术博物馆','artmuseum.princeton.edu'],
    ['哈佛艺术博物馆','harvardartmuseums.org']]) {
    assert.equal(museumOfficialUrl(name),'https://' + host + '/')
    assert.ok(trusted(museumOfficialUrl(name)))
  }
  assert.equal(museumOfficialUrl('未知'), '')
})

test('archive removes sentinel values and deduplicates both material spellings', () => {
  for (const field of [undefined, null, 'NULL', 'None', '-', ' 无 ', '不明','暂无','未知','无图片','  ', 'github.com/a']) {
    assert.equal(cleanField(field), '')
  }
  assert.equal(cleanField(0),'0')
  assert.equal(materials({material_name:'瓷、铜',matrials:[' 瓷 ', '铜，金','未知']}),'瓷、铜、金')
})

test('legacy image relationships are checked and deduplicated', () => {
  const r = {id:'r', labels:['CulturalRelic'], properties:{img_url:'bad'}}
  const result = {nodes:[r,{id:'i',labels:['Image'],properties:{img_url:harvard}}],
    relationships:Array(2).fill({source:'r',target:'i',type:'HAS_IMAGE'})}
  assert.equal(imageUrl(result,r),harvard)
  assert.equal(adjacent(result,r,'HAS_IMAGE','Image').length,1)
  r.properties.img_url = bm
  assert.equal(imageUrl(result,r),bm)
})

const graph = {result:{nodes:[{id:'r'}]}}
test('graph loads deduplicate across drawer, history and local fallback', async () => {
  let count = 0
  const c = createGraphCache(async () => { count++; return {data:{graph,status:'completed'}} })
  const promise = c.loadGraph('r')
  assert.strictEqual(c.loadGraph('r'),promise)
  assert.strictEqual((await c.loadDetail('r')).graph,graph)
  assert.strictEqual(await promise,graph)
  assert.strictEqual(await c.loadGraph('local',graph),graph)
  assert.equal(count,1)
  c.clearCache()
  assert.equal(c.entries.size,0)
  await c.loadGraph('r')
  assert.equal(count,2)
})

test('stream replay keeps the rendered result when detail reorders IDs or fills in Cypher', async () => {
  const result = {nodes:[{id:'r'},{id:'m'}], relationships:[{id:'a'},{id:'b'}]}
  const reordered = {nodes:[{id:'m'},{id:'r'}], relationships:[{id:'b'},{id:'a'}]}
  const cypher = 'MATCH (n) RETURN n'
  const c = createGraphCache(async () => ({data:{status:'completed',graph:{cypher,result:reordered}}}))
  const streamed = {result}
  c.seedGraph('run',streamed)
  assert.strictEqual(c.seedGraph('run',{result:reordered}),streamed)
  const detail = await c.loadDetail('run')
  assert.equal(detail.graph.cypher,cypher)
  assert.strictEqual(detail.graph.result,result)
  assert.strictEqual(c.entries.get('run').graph.result,result)
  assert.strictEqual(c.seedGraph('run',{cypher,result:reordered}),detail.graph)
  assert.strictEqual(await c.loadGraph('run'),detail.graph)
})

test('different node IDs, relationship IDs or queries replace the snapshot', () => {
  const c = createGraphCache()
  const result = {nodes:[{id:'r'}],relationships:[{id:'a'}]}
  for (const next of [
    {cypher:'A',result:{...result,nodes:[{id:'m'}]}},
    {cypher:'A',result:{...result,relationships:[{id:'b'}]}},
    {cypher:'B',result:structuredClone(result)}
  ]) {
    c.seedGraph('run',{cypher:'A',result})
    c.seedGraph('run',next)
    assert.strictEqual(c.entries.get('run').graph,next)
  }
})

test('cache retries, late responses cannot repopulate an old session', async () => {
  let attempts = 0
  const c = createGraphCache(async () => {
    if (!attempts++) throw Error('offline')
    return {data:{graph}}
  })
  await assert.rejects(c.loadGraph('r'))
  assert.equal(c.entries.get('r').status,'error')
  const pending = c.loadGraph('r')
  c.clearCache()
  await pending
  assert.equal(c.entries.size,0)
  assert.strictEqual(await c.loadGraph('r'),graph)
})

test('expansion follows LRU and shrinks immediately on mobile', () => {
  let resize
  const viewport = {matches:false, addEventListener:(_,fn)=>{resize=fn}}
  const c = createGraphCache(null,viewport)
  for (const id of ['a','b','a','c']) c.expand(id)
  assert.deepEqual(c.expandedRunIds.value,['a','c'])
  viewport.matches = true
  resize()
  assert.deepEqual(c.expandedRunIds.value,['c'])
  c.expand('b')
  assert.deepEqual(c.expandedRunIds.value,['b'])
  c.drawerGraphRunId.value = c.fullscreenRunId.value = 'a'
  c.clearCache()
  assert.equal(c.drawerGraphRunId.value,null)
  assert.equal(c.fullscreenRunId.value,null)
  assert.deepEqual(c.expandedRunIds.value,[])
})

test('history summaries omit rows-only, empty and guest snapshots', () => {
  const message = {type:'system',run_id:'r',usage:{has_graph:true}}
  assert.ok(hasInlineGraph(message,false))
  message.usage.graph_nodes = 0
  assert.equal(hasInlineGraph(message,false),false)
  message.localGraph = {result:{nodes:[],rows:[{}]}}
  assert.equal(hasInlineGraph(message,true),false)
  assert.equal(lightweight([{messages:[message]}])[0].messages[0].hasGraph,false)
  message.localGraph = graph
  const archived = lightweight([{messages:[message]}])[0].messages[0]
  assert.ok(hasInlineGraph(archived,true))
  assert.equal(archived.localGraph,undefined)
})
