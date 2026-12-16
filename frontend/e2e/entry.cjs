// Offline browser checks against npm run build. Requires playwright-core, Edge and Playwright FFmpeg.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const fs = require('node:fs')
const out = path.resolve(__dirname,'../../docs/palace')
const dist = path.resolve(__dirname,'../dist')
const wait = ms => new Promise(resolve => setTimeout(resolve,ms))

async function check(browser, width, height) {
  const context = await browser.newContext({
    viewport:{width,height}, reducedMotion:width === 390 ? 'reduce' : 'no-preference',
    recordVideo:width === 1440 ? {dir:out, size:{width,height}} : undefined
  })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.setDefaultTimeout(4500)
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    const p = url.pathname
    if (p.endsWith('/account/login')) return route.fulfill({json:{code:200,data:{access_token:'mock',name:'访客'}}})
    if (p.endsWith('/chat/sessions')) return route.fulfill({json:{code:200,data:[]}})
    if (url.origin !== 'http://localhost:5173') return route.abort()
    return route.fulfill({path:path.join(dist,p.includes('.')?p:'index.html')})
  })
  const capture = async name => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await page.screenshot({path:path.join(out,name+'-'+width+'.png'), fullPage:true})
  }
  try {
    await page.goto('http://localhost:5173/login')
    await page.getByText('账号登录').waitFor()
    await wait(1500)
    await capture('login')
    await page.getByText('立即注册').click()
    await page.getByText('账号注册').waitFor()
    await wait(1250)
    await capture('register')
    await page.getByText('返回登录').click()
    await page.getByText('账号登录').waitFor()
    await wait(1250)
    await page.getByPlaceholder('请输入手机号').fill('13900000000')
    await page.getByPlaceholder('请输入密码').fill('demo-only')
    await page.getByText('记住手机号').click()
    await page.keyboard.press('Tab')
    await page.getByPlaceholder('请输入密码').press('Enter')
    await page.waitForURL('**/chat')
    await wait(1000)
    assert.equal(await page.evaluate(()=>localStorage.getItem('rememberedPhone')),'13900000000')
    await capture('chat')
    assert.deepEqual(errors,[])
    console.log(width, 'passed')
  } finally {
    await context.close()
    if (page.video()) {
      await page.video().saveAs(path.join(out,'entry.webm'))
      await page.video().delete()
    }
  }
}
async function main() {
  fs.mkdirSync(out,{recursive:true})
  const browser = await chromium.launch({channel:'msedge'})
  try { await Promise.all([[1440,900],[390,844],[768,1024]].map(([w,h])=>check(browser,w,h))) }
  finally { await browser.close() }
}
main().catch(e=>{console.error(e);process.exitCode=1})

