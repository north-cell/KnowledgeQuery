<script setup>
import { computed, onBeforeUnmount, onMounted, onUnmounted, ref, watch } from 'vue'
import { graphCache as cache } from '../../stores/graphCache'
import { agentApi } from '../../services/api'
import { accept, frames, trusted } from '../../services/stream'
import { badge, recordStep, restoreUsage, sourceLabels } from '../../services/routing'
import { describe, stage, toolLabel, modeNames } from '../../services/stages'
import EvidenceList from './EvidenceList.vue'
import GraphResult from './GraphResult.vue'
import { useSingleFingerSwipe } from '../../composables/useSingleFingerSwipe'

const props = defineProps({rid:{type:String,required:true},standalone:Boolean,localRun:Object,localEvents:Array,
  message:Object, request:Object, guest:Boolean, askingDisabled:Boolean})
const emit = defineEmits(['close','stop','graph','ask'])
const controller = new AbortController()
const { signal } = controller
const remoteRun = ref({})
const remoteEvents = ref([])
const run = computed(() => props.localRun ?? remoteRun.value)
const events = computed(() => props.localEvents ?? remoteEvents.value)
const tab = ref(props.request?.initialTab || 'trace')
const focusNode = ref('')
const touchLocked = ref(cache.mobile.value)
watch(cache.mobile, mobile => { touchLocked.value = mobile })
const lightweight = computed(() => props.guest && !props.localEvents)
const evidence = computed(() => run.value.evidence?.length ? run.value.evidence :
  props.message?.evidence ?? props.message?.evidenceSummary ??
  events.value.find(e => e.type === 'evidence.ready')?.payload.evidence ?? [])
const graph = computed(() => {
  const snapshot = cache.entries.get(props.rid)?.graph || run.value.graph || props.message?.localGraph
  if (snapshot) return snapshot
  const event = events.value.find(e => e.type==='tool.finished' &&
    e.payload.name==='neo4j.query' && e.payload.result?.nodes?.length)
  return event && {result:event.payload.result}
})
const hasGraph = computed(() => graph.value || props.message?.usage?.has_graph || props.message?.hasGraph)
function selectTab(name, node = '') {
  focusNode.value = node
  tab.value = name
}
watch(() => props.request, request => selectTab(request.initialTab))
function syncTab(name) {
  if (name === 'graph') cache.drawerGraphRunId.value = props.rid
  else if (cache.drawerGraphRunId.value === props.rid) cache.drawerGraphRunId.value = null
}
watch(tab, name => {
  if (name === 'graph') touchLocked.value = cache.mobile.value
  syncTab(name)
  if (props.guest) return
  if (name === 'trace' && !expired.value && !events.value.length) follow()
  if (name === 'evidence' && !evidence.value.length) follow()
  if (name === 'graph' && !graph.value) follow()
}, {flush:'sync'})
function showNode(node) {
  if (props.standalone) selectTab('graph',node)
  else emit('graph',node)
}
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
const summary = computed(()=>{
  const state = {}
  restoreUsage(state, run.value.usage)
  for (const event of events.value) recordStep(state,event)
  return state
})
const vision = computed(() => summary.value.visionInfo || props.message?.visionInfo)
const rewrite = computed(()=>events.value.find(e=>e.type==='query.rewritten')?.payload ??
  (run.value.usage?.rewritten_query && {original:run.value.question, changed:run.value.usage.query_changed,
    rewritten:run.value.usage.rewritten_query}))
const route = computed(()=>summary.value.routeInfo)
const clock = new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit',fractionalSecondDigits:3,hourCycle:'h23'})
const time = at => at && Number.isFinite(Date.parse(at)) ? clock.format(new Date(at)) : '—'

function close() { emit('close',run.value.session_id) }
const swipe = useSingleFingerSwipe((x, y) => {
  if (!props.standalone && matchMedia('(max-width:1000px)').matches && y >= 80 && y > Math.abs(x)) close()
})
function escape(event) { if (event.key === 'Escape' && !document.querySelector('dialog[open]')) close() }
syncTab(tab.value)
onMounted(()=>{
  closeButton.value?.focus({preventScroll:true})
  window.addEventListener('keydown',escape)
  if (!props.guest && !(tab.value==='graph' && graph.value)) follow()
})
onBeforeUnmount(() => {
  syncTab(null)
  if (props.standalone) cache.clearCache()
})
onUnmounted(()=>{
  controller.abort()
  window.removeEventListener('keydown',escape)
})

async function refresh() {
  const data = await cache.loadDetail(props.rid)
  if (signal.aborted) return
  cursor.sid = data.session_id
  remoteRun.value = data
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
        if (done.value && tab.value !== 'trace') return
        // Skip a known-expired HTTP request, still handle 410 at the boundary.
        if (done.value && Date.now() - Date.parse(run.value.started_at) >= 86400000) {
          expired.value = true
          return
        }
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
  if (props.localEvents) return emit('stop')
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
    <header @touchstart.passive="swipe.start" @touchend.passive="swipe.end" @touchcancel.passive="swipe.cancel">
      <div class="drawer-handle" aria-hidden="true"></div>
      <nav aria-label="回答详情">
        <button v-if="run.session_type!==4" :aria-pressed="tab==='evidence'" @click="selectTab('evidence')">溯源依据</button>
        <button v-if="hasGraph" :aria-pressed="tab==='graph'" @click="selectTab('graph')">关联图谱</button>
        <button :aria-pressed="tab==='trace'" @click="selectTab('trace')">执行过程</button>
      </nav>
      <button ref="closeButton" type="button" class="close" aria-label="关闭详情" @click="close">×</button>
    </header>
    <div :key="tab" class="drawer-scroll">
      <p v-if="lightweight" class="archive">游客记录只保留来源摘要。<router-link to="/login">登录永久保存完整原文与图谱</router-link></p>
      <p v-if="error" role="alert" class="error">{{ error }} <button v-if="!following" class="action" @click="follow">重新连接</button></p>
      <template v-if="tab==='evidence'">
        <EvidenceList v-if="evidence.length" :items="evidence" :answer="run.content || message?.content"
          :request="request" :has-graph="!!graph?.result?.nodes?.length" @graph="showNode" />
        <p v-else class="notice">{{following ? '正在读取依据…' : '本次回答暂无可核验的检索资料。'}}</p>
      </template>
      <template v-else-if="tab==='graph'">
        <template v-if="graph">
          <p v-if="graph.result.truncated" class="archive">已精简展示，原始结果共 {{graph.result.node_count}} 个节点、{{graph.result.relationship_count}} 条关系、{{graph.result.row_count}} 条记录。</p>
          <GraphResult v-if="cache.fullscreenRunId.value!==rid" :result="graph.result" :focus-node="focusNode"
            :asking-disabled="askingDisabled" :readonly="standalone" :interaction-locked="touchLocked"
            @ask="(q,opts)=>emit('ask',q,opts)">
            <template #actions>
              <button v-if="cache.mobile.value" @click="touchLocked=!touchLocked">{{touchLocked ? '解锁拖拽' : '锁定滚动'}}</button>
            </template>
          </GraphResult>
          <details v-if="graph.cypher" class="tool-result">
            <summary>Cypher 查询语句</summary><pre>{{graph.cypher}}</pre>
          </details>
        </template>
        <p v-else-if="!error" class="notice">{{lightweight ? '刷新后无法恢复本次交互图谱。' : done ? '本次没有可展示的图谱。' : '正在读取图谱…'}}</p>
      </template>
      <template v-else-if="!lightweight">
        <p v-if="expired" class="archive">详细过程时间线超过 24 小时已自动归档，路由与改写摘要、溯源依据及图谱已永久保留。</p>
        <p v-if="run.session_type" class="mode">{{ modeNames[run.session_type] }}</p>
        <h2 v-if="run.question">{{ run.question }}</h2>
        <div class="run-summary">
          <strong role="status" :class="{running:!done}">{{ error ? '记录连接异常' : current }}</strong>
          <small v-if="run.model">{{ run.model }}</small>
          <small v-if="!expired">工具调用 {{ tools.length }} 次</small>
          <button v-if="run.status && !done" class="action" :disabled="stopping" @click="stop">停止执行</button>
        </div>
        <section v-if="vision" class="decision vision">
          <b>图像识别线索</b>
          <small>{{vision.image_quality==='blurry' ? '画面模糊' : vision.is_relic ? '文物或展签' : '未辨认出文物'}}
            {{vision.image_quality==='occluded_or_glare' ? ' · 局部遮挡或反光' : ''}}</small>
          <div class="tags"><span v-for="name in vision.candidate_names" :key="name">{{name}}</span></div>
          <p v-if="vision.label_text">展签 · {{vision.label_text}}</p>
          <p>{{[vision.category,vision.material,vision.dynasty_guess,vision.museum_hint].filter(Boolean).join(' · ')}}</p>
          <p>{{vision.visual_features?.join('、') || vision.non_relic_reason}}</p>
          <p v-if="vision.search_query">检索词 · {{vision.search_query}}</p>
        </section>
        <section v-if="rewrite" class="decision" :class="{changed:rewrite.changed}">
          <b>问题改写</b>
          <template v-if="rewrite.changed">
            <p>{{rewrite.original}}</p>
            <p class="rewritten">→ {{rewrite.rewritten}}</p>
          </template>
          <small v-else>沿用原问，无需改写</small>
        </section>
        <section v-if="route" class="decision">
          <b>智能路由</b>
          <small>{{route.source_mode==='auto' ? '自动匹配' : '锁定来源'}} ·
            {{route.sources.map(key=>sourceLabels[key]).join(' · ') || '文博科普'}}</small>
          <p>{{route.reason}}</p>
          <div class="tags">
            <span v-if="badge(summary)">{{badge(summary)}}</span>
            <span v-else-if="summary.allEmpty">未命中资料</span>
            <span v-if="route.fallback">{{route.reason.includes('补检') ? '已触发互备' : '规则降级'}}</span>
          </div>
        </section>
        <p v-if="!events.length && following" class="notice">正在读取执行记录…</p>
        <ol v-else-if="!expired" class="timeline">
          <li v-for="event in rows" :key="event.seq">
            <div class="timeline-time"><time :datetime="event.created_at">{{ time(event.created_at) }}</time></div>
            <div class="timeline-detail">
              <div>{{ describe(event) }}</div>
              <small v-if="event.type==='tool.started'">{{ toolLabel(event.payload.name) }}</small>
              <div v-if="event.type==='tool.finished' && event.payload.documents?.length" class="tool-result">
                <details v-for="(doc,i) in event.payload.documents" :key="i" class="document-result">
                  <summary>{{i+1}}. {{doc.title}}</summary>
                  <small v-if="doc.locator">{{doc.locator}}</small>
                  <p>{{doc.text}}</p>
                  <a v-for="(url,j) in doc.urls?.filter(trusted)" :key="url" :href="url" target="_blank" rel="noopener noreferrer">来源 {{j+1}} ↗</a>
                </details>
              </div>
              <details v-if="event.type==='tool.finished' && event.payload.cypher" class="tool-result" :open="run.session_type!==5">
                <summary>Cypher 查询语句</summary>
                <pre>{{event.payload.cypher}}</pre>
              </details>
            </div>
          </li>
        </ol>
        <article v-if="standalone && run.content"><h3>最终回答</h3>{{ run.content }}</article>
        <footer>本地时间 · {{ localEvents ? '游客执行过程仅在本次浏览中保留' : '执行事件保留 24 小时' }}</footer>
      </template>
      <p v-else class="notice">执行过程仅在本次浏览中保留。</p>
    </div>
  </aside>
</template>

<style scoped>
.execution-drawer {display:flex;flex-direction:column;width:var(--chat-right-width,440px);flex:0 0 var(--chat-right-width,440px);max-width:100%;min-width:0;min-height:0;background:#fffaf0;overflow:hidden;border-left:1px solid #d7bd9a;overflow-wrap:anywhere;color:#372c24}
header {position:relative;flex:none;display:flex;justify-content:space-between;align-items:center;gap:6px;padding:calc(10px + env(safe-area-inset-top)) 14px 10px;background:#fffaf0;border-bottom:1px solid #decaab;color:var(--cinnabar);font:600 19px var(--song)}
.drawer-handle {display:none}
nav {display:flex;flex:1;gap:4px}
nav button {border:0;background:none;padding:10px 3px;flex:1;color:#786143;font:600 clamp(13px,3.8vw,16px) var(--song);cursor:pointer;border-radius:6px}
nav button[aria-pressed=true] {background:#f3e5cc;color:var(--cinnabar);box-shadow:inset 0 -2px #bb8b4c}
.archive {padding:10px 12px;color:#79552f;background:#f6ebd6;border-radius:6px;font-size:13px;line-height:1.7;margin:0 0 14px}
.archive a {color:var(--cinnabar)}
.drawer-scroll {flex:1 1 auto;min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;padding:20px 24px max(24px,env(safe-area-inset-bottom))}
.decision {margin:12px 0;padding:11px 13px;background:#fffdf8;border:1px solid #e2cfad;border-radius:6px;font-size:13px;line-height:1.65}
.decision b {font:600 15px var(--song);color:var(--cinnabar);margin-right:10px}
.decision p {margin:5px 0 0}
.rewritten {color:var(--cinnabar);font-weight:600}
.tags {display:flex;flex-wrap:wrap;gap:6px}
.tags span {margin-top:7px;background:#f6ebd6;padding:2px 6px;color:#81572f;border-radius:4px;font-size:12px}
.close {display:grid;place-items:center;width:44px;height:44px;flex:none;padding:0;border:0;background:transparent;color:inherit;font-size:24px;cursor:pointer}
.drawer-scroll .notice {display:block;min-height:0;background:none}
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
.tool-result {margin-top:9px;font-size:13px;color:#372c24;min-width:0}
.document-result {border:1px solid #e0cdb0;border-radius:5px;padding:8px 9px;background:#fffcf5;margin-bottom:6px}
summary {cursor:pointer;color:#8f4a2e;font-weight:500}
.document-result p {margin:8px 0;white-space:pre-wrap;line-height:1.65}
.document-result a {display:inline-block;color:var(--cinnabar);margin:2px 10px 0 0;font-size:12px}
pre {white-space:pre-wrap;overflow-wrap:anywhere;background:#f3e9d6;border:1px solid #e0cdb0;border-radius:5px;margin:6px 0 0;padding:8px;font:12px/1.6 monospace;color:#4f3827}
footer {margin-top:20px}
article {white-space:pre-wrap;line-height:1.8}
.standalone {width:min(780px,100%);max-width:780px;height:100dvh;margin:auto;border-left:0}
@media(max-width:1000px){
  .execution-drawer:not(.standalone) {position:fixed;inset:auto 0 0;width:100%;height:78dvh;max-height:78dvh;border-radius:20px 20px 0 0;box-shadow:0 -8px 40px #16201f26;z-index:1100}
  .execution-drawer:not(.standalone) header {padding-top:17px;touch-action:pan-x}
  .execution-drawer:not(.standalone) .drawer-handle {display:block;position:absolute;top:8px;left:50%;translate:-50% 0;width:38px;height:4px;border-radius:4px;background:#b38748}
}
@media(max-width:768px) {.execution-drawer .drawer-scroll {--graph-height:250px}}
@media(max-width:520px){
  .drawer-scroll {padding:14px 16px max(24px,env(safe-area-inset-bottom))}
  .timeline li {grid-template-columns:1fr}
  .timeline-time {margin-left:15px}
  .timeline-detail {min-width:0}
}
</style>
