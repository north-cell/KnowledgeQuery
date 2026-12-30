import test from 'node:test'
import assert from 'node:assert/strict'
import {recordStep, restoreUsage, recommendations, badge, recentHistory} from '../src/services/routing.js'
import {describe, modeNames} from '../src/services/stages.js'

const route = {route:'both', sources:['public_kb','overseas_kg'], source_mode:'auto'}
const finish = (message, name, status) => recordStep(message, {type:'tool.finished', payload:{name,status}})

test('only empty retrieval paths show suggestions, in either completion order',()=>{
  for (const [first,second] of [['search_docs','neo4j.query'],['neo4j.query','search_docs']]) {
    const m = {status:'completed'}
    recordStep(m,{type:'route.decided',payload:route})
    finish(m,'cypher.generate','ok')
    finish(m,first,'empty')
    assert.deepEqual(recommendations(m,5),[])
    finish(m,second,'empty')
    assert.equal(recommendations(m,5).length,3)
    finish(m,first,'timeout')
    assert.deepEqual(recommendations(m,5),[])
    finish(m,first,'ok')
    finish(m,second,'empty')
    assert.match(badge(m), /命中/)
    assert.deepEqual(recommendations(m,5),[])
    finish(m,second,'ok')
    assert.equal(badge(m),'命中：国博资料库 · 海外图谱')
  }
})

test('restore permanent routing metadata, including private scope',()=>{
  const m={status:'completed'}
  restoreUsage(m,{route:'personal_kb',sources:['personal_kb'],kb_id:'mine',
    tool_statuses:{search_docs:'ok'},query_changed:true,rewritten_query:'凤冠'})
  assert.equal(badge(m),'命中：我的知识库')
  assert.equal(m.rewrittenQuery,'凤冠')
  finish(m,'search_docs','empty')
  assert.deepEqual(recommendations(m,5),[])
  assert.equal(badge({routeInfo:{route:'general_qa'}}),'文博科普回答')
  assert.equal(modeNames[5],'智能问知')
  assert.match(describe({type:'query.rewritten',payload:{changed:true}}),/上文/)
  assert.match(describe({type:'route.decided',payload:route}),/自动/)
})

test('guest history excludes failures and cancelled markers with Unicode limits',()=>{
  const history = recentHistory([
    {type:'user',content:'古'.repeat(4000)},
    {type:'system',content:'玉'.repeat(501)},
    {type:'user',content:'错误问题'},
    {type:'system',status:'failed',content:'失败'},
    {type:'system',content:'部分\n\n[用户已终止回答]'},
  ])
  assert.deepEqual(history.map(item=>item.content.length),[3498,500,2])
  assert.equal(history.at(-1).content,'部分')
  assert.equal(recentHistory(Array(10).fill({type:'user',content:'唐'})).length,6)
})
