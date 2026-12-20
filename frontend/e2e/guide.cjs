// Run after npm run build with playwright-core, Edge and Playwright ffmpeg installed.
// All HTTP requests are intercepted, including the application bundle.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const fs = require('node:fs')
const out = path.resolve(__dirname, '../../docs/agent-demo')
const dist = path.resolve(__dirname, '../dist')
const origin = 'http://localhost:5173'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
const evidence = [{
  ref: 'E1', source_type: 'upload', source_id: 'demo', revision: '1',
  title: '项目纪要.txt', locator: '全文 · 字符 1–21', checked_at: null,
  urls: [],
  excerpt: '青松计划预算为67890元，计划下月启动。'
}]
const titles = ['青松计划', '参观须知', '馆藏资料', '文物关系']
const sessions = titles.map((title, i) => ({
  title, type: i || 4, id: i || 4, created_at: '2026-12-15', updated_at: '2026-12-15'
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
  const messages = []
  const documents = []
  const visibleSessions = ['legacy','traces','ding'].includes(scene) ? sessions.slice(1) : [...sessions]
  const streams = []
  const runs = {}
  const legacyHistory = {1:[],2:[],3:[]}
  const eventBody = (run,list,after=0) => list.map(([type,payload],i)=>{
    const seq = i+1
    return 'id: '+seq+'\nevent: '+type+'\ndata: '+
      JSON.stringify({v:1,seq,run_id:run.run_id,type,payload,created_at:new Date(1797303600000+i*364).toISOString()})+'\n\n'
  }).slice(after).join('') || ': heartbeat\n\n'
  let rid = 0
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
    if (p === '/chat/sessions') {
      if (request.method() === 'POST') {
        assert.deepEqual(request.postDataJSON(), {title:'文档问答',type:4})
        const session = {...sessions[0], title:'文档问答'}
        visibleSessions.unshift(session)
        return chat(session)
      }
      return chat(visibleSessions)
    }
    const sid = Number(p.split('/')[3])
    if (p.startsWith('/chat/sessions/')) {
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
      return chat({ session: sessions.find(s => s.id === sid), messages: sid === 4 ? messages : legacyHistory[sid] })
    }
    if (!p.startsWith('/agent/')) return route.abort()
    assert.equal(request.headers().authorization, 'Bearer offline-demo')
    if (p === '/agent/sessions/4/documents') {
      if (request.method() === 'GET') return json(documents)
      const body = request.postDataBuffer().toString('utf8')
      assert(body.includes('filename=') && body.includes(evidence[0].excerpt))
      const doc = {id:'demo',filename:evidence[0].title,size_bytes:61,chunk_count:1}
      await pause(450)
      documents.push(doc)
      return json(doc,201)
    }
    if (p === '/agent/sessions/4/documents/demo' && request.method() === 'DELETE') {
      documents.length = 0
      return route.fulfill({status:204})
    }
    if (p === '/agent/sessions/4/runs') {
      assert(documents.length)
      assert.equal(request.postDataJSON().model_consent, true)
      const { content } = request.postDataJSON()
      const run_id = String(++rid)
      runs[run_id] = { run_id, question:content, session_id:4, session_type:4, model:'demo', status: 'running', evidence: [], content: '', claims: [], gaps: [] }
      messages.push({ id: messages.length + 1, is_user: true, content, run_id, status: 'running' })
      return json({ run_id, status: 'queued' }, 202)
    }
    const run = runs[p.split('/')[3]]
    if (run.session_type !== 4) {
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
    }
    const user = messages.find(m => m.run_id === run.run_id)
    if (p.endsWith('/cancel')) {
      run.status = user.status = 'cancelled'
      return json(run)
    }
    if (!p.endsWith('/events')) return json(run)
    const frames = [['run.started', {}], ['decision.finished',{name:'search_docs'}], ['tool.started', { name: 'search_docs' }]]
    const after = Number(url.searchParams.get('after'))
    if (after) await pause(500)
    if ((after || run.status === 'completed') && run.status !== 'cancelled' && !(scene === 'stop' && rid === 2)) {
      const hit = scene !== 'empty'
      run.status = user.status = 'completed'
      run.evidence = hit ? evidence : []
      run.content = hit ? '青松计划预算为67890元。[E1]' : '资料不足，未找到相关记录。'
      if (hit) run.claims.push({ text: run.content.split('[')[0], refs: ['E1'] })
      else run.gaps.push(run.content)
      if (!messages.some(m=>!m.is_user && m.run_id===run.run_id)) messages.push({ ...run, is_user: false, id: messages.length + 1 })
      frames.push(['tool.finished', { name: 'search_docs', status: hit ? 'ok' : 'empty', hits: +hit }],
        ...(hit ? [['answer.started',{}],['answer.validated',{hits:1}]] : []),
        ['evidence.ready', { evidence: run.evidence }], ['answer.delta', { text: run.content }], ['run.completed', {}])
    }
    if (run.status === 'cancelled') frames.push(['run.cancelled', {}])
    return stream(frames.map(([type, payload], i) => {
      const seq = i + 1
      return 'id: ' + seq + '\nevent: ' + type + '\ndata: ' +
        JSON.stringify({ v: 1, seq, created_at:new Date(1797303600000+i*364).toISOString(), run_id: run.run_id, type, payload }) + '\n\n'
    }).slice(after).join('') || ': heartbeat\n\n')
  })
  const send = async text => {
    const field = page.locator('textarea:visible').first()
    await field.focus()
    await field.fill(text)
    await pause(400)
    await field.press('Enter')
  }
  const source = page.getByRole('button', { name: /查看原文/ }).first()
  const open = async () => {
    await source.waitFor()
    await source.focus()
    await page.keyboard.press('Enter')
    await page.getByText(evidence[0].excerpt,{exact:true}).waitFor()
    await pause(550)
  }
  try {
    await page.goto(origin + '/chat')
    await page.getByText(['legacy','traces','ding'].includes(scene) ? titles[1] : titles[0], { exact: true }).first().waitFor()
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
          if (i===3) await drawer.getByText('neo4j.query · 命中 2 条资料',{exact:true}).waitFor()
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
    } else {
      const draft = '青松计划预算是多少？'
      if (scene === 'ding') {
        await page.getByRole('button',{name:'文档问答',exact:true}).click()
      }
      await page.getByRole('textbox',{name:'文档问题'}).fill(draft)
      assert(await page.getByRole('button',{name:'发送'}).isDisabled())
      const chooserPromise = page.waitForEvent('filechooser')
      await page.getByRole('button',{name:'上传文件',exact:true}).click()
      const chooser = await chooserPromise
      await chooser.setFiles({
        name:evidence[0].title, mimeType:'text/plain', buffer:Buffer.from(evidence[0].excerpt)
      })
      await page.getByText('正在解析…',{exact:true}).waitFor()
      assert(await page.getByRole('button',{name:'发送'}).isDisabled())
      await page.getByText(evidence[0].title,{exact:true}).waitFor()
      await page.getByText('正在解析…',{exact:true}).waitFor({state:'hidden'})
      assert.equal(await page.getByRole('textbox',{name:'文档问题'}).inputValue(),draft)
      await page.getByRole('checkbox',{name:/同意将问题/}).check()
      if (scene === 'ding') {
        await pause(600)
        await page.screenshot({path:path.join(out,'attachment-composer.png')})
        await page.setViewportSize({width:390,height:844})
        await pause(400)
        assert(await page.getByRole('button',{name:'上传文件'}).isVisible())
        await page.screenshot({path:path.join(out,'attachment-composer-390.png')})
        await page.setViewportSize(viewport)
      }
      await send(scene === 'empty' ? '负责人是谁？' : '青松计划预算是多少？')
      if (scene === 'execution') {
        const drawer = page.getByRole('complementary',{name:'执行过程'})
        await page.getByRole('button',{name:'执行过程',exact:true}).click()
        assert.equal(new URL(page.url()).pathname,'/chat')
        await drawer.getByText('调用工具 · search_docs').waitFor()
        await drawer.getByRole('status').filter({hasText:'已完成'}).waitFor()
        await page.reload()
        await page.getByRole('button',{name:'执行过程',exact:true}).click()
        await drawer.getByText('search_docs · 命中 1 条资料').waitFor()
        await drawer.getByRole('status').filter({hasText:'已完成'}).waitFor()
        for (const width of [1440,390]) {
          await page.setViewportSize({width,height:900})
          await pause(450)
          if (width===390) await page.locator('.sidebar-collapsed').waitFor({state:'attached'})
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
          await page.screenshot({path:path.join(out,'execution-'+width+'.png'),fullPage:true})
        }
        await drawer.getByRole('button',{name:'关闭执行过程'}).click()
        await source.waitFor()
      } else if (scene === 'empty') {
        await page.getByText(/资料不足/).first().waitFor()
      } else {
        await open()
        await page.keyboard.press('Escape')
        await pause(350)
        assert(await source.evaluate(el => el === document.activeElement))
        if (scene === 'stop') {
          await send('青松计划什么时候启动？')
          await pause(650)
          await page.keyboard.press('Tab')
          assert(await page.getByRole('button', { name: '停止' }).evaluate(el => document.activeElement === el))
          await page.keyboard.press('Enter')
          await page.getByText(/已停止/).first().waitFor()
          await pause(700)
          await page.reload()
          await page.getByText(/已停止/).first().waitFor()
          assert.equal(runs[2].status, 'cancelled')
        } else {
          await page.reload()
          await page.getByText(evidence[0].title,{exact:true}).waitFor()
          await open()
          for (const width of [1440, 768, 390]) {
            await page.setViewportSize({ width, height: width === 390 ? 844 : 900 })
            await pause(450)
            assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
            if (width <= 768) await page.locator('.sidebar-collapsed').waitFor({state:'attached'})
            await page.screenshot({ path: path.join(out, width + '.png') })
          }
          await page.keyboard.press('Escape')
          await page.getByRole('button',{name:'移除 '+evidence[0].title}).click()
          await page.getByPlaceholder('请先上传文件').waitFor()
          await source.click()
          await page.getByText(evidence[0].excerpt,{exact:true}).waitFor()
        }
      }
      await pause(900)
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
    for (const scene of process.argv.length > 2 ? process.argv.slice(2) : ['legacy', 'traces', 'ding', 'empty', 'stop', 'execution']) {
      await exercise(browser, scene)
    }
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
