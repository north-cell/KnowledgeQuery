<script setup>
import {ref,watch,nextTick} from 'vue'
import {Plus} from '@element-plus/icons-vue'
import {useAgentRun} from '../../composables/useAgentRun'
import RunTimeline from './RunTimeline.vue'
import EvidenceDrawer from './EvidenceDrawer.vue'
import ExecutionDrawer from './ExecutionDrawer.vue'
import PaneDivider from './PaneDivider.vue'

const props = defineProps({sid:[Number,String],collapsed:Boolean})
const emit = defineEmits(['updated', 'new-chat'])
const {messages,active,busy,error,stop,restore} = useAgentRun(props.sid,()=>emit('updated'))
const selected = ref(null)
const selectedRun = ref(null)
const thread = ref()
const paused = ref(false)
let trigger
function show(item,answer,event) {
  trigger = event.currentTarget
  selectedRun.value = null
  selected.value = {item,answer}
}
function showExecution(rid,event) {
  trigger = event.currentTarget
  selected.value = null
  selectedRun.value = rid
}
function close() {
  selected.value = null
  selectedRun.value = null
  nextTick(()=>trigger?.focus())
}
function latest() {
  paused.value = false
  thread.value.scrollTop = thread.value.scrollHeight
}
function scroll({target}) {
  paused.value = target.scrollHeight - target.scrollTop - target.clientHeight > 48
}
watch(messages,()=>{ if (!paused.value) latest() },{deep:true,flush:'post'})
function source(m,part) { return m.evidence?.find(e=>'['+e.ref+']' === part) }
function first(m) {return source(m,m.content.match(/\[E\d+\]/)?.[0])}
</script>
<template>
  <section class="guide">
    <main>
      <header class="mode-title" :class="{collapsed}">
        历史文档会话
        <button v-if="messages.length" class="new-chat" aria-label="新建对话" @click="emit('new-chat')">
          <el-icon><Plus/></el-icon>
        </button>
      </header>
      <div class="thread" ref="thread" @scroll="scroll">
        <div class="page" :class="{empty:!messages.length}">
          <p v-if="!messages.length && !busy">暂无历史消息。</p>
          <article v-for="(m,i) in messages" :key="i">
            <p v-if="m.is_user" class="question">{{ m.content }}</p>
            <template v-else>
              <RunTimeline :run="m" @open="showExecution" />
              <p><template v-for="(part,j) in m.content.split(/(\[E\d+\])/)" :key="j"><button class="cite" v-if="source(m,part)" @click="show(source(m,part),m.content,$event)">{{ part }}</button><template v-else>{{ part }}</template></template></p>
              <button v-if="first(m)" class="source" @click="show(first(m),m.content,$event)">查看原文</button>
            </template>
          </article>
          <p v-if="error" role="alert">{{ error }} <button @click="restore">重新加载</button></p>
          <p v-else-if="busy && !active" role="status">正在加载…</p>
        </div>
      </div>
      <footer class="page">
        <button v-if="paused" class="latest" @click="latest">回到最新 ↓</button>
        <button v-if="active && !active.closed" @click="stop">停止</button>
        <p class="archive-note">此会话仅供历史查阅。请通过知识库管理上传资料，并新建知识库问答。</p>
      </footer>
    </main>
    <PaneDivider v-if="selected || selectedRun" side="right" />
    <EvidenceDrawer v-if="selected" :key="selected.item.source_id || selected.item.ref" v-bind="selected" @close="close" />
    <ExecutionDrawer v-else-if="selectedRun" :key="selectedRun" :rid="selectedRun" @close="close" />
  </section>
</template>
<style scoped>
.guide {display:flex;flex:1;min-width:0;color:#372c24;font:16px/1.7 'Microsoft YaHei',sans-serif}
main {display:flex;flex-direction:column;min-width:0;flex:1}
.thread {overflow:auto;flex:1;min-height:0}
.page {width:min(760px,calc(100% - 36px));margin:auto}
article {margin:32px 0;overflow-wrap:anywhere}
p {white-space:pre-wrap}
.question {width:fit-content;max-width:90%;margin-left:auto;background:#f0e2cd;padding:12px 18px;border-radius:10px 10px 2px 10px}
footer {position:relative;flex:none;padding:12px 0 max(22px,env(safe-area-inset-bottom))}
button {background:white;color:var(--cinnabar);border:1px solid #d3bd9c;border-radius:5px;cursor:pointer;font:inherit;padding:8px 14px}
button:hover {background:#f3e6d3}
.cite {font-size:14px;padding:0 5px;margin:0 3px}
.source {font-size:14px;margin-top:14px}
.latest {position:absolute;bottom:100%;left:50%;transform:translateX(-50%);white-space:nowrap}
.empty {padding-top:clamp(24px,7vh,80px)}
article p {margin:0}
.archive-note {font-size:14px;color:#786651;margin:7px 0 0}
.new-chat {display:none}
@media(max-width:768px) {
  .new-chat {display:grid;place-items:center;margin-left:auto;width:44px;height:44px;padding:0;font-size:20px;background:#fffaf0}
}
</style>
