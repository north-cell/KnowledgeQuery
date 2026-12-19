<script setup>
import { computed, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import PalaceMark from '../components/PalaceMark.vue'
import { agentApi } from '../services/api'
import { accept, frames } from '../services/stream'
import { describe, stage } from '../services/stages'

const rid = useRoute().params.rid
const controller = new AbortController()
const { signal } = controller
const run = ref({})
const events = ref([])
const error = ref('')
const expired = ref(false)
const stopping = ref(false)
const done = computed(()=>['completed','failed','cancelled'].includes(run.value.status))
const current = computed(()=>stage(done.value ? 'run.' + run.value.status : events.value.at(-1)?.type))
const tools = computed(()=>events.value.filter(e=>e.type==='tool.started'))
const rows = computed(()=>events.value.filter((e,i,list)=>e.type!=='answer.delta' || list[i-1]?.type!=='answer.delta'))
const cursor = {run_id:rid, seq:0}
const clock = new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit',fractionalSecondDigits:3,hourCycle:'h23'})
const time = at => at ? clock.format(new Date(at)) : '—'
onUnmounted(()=>controller.abort())

async function refresh() {
  const {data} = await agentApi.detail(rid)
  cursor.sid = data.session_id
  if (!done.value) run.value = data
}

async function follow() {
  error.value = ''
  let failures = 0
  while (!signal.aborted) {
    try {
      if (!run.value.status) await refresh()
      if (signal.aborted) return
      const res = await agentApi.events(rid,cursor.seq,signal)
      if (res.status === 410) {
        expired.value = true
        await refresh()
        return
      }
      if (!res.ok) throw new Error()
      for await (const frame of frames(res.body)) {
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
      error.value = '连接中断，当前显示的是最后收到的记录。'
      return
    }
    await new Promise(resolve=>setTimeout(resolve,500*failures))
  }
}
async function stop() {
  stopping.value = true
  try {
    await agentApi.cancel(rid)
    await refresh()
  } catch {
    stopping.value = false
    window.alert('未能确认停止状态，请重试。')
  }
}
follow()
</script>

<template>
  <main>
    <header><PalaceMark/>宫阙问知
      <router-link :to="{path:'/chat',query:{sid:run.session_id}}">← 返回导览</router-link>
    </header>
    <section>
      <small>智能导览　/　执行记录</small>
      <h1>执行过程</h1>
      <p class="question">{{ run.question }}</p>
      <div class="summary">
        <strong role="status">{{ error ? '记录不可用' : current }}</strong>
        <span v-if="run.model">{{ run.model }}</span>
        <span v-if="!expired">调用工具 {{ tools.length }} 次</span>
        <button v-if="run.status && !done" :disabled="stopping" @click="stop">停止执行</button>
      </div>
      <p v-if="error" role="alert">{{ error }} <button @click="follow">重新连接</button></p>
      <p v-if="expired">执行记录已超过 24 小时，已保留最终状态和回答。</p>
      <ol v-else>
        <li v-for="e in rows" :key="e.seq">
          <time :datetime="e.created_at">{{ time(e.created_at) }}</time>
          <div>{{ describe(e) }}
            <p v-if="e.type==='tool.started' && e.payload.name==='search_docs'">在公开馆藏资料中检索相关条目</p>
          </div>
        </li>
      </ol>
      <article v-if="run.content"><h2>最终回答</h2>{{ run.content }}</article>
      <footer>时间按本地时区显示 · 执行事件保留 24 小时</footer>
    </section>
  </main>
</template>

<style scoped>
main {min-height:100dvh;background:linear-gradient(120deg,#f6eddd,#fffcf6 55%,#faf4e9);overflow-wrap:anywhere}
header {display:flex;align-items:center;gap:14px;padding:16px 5%;background:#802a22;color:#ffefce;font:22px var(--song);letter-spacing:3px}
header img {width:37px;height:37px}
a {margin-left:auto;color:inherit;font:15px sans-serif;letter-spacing:0}
section {width:min(780px,90%);margin:auto;padding:clamp(28px,6vh,72px) 0}
small {color:var(--cinnabar);letter-spacing:3px}
h1 {font:36px var(--song);letter-spacing:4px;margin:10px 0}
.question {font-size:18px;margin-bottom:24px}
.summary {display:flex;align-items:center;flex-wrap:wrap;gap:10px 22px;border-block:1px solid #dcc5a3;padding:16px 0;color:#705c47}
strong {color:var(--cinnabar);font:600 18px var(--song)}
button {margin-left:auto;cursor:pointer;background:transparent;border:1px solid #b8926d;color:var(--cinnabar);padding:7px 14px;border-radius:4px}
ol {list-style:none;padding:0;margin:30px 0}
li {display:grid;grid-template-columns:128px 1fr;line-height:24px}
time {font:14px/24px monospace;color:#795f42}
li div {position:relative;border-left:1px solid #dac09b;padding:0 0 24px 24px}
li:last-child div {border-color:transparent;padding-bottom:0;color:var(--cinnabar)}
li div:before {content:'';position:absolute;left:-5px;top:8px;width:9px;height:9px;background:#b68b54;transform:rotate(45deg)}
li:last-child div:before {background:var(--cinnabar);box-shadow:0 0 0 4px #99281b16}
li p,footer {color:#786651;font-size:13px;margin-top:6px}
article {white-space:pre-wrap;border-top:1px solid #dcc5a3;padding:20px 0;line-height:1.9}
h2 {font:22px var(--song);margin-bottom:12px}
@media(max-width:540px){li{grid-template-columns:105px 1fr}li div{padding-left:16px}time{font-size:12px}header{font-size:18px}}
</style>
