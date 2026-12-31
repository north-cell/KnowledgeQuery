// Runs against the local preview with Edge and playwright-core, already used by the other e2e scripts.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const os = require('node:os')
const path = require('node:path')

const origin = process.env.VOICE_PREVIEW_URL || 'http://127.0.0.1:5173'
const api = process.env.VOICE_API_URL || 'http://127.0.0.1:9988/v1/api'
const edge = process.env.EDGE_BIN ? {executablePath: process.env.EDGE_BIN} : {channel: 'msedge'}
const output = process.env.VOICE_SCREENSHOTS || path.join(os.tmpdir(), 'knowledgequery-p1-3-screenshots')
const answer = [
  '### 画面初步观察',
  '这件**青花缠枝牡丹纹碗**器身饰白地青花，碗壁外侧的枝叶向两侧舒展。[1]',
  '### 馆藏权威核验',
  '馆藏记录描述了青花瓷的胎釉特征。沿碗壁观察，可以辨认出同一组花叶纹饰反复出现。',
  '拍照时可以先拍整体器型，再拍口沿和底足。结合馆方资料有助于辨认时代与工艺。',
].join('\n\n')
const evidence = [{ref: '1', source_type: 'knowledge_graph', title: '青花缠枝牡丹纹碗',
  excerpt: '碗壁外侧的枝叶向两侧舒展。馆藏记录描述了青花瓷的胎釉特征。',
  urls: ['https://www.britishmuseum.org/'], locator: {museum: '大英博物馆', node_id: 'bowl'}}]
const graph = {
  result: {
    nodes: [
      {id: 'bowl', labels: ['CulturalRelic'], properties: {
        name: '青花缠枝牡丹纹碗', dynasty: '清', material: '瓷',
        description: '碗口微敞，器壁向圈足收束。器身饰白地青花，外壁可见缠枝花叶纹。'.repeat(5),
      }},
      {id: 'museum', labels: ['Museum'], properties: {name: '大英博物馆'}},
    ],
    relationships: [{id: 'at', source: 'bowl', target: 'museum', type: '所在博物馆'}],
  },
  cypher: 'MATCH (artifact:CulturalRelic)-[:所在博物馆]->(museum:Museum)\n' +
    Array.from({length: 16}, (_, i) => '// 馆藏检索字段 ' + (i + 1)).join('\n') + '\nRETURN artifact, museum',
}
const cors = {
  'access-control-allow-origin': origin,
  'access-control-expose-headers': [
    'X-Run-ID', 'X-Guest-Limit', 'X-Guest-Remaining', 'X-Guest-Reset-At',
    'X-Guest-ASR-Limit', 'X-Guest-ASR-Remaining',
  ].join(', '),
}

function installDeviceFixtures({account, nativeError, unsupportedTts}) {
  const events = window.voiceTest = {spoken: [], cancels: 0, tracks: [], active: false, nativeError}
  const viewport = new EventTarget()
  let heightOverride
  Object.defineProperty(viewport, 'height', {
    get: () => heightOverride ?? innerHeight,
    set: value => { heightOverride = value },
  })
  Object.assign(viewport, {offsetTop: 0, scale: 1})
  Object.defineProperty(window, 'visualViewport', {value: viewport})
  if (account) {
    localStorage.setItem('token', 'voice-browser-fixture')
    localStorage.setItem('user', JSON.stringify({name: '测试讲解员'}))
  }
  const tts = {
    getVoices: () => [],
    addEventListener() {},
    speak(utterance) {
      events.spoken.push({text: utterance.text, rate: utterance.rate, lang: utterance.lang})
      events.active = true
    },
    cancel() { events.cancels++; events.active = false },
  }
  Object.defineProperty(window, 'speechSynthesis', {value: unsupportedTts ? undefined : tts})
  const getUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
  navigator.mediaDevices.getUserMedia = async constraints => {
    if (events.micError) throw new DOMException('', events.micError)
    const stream = await getUserMedia(constraints)
    events.tracks.push(...stream.getTracks())
    return stream
  }
  window.SpeechRecognition = class {
    start() {
      events.recognizer = this
      if (events.nativeError) setTimeout(() => this.onerror?.({error: 'network'}), 100)
      else this.onresult({results: [[{transcript: '国博馆藏'}]]})
    }
    stop() { this.onend?.() }
    abort() { events.recognizer = null }
  }
}

function streamBody(id, includeGraph) {
  const events = [['run.started', {}]]
  if (includeGraph) events.push(
    ['tool.finished', {name: 'cypher.generate', status: 'ok', cypher: graph.cypher}],
    ['tool.finished', {name: 'neo4j.query', status: 'ok', result: graph.result}],
    ['evidence.ready', {evidence}],
  )
  events.push(['answer.delta', {text: includeGraph ? answer : '这件藏品的釉色清润，纹样以缠枝花卉为主。'}],
    ['run.completed', {}])
  return events.map(([type, payload], i) => 'data: ' + JSON.stringify({
    v: 1, run_id: id, seq: i + 1, type, payload, created_at: new Date().toISOString(),
  }) + '\n\n').join('')
}

async function touchSwipe(page, from, to) {
  const cdp = await page.context().newCDPSession(page)
  const send = (type, point) => cdp.send('Input.dispatchTouchEvent', {type, touchPoints: point ? [point] : []})
  try {
    await send('touchStart', from)
    for (let step = 1; step <= 10; step++) {
      await send('touchMove', {x: from.x + (to.x - from.x) * step / 10, y: from.y + (to.y - from.y) * step / 10})
    }
    await send('touchEnd')
  } finally {
    await cdp.detach()
  }
}

async function verify(browser, width, height) {
  const mobile = width < 768
  const key = width + 'x' + height
  const context = await browser.newContext({viewport: {width, height}, screen: {width, height},
    isMobile: mobile, hasTouch: mobile, reducedMotion: 'reduce', permissions: ['microphone', 'clipboard-read', 'clipboard-write']})
  await context.addInitScript(installDeviceFixtures, {})
  const page = await context.newPage()
  page.setDefaultTimeout(7000)
  const errors = []
  const badResponses = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('response', response => {
    if (response.status() === 401 || response.status() >= 500) badResponses.push(response.status())
  })
  const capture = async name => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await page.screenshot({path: path.join(output, name + '-' + key + '.png'), animations: 'disabled'})
  }
  const bounds = item => item.boundingBox()
  const target = async (item, side) => {
    const box = await bounds(item)
    assert(box && box.width >= side && box.height >= side, await item.getAttribute('class'))
    return box
  }
  const button = name => page.getByRole('button', {name, exact: true})
  let runs = 0
  let uploads = 0
  const reset = new Date(Date.now() + 600_000).toISOString()
  await page.route(api + '/chat/guest/quota', route => route.fulfill({headers: cors, json: {
    limit: 10, remaining: 10 - runs, reset_at: reset, asr_enabled: true, asr_limit: 10,
    asr_remaining: 10 - uploads, vision_enabled: true, vision_limit: 3, vision_remaining: 3,
  }}))
  await page.route(api + '/chat/guest/stream', route => {
    const id = 'guest_voice_' + (++runs)
    const headers = {...cors, 'content-type': 'text/event-stream', 'X-Run-ID': id,
      'X-Guest-Limit': '10', 'X-Guest-Remaining': String(10 - runs), 'X-Guest-Reset-At': reset}
    return route.fulfill({headers, body: streamBody(id, runs === 1)})
  })
  await page.route(api + '/chat/guest/audio/transcribe', route => {
    uploads++
    const headers = route.request().headers()
    assert.match(headers['content-type'], /^multipart\/form-data; boundary=/)
    assert.match(headers['x-guest-id'], /^[\da-f-]{36}$/)
    assert(route.request().postDataBuffer().includes(Buffer.from('name="audio"')))
    return route.fulfill({headers: {...cors, 'X-Guest-ASR-Limit': '10', 'X-Guest-ASR-Remaining': String(10 - uploads)},
      json: {text: '请介绍它的釉色。', provider: 'backend'}})
  })

  try {
    await page.goto(origin + '/chat')
    await page.locator('.quota').filter({hasText: /剩 10\/10 次/}).waitFor()
    await page.locator('.opening').waitFor()
    const input = page.locator('.composer textarea')
    const mic = button('语音输入')
    if (mobile) {
      await target(button('展开侧栏'), 44)
      assert.equal((await bounds(page.locator('.mode-title'))).height, 54)
      const photo = page.locator('.photo-entry')
      const art = await bounds(page.locator('.opening .art'))
      assert(art.height <= 90)
      assert.equal(await photo.evaluate(el => getComputedStyle(el).paddingLeft), '14px')
      const entry = await bounds(photo)
      const lastExample = await bounds(page.locator('.examples button').last())
      assert(entry.y + entry.height <= height && lastExample.y + lastExample.height <= height)
      const strip = await page.locator('.sources').evaluate(el => ({
        wrap: getComputedStyle(el).flexWrap, overflow: getComputedStyle(el).overflowX,
        positions: Array.from(el.children, child => child.offsetTop),
      }))
      assert.deepEqual([strip.wrap, strip.overflow, new Set(strip.positions).size], ['nowrap', 'auto', 1])
      const tools = await Promise.all([mic, button('拍照/传图识文物'), button('发送')].map(item => target(item, 44)))
      assert(tools.every((box, i) => !i || box.x - (tools[i - 1].x + tools[i - 1].width) === 8))
    }
    await capture('welcome')
    await input.fill('这是什么文物？')
    await button('发送').click()
    await page.locator('.answer').getByText('馆藏权威核验').waitFor()

    const actions = page.locator('.message-actions').first()
    if (mobile) {
      assert((await bounds(page.locator('.answer').first())).width >= 335)
      await target(button('新建对话'), 44)
      assert((await bounds(actions.getByRole('button', {name: '复制回答'}))).height >= 36)
    }
    await actions.getByRole('button', {name: '听讲解'}).click()
    await button('暂停').waitFor()
    assert.deepEqual(await page.evaluate(() => voiceTest.spoken[0]), {text: '画面初步观察。', rate: 1, lang: 'zh-CN'})
    await button('暂停').click()
    await button('继续').click()
    await page.getByRole('button', {name: /播放倍速/}).click()
    assert.equal(await page.evaluate(() => localStorage.getItem('tts_rate_v1')), '1.25')
    await page.locator('.inline-graph .graph-toolbar').getByRole('button', {name: /收起/}).click()
    await capture('conversation')
    await actions.getByRole('button', {name: '复制回答'}).click()
    assert.match(await page.evaluate(() => navigator.clipboard.readText()), /画面初步观察/)
    await page.locator('.inline-graph').getByRole('button', {name: /展开图谱/}).click()
    await page.getByText('已复制到剪贴板').waitFor({state: 'hidden'})

    if (mobile) {
      const toolbar = page.locator('.inline-graph .graph-toolbar')
      await toolbar.scrollIntoViewIfNeeded()
      const tools = await toolbar.getByRole('button').all()
      assert.equal(tools.length, 4)
      const rows = await Promise.all(tools.map(item => target(item, 44)))
      assert.equal(new Set(rows.map(box => box.y)).size, 1)
      await capture('inline-graph')
      await toolbar.getByRole('button', {name: '全屏'}).click()
      const full = page.getByRole('dialog', {name: '全屏探索文物关系图谱'})
      await full.getByRole('button', {name: '青花缠枝牡丹纹碗'}).click()
      assert.equal(await full.locator('.archive-frame').evaluate(el => getComputedStyle(el).height), '128px')
      assert((await bounds(full.getByRole('button', {name: '详细介绍这件文物'}))).height >= 36)
      await capture('fullscreen-graph')
      await full.getByRole('button', {name: '退出全屏'}).click()
    }
    await page.getByRole('button', {name: /关联图谱（/}).click()
    const drawer = page.locator('.execution-drawer')
    await drawer.locator('.surface').waitFor()
    await target(drawer.getByRole('button', {name: '关闭详情'}), 44)
    if (mobile) {
      const handle = await bounds(drawer.locator('.drawer-handle'))
      assert(handle && Math.abs((await bounds(drawer)).height - height * .78) < 1)
      const tapLayer = drawer.locator('.tap-layer')
      assert.equal(await tapLayer.evaluate(el => getComputedStyle(el).touchAction), 'pan-y')
      assert.equal((await bounds(drawer.locator('.surface'))).height, 250)
      await drawer.getByRole('button', {name: '解锁拖拽'}).click()
      assert.equal(await tapLayer.count(), 0)
      await drawer.getByRole('button', {name: '锁定滚动'}).click()
      await capture('execution-drawer')
      await drawer.getByText('Cypher 查询语句').click()
      const scroll = drawer.locator('.drawer-scroll')
      await scroll.evaluate(el => { el.scrollTop = 0 })
      const surface = await bounds(tapLayer)
      await touchSwipe(page, {x: surface.x + 60, y: surface.y + 185}, {x: surface.x + 60, y: surface.y + 20})
      await page.waitForFunction(() => document.querySelector('.execution-drawer .drawer-scroll').scrollTop > 30)
      await touchSwipe(page, {x: handle.x + 10, y: handle.y + 2}, {x: handle.x + 12, y: handle.y + 110})
      await drawer.waitFor({state: 'hidden'})
    } else {
      await capture('execution-drawer')
      await drawer.getByRole('button', {name: '关闭详情'}).click()
    }

    await input.fill('原来的问题')
    await mic.click()
    await page.getByText('正在聆听…').waitFor()
    assert.equal(await page.evaluate(() => voiceTest.active), false)
    await target(button('完成'), 44)
    await target(button('取消'), 44)
    assert(await mic.isEnabled())
    assert.equal(await mic.getAttribute('aria-pressed'), 'true')
    assert.equal(await mic.evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(148, 46, 37)')
    await page.getByText('00:01 / 01:00').waitFor()
    await capture('recording')
    await mic.click()
    await page.waitForFunction(() => document.querySelector('.composer textarea').value.includes('请介绍它的釉色。'))
    assert.equal(await mic.getAttribute('aria-pressed'), 'false')
    assert.equal(await input.inputValue(), '原来的问题\n请介绍它的釉色。')
    assert.equal(runs, 1)
    assert.equal(uploads, 1)
    assert(await page.evaluate(() => voiceTest.tracks.every(track => track.readyState === 'ended')))
    assert(await page.evaluate(() => !Object.keys(localStorage).some(key => key.includes('audio'))))
    await actions.getByRole('button', {name: '听讲解'}).click()
    await button('发送').click()
    assert.equal(await page.evaluate(() => voiceTest.active), false)
    await page.getByText('这件藏品的釉色清润，纹样以缠枝花卉为主。').waitFor()
    await actions.getByRole('button', {name: '听讲解'}).click()
    await page.locator('.message-actions').last().getByRole('button', {name:'听讲解'}).click()
    assert.equal(await page.getByRole('button', {name:'暂停', exact:true}).count(), 1)
    assert(await page.evaluate(() => voiceTest.spoken.at(-1).text.startsWith('这件藏品')))
    if (mobile) {
      await input.focus()
      await page.evaluate(() => {
        Object.assign(visualViewport, {height: innerHeight - 260, offsetTop: 14.6})
        visualViewport.dispatchEvent(new Event('resize'))
        visualViewport.dispatchEvent(new Event('scroll'))
      })
      await page.waitForFunction(expected => {
        const shell = document.querySelector('.web-container.keyboard-open')?.getBoundingClientRect()
        return shell?.height === expected && shell.top === 15
      }, height - 260)
      const {shell, header, composer} = await page.locator('.web-container.keyboard-open').evaluate(el => ({
        shell: el.getBoundingClientRect().toJSON(),
        header: el.querySelector('.mode-title').getBoundingClientRect().toJSON(),
        composer: el.querySelector('.chat-input-area').getBoundingClientRect().toJSON(),
      }))
      assert.equal(shell.height, height - 260)
      assert.equal(header.y, 15)
      assert(shell.y + shell.height - composer.y - composer.height <= 5)
      if (width === 375) await capture('keyboard')
      await page.evaluate(() => {
        visualViewport.offsetTop = -4.2
        visualViewport.dispatchEvent(new Event('scroll'))
      })
      await page.waitForFunction(() =>
        document.querySelector('.web-container.keyboard-open')?.getBoundingClientRect().top === 0)
      await page.evaluate(() => {
        Object.assign(visualViewport, {height: innerHeight, offsetTop: 0})
        visualViewport.dispatchEvent(new Event('resize'))
      })
      await page.waitForFunction(expected =>
        document.querySelector('.web-container:not(.keyboard-open)')?.getBoundingClientRect().height === expected, height)
      await input.blur()
      await button('展开侧栏').click()
      const sidebar = page.locator('.sidebar')
      await target(sidebar.getByRole('button', {name:'折叠侧栏'}), 44)
      await target(sidebar.locator('.session-more'), 44)
      const sidebarBox = await bounds(sidebar.locator('.sidebar-header'))
      await touchSwipe(page, {x: 155, y: sidebarBox.y + 24}, {x: 65, y: sidebarBox.y + 25})
      await page.locator('.sidebar-collapsed').waitFor({state:'attached'})
      await button('新建对话').click()
      await page.locator('.welcome').waitFor()
      assert.equal(await page.evaluate(() => voiceTest.active), false)
    }
    assert.deepEqual(errors, [])
    assert.deepEqual(badResponses, [])
    console.log(key, 'welcome, conversation, recording, drawer and lifecycle passed')
  } finally {
    await context.close()
  }
}

async function verifyFallback(browser) {
  const context = await browser.newContext({viewport: {width: 430, height: 932}, isMobile: true, hasTouch: true})
  await context.addInitScript(installDeviceFixtures, {})
  const page = await context.newPage()
  let requests = 0
  try {
    await page.route('**/audio/transcribe', route => { requests++; return route.abort() })
    const quota = page.waitForResponse(api + '/chat/guest/quota')
    await page.goto(origin + '/chat')
    const response = await quota
    assert.equal(response.status(), 200)
    assert.equal((await response.json()).asr_enabled, false)
    const mic = page.getByRole('button', {name:'语音输入', exact:true})
    const input = page.locator('.composer textarea')
    await input.fill('已有草稿')
    await mic.click()
    await page.getByText('国博馆藏', {exact:true}).waitFor()
    await page.getByRole('button', {name:'完成', exact:true}).click()
    assert.equal(await input.inputValue(), '已有草稿\n国博馆藏')
    await page.evaluate(() => { voiceTest.nativeError = true })
    await mic.click()
    await page.getByText(/国内 Chrome 可能无法连接/).waitFor()
    assert.equal(requests, 0)
    assert(await page.getByRole('button', {name:'语音输入', exact:true}).isEnabled())
    await page.screenshot({path: path.join(output, 'native-fallback-430x932.png')})
    console.log('live quota and Web Speech network fallback passed')
  } finally {
    await context.close()
  }
}

async function verifyAccount(browser, width, height) {
  const mobile = width <= 768
  const context = await browser.newContext({viewport: {width, height}, isMobile: mobile,
    hasTouch: mobile, permissions: ['microphone']})
  await context.addInitScript(installDeviceFixtures, {account: true, unsupportedTts: true})
  const page = await context.newPage()
  const errors = []
  const responses = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('response', response => {
    if (response.status() === 401 || response.status() >= 500) responses.push(response.status())
  })
  const button = name => page.getByRole('button', {name, exact: true})
  let uploads = 0
  await page.route(api + '/chat/guest/quota', route => route.fulfill({headers: cors,
    json: {limit: 10, remaining: 10, vision_enabled: true, asr_enabled: true, asr_limit: 10, asr_remaining: 10}}))
  await page.route(api + '/chat/sessions', route => route.fulfill({headers: cors,
    json: {code: 200, data: [{id: 44, title: '馆藏讲解', type: 5}]}}))
  await page.route(api + '/chat/sessions/44', route => route.fulfill({headers: cors,
    json: {code: 200, data: {messages: [{is_user: false, content: answer}]}}}))
  await page.route(api + '/chat/audio/transcribe', route => {
    const headers = route.request().headers()
    assert.equal(headers.authorization, 'Bearer voice-browser-fixture')
    assert.equal(headers['x-guest-id'], undefined)
    assert.match(headers['content-type'], /^multipart\/form-data; boundary=/)
    uploads++
    return uploads === 2 ? route.fulfill({status: 504, headers: cors, json: {error: {code: 'asr_timeout'}}})
      : route.fulfill({headers: cors, json: {text: '已登录转写', provider: 'backend'}})
  })
  try {
    await page.goto(origin + '/chat')
    await button('听讲解').click()
    await page.getByText('当前浏览器不支持讲解播报。').waitFor()
    for (const [error, message] of [['NotAllowedError', '麦克风权限被拒绝'], ['NotFoundError', '无法访问麦克风']]) {
      await page.evaluate(value => { voiceTest.micError = value }, error)
      await button('语音输入').click()
      await page.getByText(message, {exact: false}).waitFor()
      assert(await button('语音输入').isEnabled())
    }
    await page.evaluate(() => { voiceTest.micError = null })
    await button('语音输入').click()
    await page.getByText('正在聆听…').waitFor()
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', {value: true, configurable: true})
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await page.getByText('正在聆听…').waitFor({state: 'hidden'})
    assert(await page.evaluate(() => voiceTest.tracks.every(track => track.readyState === 'ended')))
    assert.equal(uploads, 0)
    for (let attempt = 1; attempt <= 2; attempt++) {
      await button('语音输入').click()
      await page.getByText('00:01 / 01:00').waitFor()
      await button('完成').click()
      if (attempt === 1) await page.waitForFunction(() => document.querySelector('.composer textarea').value === '已登录转写')
      else await page.getByText('语音识别超时，请再试一次。').waitFor()
      assert(await page.evaluate(() => voiceTest.tracks.every(track => track.readyState === 'ended')))
    }
    assert.deepEqual(errors, [])
    assert.deepEqual(responses, [504])
    console.log(width + 'x' + height, 'authenticated upload, permission and background cleanup passed')
  } finally {
    await context.close()
  }
}

async function verifyLiveChat(browser) {
  const context = await browser.newContext({viewport: {width: 1440, height: 900}})
  await context.addInitScript(() => localStorage.setItem('guest_sessions_v1', JSON.stringify([
    {id: 'live-voice-smoke', title: '馆藏科普', type: 1, messages: []},
  ])))
  const page = await context.newPage()
  const errors = []
  const responses = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('response', response => {
    if (response.status() === 401 || response.status() >= 500) responses.push(response.status())
  })
  try {
    await page.goto(origin + '/chat')
    await page.getByRole('button', {name: '馆藏科普', exact: true}).click()
    await page.locator('.composer textarea').fill('青铜鼎最初有什么用途？')
    const stream = page.waitForResponse(api + '/chat/guest/stream')
    await page.getByRole('button', {name:'发送', exact:true}).click()
    assert.equal((await stream).status(), 200)
    await page.getByRole('button', {name: '听讲解', exact: true}).waitFor({timeout: 45_000})
    assert((await page.locator('.answer').textContent()).trim().length > 10)
    assert.deepEqual(errors, [])
    assert.deepEqual(responses, [])
    await page.screenshot({path: path.join(output, 'live-guest-1440x900.png'), animations: 'disabled'})
    console.log('live browser text chat passed')
  } finally {
    await context.close()
  }
}

async function main() {
  await fs.mkdir(output, {recursive: true})
  const browser = await chromium.launch({...edge, headless: true, args: [
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
  ]})
  try {
    for (const [width, height] of [[1440, 900], [375, 667], [430, 932]]) await verify(browser, width, height)
    await verifyFallback(browser)
    for (const [width, height] of [[1440, 900], [430, 932]]) await verifyAccount(browser, width, height)
    await verifyLiveChat(browser)
    console.log('Screenshots:', output)
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
