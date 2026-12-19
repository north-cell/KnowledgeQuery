<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { agentApi } from '../../services/api'
import { accept, frames } from '../../services/stream'
import { describe, stage, toolLabel } from '../../services/stages'

const props = defineProps({rid:{type:String,required:true},standalone:Boolean})
const emit = defineEmits(['close'])
const controller = new AbortController()
const { signal } = controller
const run = ref({})
const events = ref([])
const error = ref('')
const expired = ref(false)
const stopping = ref(false)
const following = ref(false)
const closeButton = ref()
const done = computed(()=>['completed','failed','cancelled'].includes(run.value.status))
const current = computed(()=>{
  const latest = events.value.at(-1)
  return stage(done.value ? 'run.' + run.value.status : latest?.type,latest?.payload)
})
const tools = computed(()=>events.value.filter(e=>e.type==='tool.started'))
const rows = computed(()=>events.value.filter((e,i,list)=>e.type!=='answer.delta' || list[i-1]?.type!=='answer.delta'))
const cursor = {run_id:props.rid, seq:0}
const modeNames = {1:'普通对话',2:'知识库问答',3:'知识图谱问答',4:'文档问答'}
const clock = new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit',fractionalSecondDigits:3,hourCycle:'h23'})
const time = at => at && Number.isFinite(Date.parse(at)) ? clock.format(new Date(at)) : '—'

function close() { emit('close',run.value.session_id) }
function escape(event) { if (event.key === 'Escape') close() }
onMounted(()=>{
  closeButton.value?.focus()
  window.addEventListener('keydown',escape)
  follow()
})
onUnmounted(()=>{
  controller.abort()
  window.removeEventListener('keydown',escape)
})

async function refresh() {
  const {data} = await agentApi.detail(props.rid)
  if (signal.aborted) return
  cursor.sid = data.session_id
  run.value = data
}

async function follow() {
  if (following.value) return
  following.value = true
  error.value = ''
  let failures = 0
  try {
    while (!signal.aborted) {
      try {
        if (!run.value.status) await refresh()
        if (signal.aborted) return
        const response = await agentApi.events(props.rid,cursor.seq,signal)
        if (response.status === 410) {
          expired.value = true
          await refresh()
          return
        }
        if (!response.ok) throw new Error()
        for await (const frame of frames(response.body)) {
          if (signal.aborted) return
          const event = JSON.parse(frame)
          if (!accept(cursor,run.value.session_id,event)) continue
          events.value.push(event)
          failures = 0
        }
        await refresh()
        if (done.value && events.value.at(-1)?.type === 'run.' + run.value.status) return
        failures++
      } catch (e) {
        if (signal.aborted) return
        if (e.response?.status === 404) {
          error.value = '找不到这次运行，或你没有查看权限。'
          return
        }
        failures++
      }
      if (failures >= 4) {
        error.value = '连接中断，当前显示最后收到的记录。'
        return
      }
      await new Promise(resolve=>setTimeout(resolve,500*failures))
    }
  } finally {
    following.value = false
  }
}

async function stop() {
  stopping.value = true
  try {
    await agentApi.cancel(props.rid)
    await refresh()
  } catch {
    error.value = '未能确认停止状态，请重试。'
  } finally {
    stopping.value = false
  }
}
</script>

<template>
  <aside class="execution-drawer" :class="{standalone}" aria-label="执行过程">
    <header>
      <div>执行过程</div>
      <button ref="closeButton" type="button" class="close" aria-label="关闭执行过程" @click="close">×</button>
    </header>
    <p v-if="run.session_type" class="mode">{{ modeNames[run.session_type] }}</p>
    <h2 v-if="run.question">{{ run.question }}</h2>
    <div class="run-summary">
      <strong role="status" :class="{running:!done}">{{ error ? '记录连接异常' : current }}</strong>
      <small v-if="run.model">{{ run.model }}</small>
      <small v-if="!expired">工具调用 {{ tools.length }} 次</small>
      <button v-if="run.status && !done" class="action" :disabled="stopping" @click="stop">停止执行</button>
    </div>
    <p v-if="error" role="alert" class="error">{{ error }} <button v-if="!following" class="action" @click="follow">重新连接</button></p>
    <p v-if="expired" class="notice">执行记录已超过 24 小时，最终状态仍可查看。</p>
    <p v-else-if="!events.length && following" class="notice">正在读取执行记录…</p>
    <ol v-else class="timeline">
      <li v-for="event in rows" :key="event.seq">
        <div class="timeline-time"><time :datetime="event.created_at">{{ time(event.created_at) }}</time></div>
        <div class="timeline-detail">
          <div>{{ describe(event) }}</div>
          <small v-if="event.type==='tool.started'">{{ toolLabel(event.payload.name) }}</small>
        </div>
      </li>
    </ol>
    <article v-if="standalone && run.content"><h3>最终回答</h3>{{ run.content }}</article>
    <footer>本地时间 · 执行事件保留 24 小时</footer>
  </aside>
</template>

<style scoped>
.execution-drawer {width:360px;flex:0 0 360px;max-width:100%;min-width:0;background:#fffaf0;overflow:auto;padding:24px;border-left:1px solid #d7bd9a;overflow-wrap:anywhere;color:#372c24}
header {position:sticky;top:0;z-index:1;background:#fffaf0;display:flex;justify-content:space-between;align-items:center;padding-bottom:12px;margin-bottom:20px;border-bottom:1px solid #decaab;color:var(--cinnabar);font:600 19px var(--song)}
.close {border:0;background:transparent;color:inherit;font-size:24px;cursor:pointer}
.mode {font-size:12px;color:#8f6a43;letter-spacing:2px;margin:0 0 8px}
h2 {font:600 20px/1.5 var(--song);margin:0 0 16px}
.run-summary {display:flex;flex-direction:column;align-items:flex-start;gap:7px;padding:12px 0;border-block:1px solid #e0cdb0}
strong {font-size:16px;color:var(--cinnabar)}
.running:before {content:'';display:inline-block;width:7px;height:7px;border-radius:50%;background:#ad7848;margin-right:7px;animation:pulse 1s infinite alternate}
@keyframes pulse {to{opacity:.35}}
small,time,footer,.notice {color:#786651;font-size:12px}
.action {border:1px solid #ba986d;color:var(--cinnabar);border-radius:4px;padding:5px 10px;background:transparent;font:inherit;font-size:13px;cursor:pointer}
.action:disabled {opacity:.55;cursor:not-allowed}
.error {color:#942e25;font-size:13px;margin:12px 0}
.timeline {list-style:none;padding:0;margin:22px 0}
.timeline li {display:grid;grid-template-columns:89px minmax(0,1fr);min-height:54px}
.timeline-time {padding-top:2px}
time {font:11px/1.6 monospace}
.timeline-detail {position:relative;border-left:1px solid #dac09b;padding:0 0 20px 15px;font-size:14px;line-height:1.55}
.timeline-detail:before {content:'';position:absolute;left:-4px;top:7px;width:7px;height:7px;background:#b68b54;transform:rotate(45deg)}
.timeline li:last-child .timeline-detail {border-color:transparent;color:var(--cinnabar);padding-bottom:0}
.timeline li:last-child .timeline-detail:before {background:var(--cinnabar)}
.timeline-detail small {display:block;margin-top:4px}
footer {margin-top:20px}
article {white-space:pre-wrap;line-height:1.8}
.standalone {width:min(780px,100%);max-width:780px;margin:auto;border-left:0;min-height:100dvh}
@media(max-width:1000px){
  .execution-drawer:not(.standalone) {position:fixed;inset:auto 0 0;width:100%;max-height:64dvh;border-radius:20px 20px 0 0;box-shadow:0 -8px 40px #16201f26;z-index:1100}
}
</style>
