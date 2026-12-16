<script setup>
import {ref,watch,nextTick,onMounted,onUnmounted} from 'vue'
import {useAgentRun} from '../../composables/useAgentRun'
import GalleryOpening from './GalleryOpening.vue'
import RunTimeline from './RunTimeline.vue'
import EvidenceDrawer from './EvidenceDrawer.vue'
import MessageComposer from './MessageComposer.vue'

const props = defineProps({sid:[Number,String],collapsed:Boolean})
const emit = defineEmits(['updated'])
const {messages,active,busy,error,send,stop,restore} = useAgentRun(props.sid,()=>emit('updated'))
const selected = ref(null)
const thread = ref()
const paused = ref(false)
const height = ref()
let trigger
function size() { height.value = window.visualViewport?.height + 'px' }
onMounted(()=>{
  size()
  window.visualViewport?.addEventListener('resize',size)
})
onUnmounted(()=>window.visualViewport?.removeEventListener('resize',size))
function show(item,answer,event) {
  trigger = event.currentTarget
  selected.value = {item,answer}
}
function close() {
  selected.value = null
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
  <section class="guide" :style="{height}">
    <main>
      <header class="mode-title" :class="{collapsed}">智能导览 <span>中国国家博物馆</span></header>
      <div class="thread" ref="thread" @scroll="scroll">
        <div class="page" :class="{empty:!messages.length}">
          <GalleryOpening v-if="!messages.length && !busy" :mode="4" @ask="send"/>
          <article v-for="(m,i) in messages" :key="i">
            <p v-if="m.is_user" class="question">{{ m.content }}</p>
            <template v-else>
              <RunTimeline :run="m" />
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
        <MessageComposer :busy="busy" :active="!!active && !active.closed" @send="send" @stop="stop"/>
      </footer>
    </main>
    <EvidenceDrawer v-if="selected" :key="selected.item.source_id || selected.item.ref" v-bind="selected" @close="close" />
  </section>
</template>
<style scoped>
.guide {display:flex;flex:1;min-width:0;color:#372c24;font:16px/1.7 'Microsoft YaHei',sans-serif}
main {display:flex;flex-direction:column;min-width:0;flex:1}
.thread {overflow:auto;flex:1}
.page {width:min(760px,calc(100% - 36px));margin:auto}
article {margin:32px 0;overflow-wrap:anywhere}
p {white-space:pre-wrap}
.question {width:fit-content;max-width:90%;margin-left:auto;background:#f0e2cd;padding:12px 18px;border-radius:10px 10px 2px 10px}
footer {position:relative;padding:12px 0 max(22px,env(safe-area-inset-bottom))}
button {background:white;color:var(--cinnabar);border:1px solid #d3bd9c;border-radius:5px;cursor:pointer;font:inherit;padding:8px 14px}
button:hover {background:#f3e6d3}
.cite {font-size:14px;padding:0 5px;margin:0 3px}
.source {font-size:14px;margin-top:14px}
.latest {position:absolute;bottom:100%;left:50%;transform:translateX(-50%);white-space:nowrap}
.empty {padding-top:clamp(24px,7vh,80px)}
article p {margin:0}
</style>
