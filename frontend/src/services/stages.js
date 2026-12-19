const stages = {
  'run.started':'正在分析问题',
  'decision.finished':'已选择处理方式',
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
export function stage(type) {
  return stages[type] ?? '等待执行'
}

export function describe(event) {
  const {type, payload:p} = event
  switch(type) {
    case 'run.started': return '开始分析问题'
    case 'decision.finished': return {search_docs:'选择检索馆藏资料', greet:'识别为问候，无需检索',clarify:'需要补充信息，无需检索'}[p.name] || stage(type)
    case 'tool.started': return '调用工具 · ' + p.name
    case 'tool.finished': return p.name + ' · ' + ({error:'调用失败',timeout:'调用超时',empty:'未命中'}[p.status] ?? '命中 ' + p.hits + ' 条资料')
    case 'answer.started': return '开始依据资料生成回答'
    case 'answer.validated': return '格式与引用编号校验通过 · 引用 ' + p.hits + ' 条'
    case 'evidence.ready': return '整理原文 · ' + p.evidence.map(e=>e.title).join('、')
    case 'answer.delta': return '输出回答'
    case 'run.failed': return '执行失败 · ' + (p.error_code || '未知错误')
    default: return stages[type] || type
  }
}
