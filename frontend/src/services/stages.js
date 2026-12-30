export const modeNames = {1:'博物馆问答',2:'知识库问答',3:'知识图谱问答',4:'文档问答',5:'智能问知'}
export const visionErrors = {
  vision_unconfigured:'当前环境暂未配置视觉识别模型，仍可正常文字提问',
  vision_timeout:'图像识别超时，请重试',
  vision_rate_limited:'图像识别服务繁忙，请稍后重试',
  vision_parse_error:'未能读懂图像识别结果，请重试',
  vision_error:'图像识别暂不可用，请稍后重试',
  vision_requires_smart_mode:'请在智能问知中上传文物照片',
  invalid_image:'图片无法读取，请选择 JPG、PNG 或 WebP 照片',
  image_too_large:'图片过大，请选择较小的照片',
  guest_vision_quota_exceeded:'今日免费识图次数已用完，仍可继续文字提问或登录使用',
}
const stages = {
  'vision.analyzed':'已提取图像识别线索',
  'query.rewritten':'问题改写',
  'route.decided':'智能路由',
  'run.started':'正在分析问题',
  'decision.finished':'已选择处理方式',
  'context.ready':'已准备对话上下文',
  'context.retrieved':'已整理检索结果',
  'answer.fallback':'切换为普通回答',
  'tool.started':'正在查资料',
  'tool.finished':'已收到检索结果',
  'answer.started':'正在生成回答',
  'answer.validated':'已校验回答格式与引用编号',
  'answer.rejected':'回答未通过校验',
  'evidence.ready':'已整理引用',
  'answer.delta':'正在输出回答',
  'run.completed':'已完成',
  'run.cancelled':'已停止',
  'run.failed':'执行失败',
}
const tools = {
  'vlm.analyze':'识别文物图像',
  search_docs:'检索文档',
  'kb.prepare':'准备知识库组件',
  'milvus.connect':'连接 Milvus',
  'embedding.load':'加载 Embedding 模型',
  'milvus.search':'Milvus 向量检索',
  'cypher.generate':'生成 Cypher 查询',
  'neo4j.query':'执行 Neo4j 查询',
}
export function toolLabel(name) {
  return tools[name] || name
}
export function stage(type, payload) {
  if(type === 'tool.started' && payload?.name) return '正在' + toolLabel(payload.name)
  return stages[type] ?? '等待执行'
}

export function describe(event) {
  const {type, payload:p} = event
  switch(type) {
    case 'query.rewritten': return p.changed ? '问题改写 · 已结合上文' : '问题改写 · 沿用原问'
    case 'route.decided': return '智能路由 · ' + (p.source_mode === 'auto' ? '自动匹配' : '指定来源')
    case 'run.started': return '开始分析问题'
    case 'decision.finished': return {search_docs:'选择检索会话资料', greet:'识别为问候，无需检索',clarify:'需要补充信息，无需检索'}[p.name] || stage(type)
    case 'context.ready': return '准备对话上下文 · ' + p.count + ' 条消息'
    case 'context.retrieved': return '整理检索结果 · ' + p.count + ' 条'
    case 'tool.started': return '调用工具 · ' + toolLabel(p.name)
    case 'tool.finished': return (p.name === 'vlm.analyze' ? toolLabel(p.name) : p.name) + ' · ' + ({error:'调用失败',timeout:'调用超时',empty:'未命中'}[p.status] ?? (p.hits == null ? '执行完成' : p.name === 'neo4j.query' ? '返回 ' + p.hits + ' 条记录' : '命中 ' + p.hits + ' 条资料'))
    case 'answer.fallback': return '知识库无命中，切换为普通回答'
    case 'answer.started': return '开始生成回答'
    case 'answer.validated': return '格式与引用编号校验通过 · 引用 ' + p.hits + ' 条'
    case 'evidence.ready': return '整理原文 · ' + p.evidence.map(e=>e.title).join('、')
    case 'answer.delta': return '输出回答'
    case 'run.failed': return visionErrors[p.error_code] || (p.error_code === 'unsafe_cypher' ? '仅支持安全的只读图谱查询' : '执行失败 · ' + (p.error_code || '未知错误'))
    default: return stages[type] || type
  }
}
