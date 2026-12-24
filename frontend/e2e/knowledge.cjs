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
  const traces = {
    'kb-trace': {session_type:2, events:[['tool.started',{name:'search_docs'}], ['tool.finished',{
      name:'search_docs',status:'ok',hits:3,documents:[1,2,3].map(i=>({title:`检索资料 ${i}`,text:`实际资料片段 ${i}`,locator:'全文',urls:[]}))
    }]]},
    'graph-trace': {session_type:3, events:[['tool.started',{name:'cypher.generate'}], ['tool.finished',{
      name:'cypher.generate',status:'ok',cypher:'MATCH (r)-[rel]->(m) RETURN r, rel, m LIMIT 5'
    }], ['tool.started',{name:'neo4j.query'}], ['tool.finished',{name:'neo4j.query',status:'ok',hits:2,result:{
      row_count:2,rows:[{r:{name:'新石器时代磨制石锛'},m:{museum_name:'大英博物馆'}},{r:{name:'新石器时代磨制石锛'},m:{museum_name:'大英博物馆'}}],
      node_count:3,relationship_count:2,
      nodes:[{id:'r',labels:['CulturalRelic'],properties:{name:'新石器时代磨制石锛'}},
        {id:'r2',labels:['CulturalRelic'],properties:{name:'新石器时代磨制石锛'}},
        {id:'m',labels:['Museum'],properties:{museum_name:'大英博物馆'}}],
      relationships:[{id:'rel',type:'所在博物馆',source:'r',target:'m',properties:{}},
        {id:'rel2',type:'所在博物馆',source:'r2',target:'m',properties:{}}]
    }}]]}
  }
  const sessions = [{id:4,type:4,title:'文档测试'},{id:2,type:2,title:'知识库测试'},{id:3,type:3,title:'图谱测试'}]
  const guideHistory = []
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
    if (p==='/knowledgebase/private' && req.method()==='DELETE') {
      bases.splice(bases.findIndex(kb=>kb.id==='private'),1)
      return route.fulfill({status:204})
    }
    const traceId = p.split('/')[3]
    const trace = traces[traceId]
    if (p.startsWith('/agent/runs/') && trace) {
      if (p.endsWith('/events')) {
        const events = [...trace.events,['run.completed',{}]]
        return route.fulfill({contentType:'text/event-stream',body:events.map(([type,payload],i)=>
          'data: '+JSON.stringify({v:1,run_id:traceId,seq:i+1,type,payload})+'\n\n').join('')})
      }
      return json({run_id:traceId,session_type:trace.session_type,session_id:trace.session_type,status:'completed',question:'测试查询',model:'deepseek-flash'})
    }
    if (p==='/chat/sessions') return json({code:200,data:sessions})
    if (p==='/chat/sessions/4') return json({code:200,data:{messages:guideHistory}})
    if (p==='/chat/sessions/2') return json({code:200,data:{messages:[]}})
    if (p==='/chat/sessions/3') return json({code:200,data:{messages:[
      {id:31,is_user:true,content:'有哪些文物？'},
      {id:32,is_user:false,content:'青铜器。',status:'completed',run_id:'graph-trace'}
    ]}})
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
    await page.goto(origin+'/knowledgebase')
    await page.getByRole('button',{name:/我的文档库/}).click()
    await page.getByRole('button',{name:'删除知识库',exact:true}).click()
    await page.locator('.el-message-box__btns .el-button--primary').click()
    await page.getByRole('heading',{name:'国博公共资料库'}).waitFor()
    await page.getByRole('button',{name:'删除知识库',exact:true}).waitFor({state:'hidden'})
    assert.equal(await page.getByRole('button',{name:'删除知识库',exact:true}).count(),0)
    await page.goto(origin+'/agent/runs/kb-trace')
    await page.getByText('1. 检索资料 1',{exact:true}).click()
    await page.getByText('实际资料片段 1',{exact:true}).waitFor()
    await page.getByText('3. 检索资料 3',{exact:true}).waitFor()
    await page.goto(origin+'/agent/runs/graph-trace')
    await page.getByText('MATCH (r)-[rel]->(m) RETURN r, rel, m LIMIT 5',{exact:true}).waitFor()
    await page.getByText('3 个节点 · 2 条关系',{exact:true}).waitFor()
    const canvas = page.locator('.graph-result .canvas')
    await canvas.scrollIntoViewIfNeeded()
    await page.waitForFunction(()=>document.querySelector('.graph-result .canvas')?._cyreg?.cy?.nodes().length===3)
    const graphState = () => canvas.evaluate(el=>{
      const cy = el._cyreg.cy
      const node = cy.getElementById('node:r')
      const other = cy.getElementById('node:r2')
      const edge = cy.getElementById('rel:rel')
      const box = el.getBoundingClientRect()
      const rendered = node.renderedPosition()
      return {position:node.position(),other:other.position(),endpoint:edge.renderedSourceEndpoint(),zoom:cy.zoom(),pan:cy.pan(),
        x:box.left+el.clientLeft+rendered.x, y:box.top+el.clientTop+rendered.y,
        width:el.clientWidth,height:el.clientHeight,rendered, nodeCount:cy.nodes().length,edgeCount:cy.edges().length}
    })
    const initial = await graphState()
    assert.equal(initial.nodeCount,3)
    assert.equal(initial.edgeCount,2)
    await page.mouse.click(initial.x,initial.y)
    assert.equal(await page.getByLabel('查看实体或关系属性').inputValue(),'node:r')
    await page.getByLabel('查看实体或关系属性').selectOption('node:r2')
    assert(await canvas.evaluate(el=>el._cyreg.cy.getElementById('node:r2').hasClass('inspected')))
    const dx = initial.rendered.x < initial.width/2 ? 60 : -60
    const dy = initial.rendered.y < initial.height/2 ? 45 : -45
    await page.mouse.move(initial.x,initial.y)
    await page.mouse.down()
    await page.mouse.move(initial.x+dx,initial.y+dy,{steps:12})
    await page.mouse.up()
    const moved = await graphState()
    assert(Math.hypot(moved.position.x-initial.position.x,moved.position.y-initial.position.y)>20)
    assert.deepEqual(moved.other,initial.other)
    assert(Math.hypot(moved.endpoint.x-initial.endpoint.x,moved.endpoint.y-initial.endpoint.y)>10)
    assert.equal(await page.getByLabel('查看实体或关系属性').inputValue(),'node:r')
    await page.getByRole('button',{name:'放大图谱'}).click()
    assert((await graphState()).zoom>moved.zoom)
    await page.getByRole('button',{name:'适应画布'}).click()
    assert.deepEqual((await graphState()).position,moved.position)
    await canvas.scrollIntoViewIfNeeded()
    const graphBox = await canvas.boundingBox()
    const beforePan = await graphState()
    await page.mouse.move(graphBox.x+8,graphBox.y+8)
    await page.mouse.down()
    await page.mouse.move(graphBox.x+43,graphBox.y+33,{steps:8})
    await page.mouse.up()
    const afterPan = await graphState()
    assert(Math.hypot(afterPan.pan.x-beforePan.pan.x,afterPan.pan.y-beforePan.pan.y)>20)
    await canvas.hover()
    // Cytoscape suppresses wheel zoom for 250 ms after scrolling the page.
    await page.waitForFunction(()=>!document.querySelector('.graph-result .canvas')._cyreg.cy.renderer().scrollingPage)
    await page.mouse.wheel(0,-160)
    await page.waitForFunction(previous=>document.querySelector('.graph-result .canvas')._cyreg.cy.zoom()>previous,afterPan.zoom,{timeout:3000})
    await page.getByLabel('查看实体或关系属性').selectOption('rel:rel')
    assert(await canvas.evaluate(el=>el._cyreg.cy.getElementById('rel:rel').hasClass('inspected')))
    await page.getByRole('button',{name:'重新布局'}).click()
    assert.equal((await graphState()).nodeCount,3)
    await page.getByText('查询记录（2 条）',{exact:true}).click()
    await page.getByText('记录 1',{exact:true}).waitFor()
    await page.setViewportSize({width:1440,height:650})
    await page.goto(origin+'/chat?sid=3')
    const trigger = page.getByRole('button',{name:'执行过程',exact:true})
    await trigger.click()
    const drawer = page.getByRole('complementary',{name:'执行过程'})
    await drawer.getByText('3 个节点 · 2 条关系',{exact:true}).waitFor()
    const sidebar = page.locator('.sidebar')
    const main = page.locator('.main-content')
    const leftDivider = page.getByRole('separator',{name:'调整左侧栏宽度'})
    const rightDivider = page.getByRole('separator',{name:'调整右侧栏宽度'})
    const width = async locator => (await locator.boundingBox()).width
    const drag = async (divider,dx) => {
      const box = await divider.boundingBox()
      await page.mouse.move(box.x+box.width/2,box.y+box.height/2)
      await page.mouse.down()
      await page.mouse.move(box.x+box.width/2+dx,box.y+box.height/2,{steps:12})
      await page.mouse.up()
    }
    const initialLeft = await width(sidebar)
    const initialRight = await width(drawer)
    await drag(leftDivider,90)
    assert.equal(await width(sidebar),initialLeft+90)
    assert.equal(await width(drawer),initialRight)
    await drag(rightDivider,-120)
    assert.equal(await width(drawer),initialRight+120)
    assert.equal(await width(sidebar),initialLeft+90)
    await rightDivider.press('ArrowRight')
    assert.equal(await width(drawer),initialRight+104)

    const header = drawer.locator('header')
    const scroll = drawer.locator('.drawer-scroll')
    const headerBefore = await header.boundingBox()
    await scroll.evaluate(el=>{el.scrollTop=el.scrollHeight})
    assert(await scroll.evaluate(el=>el.scrollTop>0))
    const headerAfter = await header.boundingBox()
    assert.equal(headerAfter.y,headerBefore.y)
    assert((await scroll.boundingBox()).y>=headerAfter.y+headerAfter.height-1)
    assert(await header.evaluate(el=>{const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.left+r.width/2,r.top+4))}))
    assert.equal(await drawer.evaluate(el=>el.scrollTop),0)

    await drawer.getByRole('button',{name:'关闭执行过程'}).click()
    await trigger.click()
    await drawer.waitFor()
    assert.equal(await width(drawer),initialRight+104)
    await page.reload()
    await trigger.click()
    await drawer.waitFor()
    assert.equal(await width(sidebar),initialLeft+90)
    assert.equal(await width(drawer),initialRight+104)
    await page.getByRole('button',{name:'折叠侧栏'}).click()
    await leftDivider.waitFor({state:'hidden'})
    await page.getByRole('button',{name:'展开侧栏'}).click()
    await leftDivider.waitFor()
    await page.waitForFunction(()=>document.querySelector('.sidebar').getBoundingClientRect().left>=-1)
    assert.equal(await width(sidebar),initialLeft+90)
    assert.equal(await width(drawer),initialRight+104)

    // Even when a window becomes smaller, keep the central conversation usable.
    await page.setViewportSize({width:1001,height:650})
    await page.waitForFunction(()=>document.querySelector('.main-content').getBoundingClientRect().width>=399)
    assert(await width(main)>=399)
    assert(await width(sidebar)>=240)
    assert(await width(drawer)>=320)
    await drag(rightDivider,-500)
    assert(await width(main)>=399)
    await page.setViewportSize({width:390,height:650})
    await page.locator('.sidebar-collapsed').waitFor({state:'attached'})
    assert.equal(await leftDivider.isVisible(),false)
    assert.equal(await rightDivider.isVisible(),false)
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    assert((await drawer.boundingBox()).height<=650*.64+1)
    await scroll.evaluate(el=>{el.scrollTop=el.scrollHeight})
    const mobileHeader = await header.boundingBox()
    assert((await scroll.boundingBox()).y>=mobileHeader.y+mobileHeader.height-1)

    // Document mode uses the same right boundary for the original evidence pane.
    guideHistory.push({id:41,is_user:true,content:'测试问题'},
      {id:42,is_user:false,content:'测试答案。[E1]',status:'completed',run_id:'run',evidence:[{ref:'E1',source_id:'doc',title:'测试原文',locator:'全文',excerpt:'原文内容。'.repeat(100),urls:[]}]})
    await page.setViewportSize({width:1440,height:650})
    await page.goto(origin+'/chat?sid=4')
    await page.getByRole('button',{name:'查看原文'}).click()
    const evidenceDrawer = page.getByRole('complementary',{name:'资料原文'})
    await evidenceDrawer.waitFor()
    const evidenceWidth = await width(evidenceDrawer)
    await drag(rightDivider,-60)
    assert.equal(await width(evidenceDrawer),evidenceWidth+60)
    assert(await evidenceDrawer.locator('.drawer-scroll').evaluate(el=>{el.scrollTop=el.scrollHeight;return el.scrollTop>0}))
    assert.deepEqual(errors,[])
    console.log('knowledge management, chat modes, interactive graph, and resizable panes passed')
  } finally {
    await browser.close()
  }
}
main().catch(error=>{console.error(error);process.exitCode=1})
