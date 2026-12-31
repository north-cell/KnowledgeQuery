<script setup>
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { trusted } from '../../services/stream'
import { matchesSentence } from '../../services/citationMatch'

const props = defineProps({items:Array, answer:String, request:Object, hasGraph:Boolean})
const emit = defineEmits(['graph'])
const labels = {knowledge:'我的知识库', public_knowledge:'国博公共资料库', knowledge_graph:'海外三馆图谱'}
const officialLabel = url => new URL(url).hostname === 'en.chnmuseum.cn' ? '官方出处（英文）' : '官方出处'
const locator = value => typeof value === 'object' && value
  ? [value.museum, value.dynasty, value.type].filter(Boolean).join(' · ') : value
const root = ref()
const active = ref('')
let timer
watch([() => props.request, () => props.items.length], async () => {
  clearTimeout(timer)
  active.value = ''
  await nextTick()
  const target = props.request?.highlightRef
  if (!target || !root.value) return
  const card = [...root.value.children].find(el => el.dataset.ref === target)
  if (!card) return
  card.scrollIntoView({behavior:'smooth', block:'start'})
  active.value = target
  timer = setTimeout(() => { active.value = '' }, 1500)
}, {immediate:true})
onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <div ref="root">
    <section v-for="item in items" :key="item.ref" :data-ref="item.ref" :class="{active:active===item.ref}">
      <div class="source"><b>[{{item.ref}}]</b>
        <span :class="item.source_type">{{labels[item.source_type] || '文档资料'}}</span>
        <small>{{locator(item.locator)}}</small>
      </div>
      <h3>{{item.title}}</h3>
      <template v-if="item.title !== '原文已移除'">
        <blockquote v-if="item.excerpt"><template v-for="(line,i) in item.excerpt.split(/(?<=[。！？；])/)" :key="i"><mark
          v-if="matchesSentence(line, answer)">{{line}}</mark><template v-else>{{line}}</template></template></blockquote>
        <div class="links">
          <small v-if="item.checked_at">核对日期：{{item.checked_at}}</small>
          <a v-for="url in item.urls?.filter(trusted)" :key="url" :href="url" target="_blank" rel="noopener noreferrer"
            :title="url">{{officialLabel(url)}} ↗</a>
          <button v-if="hasGraph && item.source_type==='knowledge_graph'" @click="emit('graph',item.locator?.node_id)">在图谱中查看 →</button>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
section {background:#fffdf8;padding:15px;margin:0 0 14px;border:1px solid #e1cda9;border-radius:9px;scroll-margin:10px;transition:box-shadow .18s}
.active {border-color:#bd8838;box-shadow:0 0 0 3px #e1b45666}
.source,.links {display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;font-size:13px;color:#942e25}
.source span {padding:2px 6px;font-size:12px;border:1px solid;border-radius:4px}
span.knowledge_graph {color:#315568}
span.knowledge {color:#825939}
h3 {font:600 18px/1.55 var(--song);margin:10px 0 6px}
blockquote {margin:8px 0 12px;border-left:2px solid #bd9353;padding-left:12px;font-size:14px;line-height:1.85;white-space:pre-wrap}
mark {color:inherit;background:#f7e7ba}
small {font-size:12px;color:#786143}
a,button {color:var(--cinnabar);border:0;background:none;font:inherit;padding:3px 0;cursor:pointer}
@media(max-width:768px) {
  a,button {display:inline-flex;align-items:center;min-height:44px;padding:6px 10px}
}
</style>
