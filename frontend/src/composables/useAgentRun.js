import { onUnmounted, ref } from 'vue'
import { agentApi, chatApi } from '../services/api'
import { accept, frames } from '../services/stream'

const pending = status => ['queued', 'running'].includes(status)
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))

export function useAgentRun(sid, updated) {
  const messages = ref([])
  const busy = ref(true)
  const error = ref('')
  const active = ref(null)
  const controller = new AbortController()
  const {signal} = controller
  onUnmounted(() => {
    controller.abort()
    if (active.value) active.value.closed = true
  })

  function finish(run, data) {
    if (signal.aborted || run !== active.value) return
    Object.assign(run, data, {closed: true})
    if (data.status !== 'completed') Object.assign(run, {content:'', evidence:[]})
    active.value = null
    busy.value = false
    updated()
  }

  async function follow(data, start = performance.now()) {
    if (signal.aborted) return
    messages.value.push({...data, sid, seq:0, content:'', evidence:[]})
    const run = active.value = messages.value.at(-1)
    let failures = 0
    while (!run.closed && !signal.aborted) {
      try {
        const response = await agentApi.events(run.run_id, run.seq, signal)
        if (response.ok) {
          for await (const frame of frames(response.body)) {
            if (run.closed) return
            const event = JSON.parse(frame)
            if (!accept(run, sid, event)) continue
            const {type, payload} = event
            run.firstStatusMs ??= Math.round(performance.now() - start)
            run.step = type
            run.stepPayload = payload
            if (type === 'tool.finished') run.tool = payload.status
            if (type === 'evidence.ready') run.evidence = payload.evidence
            if (type === 'answer.delta') {
              run.firstAnswerMs ??= Math.round(performance.now() - start)
              run.content += payload.text
            }
            if (['run.completed','run.failed','run.cancelled'].includes(type)) break
          }
        }
        if (run.closed) return
        const {data} = await agentApi.detail(run.run_id)
        if (run.closed) return
        if (!pending(data.status)) return finish(run, data)
        failures = 0
      } catch {
        if (run.closed || signal.aborted) return
        if (++failures >= 4) {
          error.value = '连接中断，请重新加载会话。'
          return
        }
      }
      await delay(500 * (1 + failures))
    }
  }

  async function restore() {
    busy.value = true
    error.value = ''
    if (active.value) active.value.closed = true
    active.value = null
    try {
      const {data} = await chatApi.getSession(sid)
      messages.value = data.data.messages.flatMap(m =>
        m.is_user && ['failed','cancelled'].includes(m.status)
          ? [m, {...m, is_user:false, content:''}] : [m])
      const last = messages.value.at(-1)
      if (last?.is_user && pending(last.status)) return follow({run_id:last.run_id,status:last.status})
      busy.value = false
    } catch { error.value = '无法加载会话，请重试。' }
  }

  async function send(content, knowledge = {}) {
    if (!content || busy.value) return
    busy.value = true
    error.value = ''
    messages.value.push({is_user:true,content})
    const start = performance.now()
    try {
      const id = crypto.randomUUID()
      const {data} = await agentApi.create(sid,content,id,knowledge)
      follow(data,start)
    } catch (e) {
      const code = e.response?.data?.error?.code
      const reason = {
        documents_required:'请先上传文件，再重新提问。',
        model_consent_required:'请先确认资料发送授权。',
        index_not_ready:'所选知识库的向量索引尚未构建，请更新文档。',
        knowledge_not_found:'所选知识库不存在，请重新选择。'
      }[code]
      if (reason) {
        messages.value.pop()
        busy.value = false
        error.value = reason
      } else {
        error.value = e.response?.status === 409 ? '已有问答正在进行，请重新加载。' : '提交未确认，请重新加载后查看。'
      }
    }
  }

  async function stop() {
    const run = active.value
    if (!run || run.closed) return
    run.closed = true
    try {
      const {data} = await agentApi.cancel(run.run_id)
      finish(run, data.status === 'completed' ? (await agentApi.detail(run.run_id)).data : data)
    } catch { error.value = '未能确认停止状态，请重新加载。' }
  }
  restore()
  return { messages, active, busy, error, send, stop, restore }
}
