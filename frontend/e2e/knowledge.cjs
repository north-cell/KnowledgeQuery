// Run after npm run build with playwright-core and Edge installed.
const {chromium} = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const dist = path.resolve(__dirname, '../dist')
const origin = 'http://localhost:5173'

async function main() {
  const browser = await chromium.launch({channel:'msedge'})
  const page = await browser.newPage({viewport:{width:1440,height:900}})
  const errors = []
  page.on('pageerror', error=>errors.push(error.message))
  await page.addInitScript(()=>{
    localStorage.setItem('token','test-token')
    localStorage.setItem('user',JSON.stringify({name:'测试访客'}))
  })
  const bases = [{id:'public',name:'国博公共资料库',visibility:'public',active_revision:1,writable:false}]
  const docs = []
  const sessions = [{id:4,type:4,title:'文档测试'},{id:2,type:2,title:'知识库测试'}]
  const requests = []
  await page.route('**/*',async route=>{
    const req = route.request()
    const url = new URL(req.url())
    const p = url.pathname.split('/v1/api').pop()
    const json = (data,status=200)=>route.fulfill({json:data,status})
    if (url.origin===origin && !url.pathname.includes('/v1/api')) {
      const asset = p.startsWith('/assets/') || ['/palace.webp','/seal.svg'].includes(p)
      return route.fulfill({path:path.join(dist,asset?p:'index.html')})
    }
    if (p==='/knowledgebase/') {
      if (req.method()==='POST') {
        const kb = {id:'private',name:req.postDataJSON().name,visibility:'private',active_revision:0,writable:true}
        bases.push(kb)
        return json(kb,201)
      }
      return json({code:200,data:bases,mode:'lexical'})
    }
    if (p==='/knowledgebase/private/documents') {
      if (req.method()==='POST') {
        assert(req.postDataBuffer().toString('utf8').includes('测试文档.txt'))
        const doc = {id:'doc',filename:'测试文档.txt',status:'ready',dense_ready:true,chunk_count:1}
        docs.push(doc)
        return json(doc,201)
      }
      return json(docs)
    }
    if (p==='/knowledgebase/public/documents') return json([])
    if (p==='/knowledgebase/private/documents/doc/chunks') return json([{id:'chunk',title:'测试文档.txt',locator:'全文',text:'青铜样品重456克。'}])
    if (p==='/knowledgebase/private/documents/doc') {
      docs.length=0
      return route.fulfill({status:204})
    }
    if (p==='/chat/sessions') return json({code:200,data:sessions})
    if (p==='/chat/sessions/4'||p==='/chat/sessions/2') return json({code:200,data:{messages:[]}})
    if (p==='/agent/sessions/4/documents') return json([])
    if (p==='/agent/sessions/4/runs') {
      requests.push(req.postDataJSON())
      return json({run_id:'run',status:'queued'},202)
    }
    if (p==='/agent/runs/run/events') return route.fulfill({contentType:'text/event-stream',body:
      'data: '+JSON.stringify({v:1,run_id:'run',seq:1,type:'run.completed',payload:{}})+'\n\n'})
    if (p==='/agent/runs/run') return json({run_id:'run',status:'completed',content:'青铜样品重456克。',evidence:[]})
    if (p==='/chat/sessions/2/stream') {
      requests.push(req.postDataJSON())
      return route.fulfill({contentType:'text/event-stream',body:'data: [START]\n\ndata: 青铜样品重456克。\n\ndata: [DONE]\n\n'})
    }
    return route.abort()
  })
  try {
    await page.goto(origin+'/knowledgebase')
    await page.getByRole('button',{name:'新建',exact:true}).click()
    await page.getByPlaceholder('知识库名称').fill('我的文档库')
    await page.getByRole('button',{name:'创建',exact:true}).click()
    await page.getByRole('heading',{name:'我的文档库'}).waitFor()
    await page.locator('input[type=file]').setInputFiles({name:'测试文档.txt',mimeType:'text/plain',buffer:Buffer.from('青铜样品重456克。')})
    await page.getByText('已就绪',{exact:true}).waitFor()
    await page.getByRole('button',{name:'预览',exact:true}).click()
    await page.getByText('青铜样品重456克。',{exact:true}).waitFor()
    await page.keyboard.press('Escape')
    await page.getByRole('button',{name:'删除',exact:true}).click()
    await page.locator('.el-message-box__btns .el-button--primary').click()
    await page.getByText('暂无文档',{exact:true}).waitFor()
    await page.setViewportSize({width:390,height:844})
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.setViewportSize({width:1440,height:900})
    await page.getByRole('link',{name:'返回问答'}).click()
    await page.getByRole('textbox',{name:'文档问题'}).waitFor()
    await page.getByLabel('资料来源').selectOption('private')
    await page.getByRole('textbox',{name:'文档问题'}).fill('重量是多少？')
    assert(await page.getByRole('button',{name:'发送',exact:true}).isDisabled())
    await page.getByRole('checkbox',{name:/同意将问题/}).check()
    await page.getByRole('button',{name:'发送',exact:true}).click()
    await page.getByText('青铜样品重456克。',{exact:true}).waitFor()
    assert.equal(requests[0].kb_id,'private')
    assert.equal(requests[0].model_consent,true)
    await page.getByRole('button',{name:'知识库测试',exact:true}).click()
    await page.getByLabel('资料来源').selectOption('private')
    await page.getByRole('checkbox',{name:/同意将问题/}).check()
    await page.locator('textarea:visible').fill('重量是多少？')
    await page.getByRole('button',{name:'开始提问'}).click()
    await page.getByText('青铜样品重456克。',{exact:true}).waitFor()
    assert.equal(requests[1].kb_id,'private')
    assert.equal(requests[1].model_consent,true)
    assert.deepEqual(errors,[])
    console.log('knowledge management and both chat modes passed')
  } finally {
    await browser.close()
  }
}
main().catch(error=>{console.error(error);process.exitCode=1})
