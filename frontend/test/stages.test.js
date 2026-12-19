import test from 'node:test'
import assert from 'node:assert/strict'
import {describe, stage} from '../src/services/stages.js'

test('distinguishes retrieval and cited evidence',()=>{
  assert.match(describe({type:'tool.finished',payload:{name:'search_docs',status:'ok',hits:3}}),/search_docs.*3 条/)
  assert.match(describe({type:'answer.validated',payload:{hits:1}}),/引用 1 条/)
  assert.match(describe({type:'decision.finished',payload:{name:'greet'}}),/无需检索/)
  assert.equal(stage('answer.started'),'正在生成回答')
  assert.equal(stage('run.cancelled'),'已停止')
})
