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
  ref: 'E1', source_type: 'document', source_id: 'demo', revision: '1',
  title: '后母戊青铜方鼎', locator: '故宫国博.txt · L52-L53', checked_at: '2026-12-02',
  urls: ['https://www.chnmuseum.cn/portals/0/web/zt/100n/guobao_content-4.html'],
  excerpt: '中国国家博物馆藏，商代大型青铜礼器。鼎腹为长方形，下设四足，内壁铸有「后母戊」三字。国博公布的重量为832.84千克，通高133厘米。器身和四足整体铸成，鼎耳随后再装范浇铸，是研究商代大型青铜器铸造的代表性实物。司母戊鼎是常见旧称。'
}]
const titles = ['青铜器', '参观须知', '馆藏资料', '文物关系']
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
  const streams = []
  const runs = {}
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
    if (p === '/chat/sessions') return chat(scene === 'legacy' ? sessions.slice(1) : sessions)
    const sid = Number(p.split('/')[3])
    if (p.startsWith('/chat/sessions/')) {
      if (p.endsWith('/stream')) {
        streams.push(sid)
        return stream('data: [START]\n\ndata: 收到问题' + sid + '\n\ndata: [DONE]\n\n')
      }
      return chat({ session: sessions.find(s => s.id === sid), messages: sid === 4 ? messages : [] })
    }
    if (!p.startsWith('/agent/')) return route.abort()
    assert.equal(request.headers().authorization, 'Bearer offline-demo')
    if (p === '/agent/sessions/4/runs') {
      const { content } = request.postDataJSON()
      const run_id = String(++rid)
      runs[run_id] = { run_id, question:content, session_id:4, model:'demo', status: 'running', evidence: [], content: '', claims: [], gaps: [] }
      messages.push({ id: messages.length + 1, is_user: true, content, run_id, status: 'running' })
      return json({ run_id, status: 'queued' }, 202)
    }
    const run = runs[p.split('/')[3]]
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
      run.content = hit ? '资料记载其重量为 832.84 千克。[E1]' : '资料不足，未找到相关记录。'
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
    if (await page.locator('textarea:focus').count()) {
      await page.keyboard.press('Shift+Tab')
      assert(await source.evaluate(el => document.activeElement === el))
      await page.keyboard.press('Enter')
    } else {
      await page.getByRole('button', {name: '[E1]', exact:true}).press('Enter')
    }
    await page.getByText(/国博公布的重量|鼎腹为长方形/).first().waitFor()
    await pause(550)
  }
  try {
    await page.goto(origin + '/chat')
    await page.getByText(scene === 'legacy' ? titles[1] : titles[0], { exact: true }).first().waitFor()
    if (scene === 'legacy') {
      for (let i = 1; i <= 3; i++) {
        await page.getByText(titles[i], { exact: true }).first().click()
        await pause(500)
        await send('你好')
        await page.getByText('收到问题' + i).first().waitFor()
      }
      assert.deepEqual(streams, [1, 2, 3])
    } else {
      await send(scene === 'empty' ? '这件藏品昨天有多少人参观？' : '司母戊鼎有多重？')
      if (scene === 'execution') {
        await page.getByRole('link',{name:/执行过程/}).click()
        await page.getByText('调用工具 · search_docs').waitFor()
        await page.getByText('最终回答').waitFor()
        await page.reload()
        await page.getByText('search_docs · 命中 1 条资料').waitFor()
        await page.getByText('最终回答').waitFor()
        for (const width of [1440,390]) {
          await page.setViewportSize({width,height:900})
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
          await page.screenshot({path:path.join(out,'execution-'+width+'.png'),fullPage:true})
        }
        await page.getByText('返回导览',{exact:false}).click()
        await source.waitFor()
      } else if (scene === 'empty') {
        await page.getByText(/资料不足/).first().waitFor()
      } else {
        await open()
        await page.keyboard.press('Escape')
        await pause(350)
        assert(await source.evaluate(el => el === document.activeElement))
        if (scene === 'stop') {
          await send('它是怎样铸造的？')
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
          await open()
          for (const width of [1440, 768, 390]) {
            await page.setViewportSize({ width, height: width === 390 ? 844 : 900 })
            await pause(450)
            assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
            if (width <= 768) await page.locator('.sidebar-collapsed').waitFor({state:'attached'})
            await page.screenshot({ path: path.join(out, width + '.png') })
          }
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
    for (const scene of process.argv.length > 2 ? process.argv.slice(2) : ['legacy', 'ding', 'empty', 'stop', 'execution']) {
      await exercise(browser, scene)
    }
  } finally {
    await browser.close()
  }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
