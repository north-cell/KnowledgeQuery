<script setup>
import {computed, nextTick, onBeforeUnmount, ref, watch} from 'vue'
import GraphResult from './GraphResult.vue'
import {graphCache as cache} from '../../stores/graphCache'

const props = defineProps({message:Object, guest:Boolean, askingDisabled:Boolean})
const emit = defineEmits(['ask','return'])
const id = props.message.run_id
const card = ref()
const dialog = ref()
const dialogOpen = ref(false)
const canvas = ref()
const selection = ref('')
const focusNode = ref('')
watch(() => cache.drawerGraphRunId.value, runId => {
  if (runId === id) focusNode.value = selection.value
})
const mobile = cache.mobile
const locked = ref(mobile.value)
watch(mobile, value => { locked.value = value })
const archived = computed(() => props.guest && !props.message.localGraph)
const expanded = computed(() => cache.expandedRunIds.value.includes(id))
const inDrawer = computed(() => cache.drawerGraphRunId.value === id)
const fullscreen = computed(() => cache.fullscreenRunId.value === id)
const entry = computed(() => cache.entries.get(id))
const result = computed(() => (entry.value?.graph || props.message.localGraph)?.result)
const nodes = computed(() => result.value?.nodes?.length ?? props.message.usage?.graph_nodes)
const edges = computed(() => result.value?.relationships?.length ?? props.message.usage?.graph_edges)
const empty = computed(() => entry.value?.status === 'ready' && !result.value?.nodes?.length)
const ready = computed(() => !!result.value?.nodes?.length)
function load() {
  if (!archived.value) return cache.loadGraph(id, props.message.localGraph).catch(() => null)
}
watch(expanded, open => {
  locked.value = mobile.value
  if (open) load()
}, {immediate:true})

let trigger, scroller, top
async function explore(event) {
  trigger = event.currentTarget
  scroller = card.value.closest('.chat-content')
  top = scroller?.scrollTop
  focusNode.value = selection.value
  cache.fullscreenRunId.value = id
  await nextTick()
  dialog.value?.showModal()
  dialogOpen.value = !!dialog.value?.open
  await load()
  if (!ready.value) close()
}
function close(restore = true) {
  if (!fullscreen.value) return
  dialog.value?.close()
  dialogOpen.value = false
  cache.fullscreenRunId.value = null
  focusNode.value = selection.value
  if (restore) nextTick(() => {
    if (scroller) scroller.scrollTop = top
    const button = trigger?.isConnected ? trigger : card.value?.querySelector('.explore')
    button?.focus({preventScroll:true})
  })
}
function ask(question, opts) {
  if (props.askingDisabled) return
  close(false)
  emit('ask',question,opts)
}
async function reveal(node) {
  cache.expand(id)
  focusNode.value = node || ''
  await load()
  await nextTick()
  if (!card.value) return
  canvas.value?.selectNode(node,true)
  card.value.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth'})
}
defineExpose({reveal})
onBeforeUnmount(() => close(false))
</script>

<template>
  <section v-if="!empty" ref="card" class="inline-graph" :class="{expanded}" aria-label="文物关系图谱">
    <div v-if="archived" class="invite">
      本次对话曾生成文物关系图谱 · 登录后可永久保存并随时回看交互图谱
      <router-link to="/login">立即登录</router-link>
    </div>
    <template v-else>
      <header>
        <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
          <path d="M6 15 11 7m2 0 5 8M8 18h8"/><circle cx="12" cy="5" r="3"/><circle cx="5" cy="18" r="3"/><circle cx="19" cy="18" r="3"/>
        </svg>
        <h3>文物关系图谱</h3>
        <span v-if="nodes" class="counts">
          <template v-if="result?.truncated">已展示核心 {{nodes}} 节点</template>
          <template v-else>{{nodes}} 节点 · {{edges ?? 0}} 关系</template>
        </span>
        <template v-if="!expanded && !inDrawer">
          <button aria-label="展开图谱" @click="cache.expand(id)">{{mobile ? '展开' : '展开图谱 ▾'}}</button>
          <button class="explore" @click="explore">全屏</button>
        </template>
        <button v-if="expanded && (!ready || inDrawer)" @click="cache.collapse(id)">收起 ▴</button>
      </header>
      <div v-if="inDrawer" class="graph-notice">正在右侧工作栏查看该图谱 · <button @click="emit('return'); cache.expand(id)">切回主视图</button></div>
      <div v-else-if="fullscreen" class="graph-notice">正在全屏探索图谱</div>
      <div v-else-if="entry?.status==='error'" role="status" class="graph-notice">
        图谱暂未加载成功 <button @click="cache.expand(id); load()">重试</button>
      </div>
      <template v-else-if="expanded">
        <GraphResult v-if="ready" ref="canvas" mode="embedded" :result="result" :focus-node="focusNode"
          :asking-disabled="askingDisabled" :interaction-locked="locked" @ask="ask" @select="selection=$event">
          <template #actions>
            <button v-if="mobile" @click="locked=!locked">{{locked ? '解锁拖拽' : '锁定滚动'}}</button>
            <button class="explore" @click="explore">{{mobile ? '全屏' : '全屏探索'}}</button>
            <button @click="cache.collapse(id)">{{mobile ? '收起' : '收起 ▴'}}</button>
          </template>
        </GraphResult>
        <div v-else class="skeleton" role="status">正在加载文物关系图谱…</div>
      </template>
      <Teleport to="body">
        <dialog v-if="fullscreen" ref="dialog" class="graph-dialog" aria-label="全屏探索文物关系图谱" @cancel.prevent="close()">
          <header><h3>文物关系图谱</h3><span v-if="nodes" class="counts">{{nodes}} 节点 · {{edges ?? 0}} 关系</span>
            <button autofocus aria-label="退出全屏" @click="close()">×</button>
          </header>
          <GraphResult v-if="ready && dialogOpen" mode="fullscreen" :result="result" :focus-node="focusNode"
            :asking-disabled="askingDisabled" @ask="ask" @select="selection=$event"/>
          <div v-else class="skeleton" role="status">正在展开图谱…</div>
        </dialog>
      </Teleport>
    </template>
  </section>
</template>

<style scoped>
.inline-graph,.graph-dialog {color:#4f3621;background:linear-gradient(128deg,#fcf4e4,#fffaf1 60%,#f8efdc);
  border:1px solid #dcc29b;border-radius:10px;font:13px/1.6 "Microsoft YaHei",sans-serif}
.inline-graph {padding:12px 14px;margin:16px 0;scroll-margin:12px;box-shadow:0 3px 12px #66431a08}
header,.invite {display:flex;gap:8px;align-items:center;flex-wrap:wrap}
header:not(:last-child) {margin-bottom:11px}
svg {color:#a4753e}
h3 {font:600 17px/1.4 var(--song);margin:0}
.counts {font-size:11px;background:#f1e4cc;color:#74532a;border-radius:14px;padding:2px 9px;margin-right:auto;white-space:nowrap}
button,a {background:none;color:#942e25;border:0;font:inherit;cursor:pointer;white-space:nowrap;padding:2px 3px}
button:hover,a:hover {text-decoration:underline;text-underline-offset:3px}
.invite a {margin-left:auto}
.graph-notice,.skeleton {color:#78542e;text-align:center;padding:10px}
.skeleton {display:grid;place-items:center;height:220px;background:linear-gradient(115deg,#f6ebd6,#fffdf6,#f6ebd6) 0 0/200% 100%;animation:paper 1.6s infinite}
@keyframes paper {to {background-position:200% 0}}
@media(prefers-reduced-motion:reduce) {.skeleton {animation:none}}
.graph-dialog {box-sizing:border-box;padding:0;margin:auto;width:96vw;height:92vh;max-width:none;max-height:none;overflow:hidden}
.graph-dialog[open] {display:flex;flex-direction:column}
.graph-dialog::backdrop {background:#24180db0}
.graph-dialog header {margin:0;padding:4px 12px 4px 20px;border-bottom:1px solid #e1cba8}
.graph-dialog header button {font-size:26px;width:44px;height:44px;line-height:1;margin-left:auto}
@media(max-width:768px) {
  .graph-dialog {height:100dvh;width:100vw;border:0;border-radius:0;padding:env(safe-area-inset-top) 0 env(safe-area-inset-bottom)}
  .inline-graph {padding:10px}
  h3 {font-size:16px}
  header {gap:5px}
  header button {min-width:44px;min-height:44px}
  .inline-graph:not(.expanded) header svg {display:none}
}
</style>
