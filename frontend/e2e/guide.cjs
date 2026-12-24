// Run after npm run build with playwright-core, Edge and Playwright ffmpeg installed.
// All HTTP requests are intercepted, including the application bundle.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const fs = require('node:fs')
const out = process.env.KNOWLEDGEQUERY_E2E_OUTPUT || path.resolve(__dirname, '../../docs/agent-demo')
const dist = path.resolve(__dirname, '../dist')
const origin = 'http://localhost:5173'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
const titles = ['', '参观须知', '馆藏资料', '文物关系']
const sessions = titles.slice(1).map((title, i) => ({
  title, type: i + 1, id: i + 1, created_at: '2026-12-15', updated_at: '2026-12-15'
}))

async function exercise(browser, scene) {
  const viewport = { width: 1440, height: 900 }
  const context = await browser.newContext({
    viewport, serviceWorkers: 'block',
    recordVideo: scene === 'legacy' ? undefined : { dir: out, size: viewport }
  })
  const page = await context.newPage()
  page.setDefaultTimeout(5500)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.addInitScript(() => {
    localStorage.setItem('token', 'offline-demo')
    localStorage.setItem('user', JSON.stringify({ name: '体验访客' }))
  })
  const streams = []
  const runs = {}
  const legacyHistory = {1:[],2:[],3:[]}
  const eventBody = (run,list,after=0) => list.map(([type,payload],i)=>{
    const seq = i+1
    return 'id: '+seq+'\nevent: '+type+'\ndata: '+
      JSON.stringify({v:1,seq,run_id:run.run_id,type,payload,created_at:new Date(1797303600000+i*364).toISOString()})+'\n\n'
  }).slice(after).join('') || ': heartbeat\n\n'
  await page.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const p = url.pathname.split('/v1/api').pop()
    const json = (data, status = 200) => route.fulfill({ json: data, status })
    const chat = data => json({ code: 200, data })
    const stream = body => route.fulfill({ contentType: 'text/event-stream', body })
    if (url.origin === origin && (p === '/chat' || p === '/agent/runs/1')) return route.fulfill({ path: path.join(dist, 'index.html') })
    if (url.origin === origin && (p.startsWith('/assets/') || ['/palace.webp','/seal.svg'].includes(p))) return route.fulfill({ path: path.join(dist, p) })
    if (p === '/knowledgebase/') return json({code:200, data:[
      {id:'public',name:'国博公共资料库',visibility:'public',active_revision:1,writable:false}
    ],mode:'lexical'})
    if (p === '/chat/sessions') return chat(sessions)
    if (p.startsWith('/chat/sessions/')) {
      const sid = Number(p.split('/')[3])
      if (p.endsWith('/stream')) {
        streams.push(sid)
        assert.equal(request.postDataJSON().model,'deepseek-flash')
        if (scene === 'traces') {
          assert.equal(url.searchParams.get('trace'),'true')
          const run_id = 'legacy-'+sid
          const {content,model} = request.postDataJSON()
          const run = runs[run_id] = {run_id,session_id:sid,session_type:sid,question:content,model,
            status:'running',content:null,completeAt:Date.now()+1400}
          legacyHistory[sid].push({id:sid*10,is_user:true,content,run_id,status:'running'})
          run.first = [['run.started',{}],['context.ready',{count:1}]]
          if (sid===2) run.first.push(['tool.started',{name:'milvus.connect'}])
          else if (sid===3) run.first.push(['tool.started',{name:'cypher.generate'}])
          else run.first.push(['answer.started',{}])
          return route.fulfill({contentType:'text/event-stream',body:eventBody(run,run.first),
            headers:{'X-Run-ID':run_id,'Access-Control-Expose-Headers':'X-Run-ID'}})
        }
        return stream('data: [START]\n\ndata: 收到问题' + sid + '\n\ndata: [DONE]\n\n')
      }
      return chat({ session: sessions.find(s => s.id === sid), messages: legacyHistory[sid] })
    }
    if (!p.startsWith('/agent/')) return route.abort()
    assert.equal(request.headers().authorization, 'Bearer offline-demo')
    const run = runs[p.split('/')[3]]
    if (!p.endsWith('/events')) return json(run)
    const after = Number(url.searchParams.get('after'))
    if (after && Date.now()<run.completeAt) await pause(run.completeAt-Date.now())
    if (Date.now()<run.completeAt) return stream(eventBody(run,run.first,after))
    const sid = run.session_id
    if (run.status !== 'completed') {
      run.status = 'completed'
      run.content = '收到问题'+sid
      legacyHistory[sid][0].status = 'completed'
      legacyHistory[sid].push({id:sid*10+1,is_user:false,content:run.content,run_id:run.run_id,status:'completed'})
    }
    const full = [...run.first]
    if (sid===2) full.push(['tool.finished',{name:'milvus.connect',status:'ok'}],
      ['tool.started',{name:'embedding.load'}],['tool.finished',{name:'embedding.load',status:'ok'}],
      ['tool.started',{name:'milvus.search'}],['tool.finished',{name:'milvus.search',hits:3,status:'ok'}],
      ['answer.started',{}])
    if (sid===3) full.push(['tool.finished',{name:'cypher.generate',status:'ok'}],
      ['tool.started',{name:'neo4j.query'}],['tool.finished',{name:'neo4j.query',hits:2,status:'ok'}],
      ['answer.started',{}])
    full.push(['answer.delta',{text:run.content}],['run.completed',{}])
    return stream(eventBody(run,full,after))
  })
  const send = async text => {
    const field = page.locator('textarea:visible').first()
    await field.focus()
    await field.fill(text)
    await pause(400)
    await field.press('Enter')
  }
  try {
    await page.goto(origin + '/chat')
    await page.getByText(titles[1], { exact: true }).first().waitFor()
    assert.equal(await page.getByRole('navigation',{name:'新建会话'}).getByRole('button').count(),3)
    assert.equal(await page.getByRole('button',{name:'文档问答',exact:true}).count(),0)
    if (scene === 'legacy' || scene === 'traces') {
      for (let i = 1; i <= 3; i++) {
        await page.getByText(titles[i], { exact: true }).first().click()
        await pause(500)
        assert.equal(await page.getByRole('button',{name:'上传文件',exact:true}).count(),0)
        await page.locator('.el-select:visible').click()
        const options = page.locator('.el-select-dropdown:visible').getByRole('option')
        await options.first().waitFor()
        assert.deepEqual(await options.allTextContents(),['DeepSeek Flash'])
        await options.first().click()
        await send('你好')
        if (scene === 'traces') {
          const trigger = page.getByRole('button',{name:'执行过程',exact:true})
          await trigger.click()
          const drawer = page.getByRole('complementary',{name:'执行过程'})
          await drawer.waitFor()
          assert.equal(new URL(page.url()).pathname,'/chat')
          await drawer.getByText(i===1?'开始生成回答':i===2?'调用工具 · milvus.connect':'调用工具 · cypher.generate',{exact:true}).waitFor()
          await drawer.getByRole('status').filter({hasText:'已完成'}).waitFor()
          if (i===2) await drawer.getByText('milvus.search · 命中 3 条资料',{exact:true}).waitFor()
          if (i===3) await drawer.getByText('neo4j.query · 返回 2 条记录',{exact:true}).waitFor()
          await page.screenshot({path:path.join(out,'execution-mode-'+i+'.png')})
          await page.keyboard.press('Escape')
          await drawer.waitFor({state:'hidden'})
          assert(await trigger.evaluate(el=>el===document.activeElement))
        }
        await page.getByText('收到问题' + i).first().waitFor()
        assert.equal(await page.getByRole('button',{name:'上传文件',exact:true}).count(),0)
      }
      assert.deepEqual(streams, [1, 2, 3])
      if (scene==='traces') {
        await page.getByText(titles[2],{exact:true}).first().click()
        await page.getByRole('button',{name:'执行过程',exact:true}).click()
        await page.getByText('milvus.search · 命中 3 条资料',{exact:true}).waitFor()
        await page.getByText(titles[1],{exact:true}).first().click()
        await page.getByRole('complementary',{name:'执行过程'}).waitFor({state:'hidden'})
      }
    }
    assert.deepEqual(errors, [])
    console.log(scene, 'passed')
  } catch (e) {
    console.error(errors, await page.locator('body').innerText())
    throw e
  } finally {
    await context.close()
    if (page.video()) {
      await page.video().saveAs(path.join(out, scene + '.webm'))
      await page.video().delete()
    }
  }
}

async function main() {
  fs.mkdirSync(out, { recursive: true })
  const browser = await chromium.launch({ channel: 'msedge' })
  try {
    for (const scene of process.argv.length > 2 ? process.argv.slice(2) : ['legacy', 'traces']) {
      assert(['legacy', 'traces'].includes(scene), 'Unknown chat test scene: ' + scene)
      await exercise(browser, scene)
    }
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
