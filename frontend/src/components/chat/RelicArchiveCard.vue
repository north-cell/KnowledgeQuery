<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {museumOfficialUrl, parseMuseumName, trusted} from '../../services/stream'
import {adjacent, cleanField, imageUrl, isKind, materials, nodeName} from '../../services/relic'

const props = defineProps({node:Object, result:Object, askingDisabled:Boolean, readonly:Boolean})
const emit = defineEmits(['select','ask'])
const fields = computed(() => props.node.properties || {})
const title = computed(() => nodeName(props.node))
const museum = computed(() => isKind(props.node, 'Museum'))
const image = computed(() => isKind(props.node, 'Image'))
const related = computed(() => adjacent(props.result, props.node, image.value ? 'HAS_IMAGE' : '所在博物馆', 'CulturalRelic'))
const venue = computed(() => {
  const host = museum.value ? props.node : adjacent(props.result, props.node, '所在博物馆', 'Museum')[0]
  return parseMuseumName(cleanField(host?.properties?.museum_name) || cleanField(host?.properties?.name) ||
    cleanField(fields.value.museum_name))
})
const official = computed(() => {
  const p = fields.value
  return [p.official_url, p.url, p.source_url, p.website].find(v => trusted(v) && !/github\.com/i.test(v)) ||
    museumOfficialUrl(venue.value.name)
})
const tags = computed(() => {
  const p = fields.value
  return [['朝代', cleanField(p.dynasty)], ['器类', cleanField(p.type)],
    ['材质', materials(p)], ['作者', cleanField(p.author)]].filter(([,value]) => value)
})
const questions = computed(() => {
  const name = title.value, host = venue.value.name, dynasty = cleanField(fields.value.dynasty)
  if (museum.value) return [
    ['盘点该馆代表藏品', `${name}收藏了哪些最具代表性的中国文物？`],
    ['按朝代梳理该馆藏品', `请按朝代梳理${name}收录的主要中国文物藏品。`]
  ]
  if (image.value) return []
  const items = [['详细介绍这件文物', `请详细介绍一下「${name}」的历史背景、器物特征与馆藏信息。`]]
  if (host) items.push(['查看同馆其他藏品', `${host}还有哪些与「${name}」相关或具代表性的中国文物藏品？`])
  if (dynasty) items.push(['查询同朝代相关藏品', `海外三馆图谱中还有哪些${dynasty}时期的代表性文物？`])
  return items
})

const photo = computed(() => imageUrl(props.result, props.node))
const state = ref('loading')
const lightbox = ref()
const description = ref()
const expanded = ref(false)
const overflows = ref(false)
watch([photo, () => props.node.id], () => {
  lightbox.value?.close()
  state.value = 'loading'
  expanded.value = false
})
const observer = new ResizeObserver(() => {
  const el = description.value
  if (el) overflows.value = el.scrollHeight > 3 * parseFloat(getComputedStyle(el).lineHeight) + 1
})
watch(description, el => {
  observer.disconnect()
  if (el) observer.observe(el)
})
onBeforeUnmount(() => observer.disconnect())
</script>

<template>
  <article class="archive-card">
    <div class="catalogue" :class="{museum}">
      <div v-if="!museum" class="archive-frame">
        <button v-if="photo && state!=='failed'" class="photo" :class="state" :disabled="state!=='loaded'"
          :aria-label="'放大查看' + title" @click="lightbox.showModal()">
          <img :key="photo" :src="photo" :alt="title" loading="lazy" decoding="async" referrerpolicy="no-referrer"
            @load="state='loaded'" @error="state='failed'">
          <span v-if="state==='loaded'">放大 ⤢</span>
        </button>
        <div v-else class="placeholder">
          <svg viewBox="0 0 80 66" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
            <path d="M27 6q13 3 26 0l-7 9v7c0 8 16 9 16 20q0 9-11 15l2 4H27l2-4Q18 51 18 42c0-11 16-12 16-20v-7Z"/>
            <path d="M32 15h16M33 20h14M25 32q15 5 30 0M19 41q21 7 42 0M20 48q20 7 40 0M29 57h22M11 61h58"/>
            <path d="m32 39 3-2 3 3-3 2Zm10 1 3-3 3 2-3 3Z"/>
            <rect x="58" y="7" width="14" height="17" rx="1" stroke="#a14936"/>
            <path d="M61 11h8m-4-2v12m-4-7v6h8v-6" stroke="#a14936"/>
          </svg>
          {{photo ? '海外图床加载失败' : '暂未收录馆藏影像'}}
          <button v-if="photo" @click="state='loading'">重新加载</button>
        </div>
      </div>
      <div class="metadata">
        <h3>{{title}}</h3>
        <p v-if="museum && venue.subtitle" class="subtitle">{{venue.subtitle}}</p>
        <span v-if="museum" class="venue">本次图谱关联 {{related.length}} 件藏品</span>
        <span v-else-if="venue.name" class="venue">{{venue.name}}</span>
        <template v-if="!museum && !image">
          <div v-if="tags.length" class="tags">
            <span v-for="[key,value] in tags" :key="key">{{key}} · {{value}}</span>
          </div>
          <p v-if="cleanField(fields.size)">尺寸　{{cleanField(fields.size)}}</p>
          <p v-if="cleanField(fields.entry_time)">入藏时间　{{cleanField(fields.entry_time)}}</p>
        </template>
        <p v-if="cleanField(fields.description)" ref="description" :class="{clamp:!expanded}">{{cleanField(fields.description)}}</p>
        <button v-if="overflows" @click="expanded=!expanded">{{expanded ? '收起简介' : '展开简介'}}</button>
        <div v-if="related.length" class="related">
          <button v-for="item in related.slice(0,6)" :key="item.id" @click="emit('select', item.id)">{{nodeName(item)}} →</button>
        </div>
      </div>
    </div>
    <footer>数据来源：海外三馆知识图谱
      <a v-if="official" :href="official" target="_blank" rel="noopener noreferrer">馆方官网 ↗</a>
    </footer>
    <div v-if="questions.length && !readonly" class="questions">
      <button v-for="[label,question] in questions" :key="label" :disabled="askingDisabled"
        @click="emit('ask',question,{preferSource:'overseas_kg'})">{{label}}</button>
      <small v-if="askingDisabled">回答生成中，请稍后追问</small>
    </div>
    <Teleport to="body">
      <dialog ref="lightbox" class="lightbox" :aria-label="title" @click.self="lightbox.close()">
        <header>{{title}}<button autofocus aria-label="关闭影像" @click="lightbox.close()">×</button></header>
        <img v-if="state==='loaded'" :src="photo" :alt="title" decoding="async" loading="lazy"
          referrerpolicy="no-referrer" @error="lightbox.close(); state='failed'">
      </dialog>
    </Teleport>
  </article>
</template>

<style scoped>
.archive-card {container-type:inline-size;color:#473627;font:13px/1.7 "Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
.catalogue {display:grid;gap:14px}
.archive-frame,.photo,.placeholder {width:100%;height:168px;border-radius:9px;overflow:hidden}
.archive-frame {border:1px solid #e4d1b0;background:#f7f0e1}
button,a {color:#942e25;font:inherit;cursor:pointer;background:none;border:0;padding:0}
button:hover,a:hover {text-decoration:underline;text-underline-offset:3px}
.photo {position:relative;display:block;cursor:zoom-in;height:100%}
.photo img {display:block;width:100%;height:100%;object-fit:contain}
.photo span {position:absolute;right:4px;bottom:4px;color:white;font-size:11px;background:#251606ad;border-radius:4px;padding:1px 5px}
.loading {background:linear-gradient(110deg,#f9f2e6 30%,#fffdf9 48%,#f9f2e6 66%) 0 0/240% 100%;animation:sheen 1.6s infinite;cursor:wait}
.loading img {opacity:0}
@keyframes sheen {to {background-position:-180% 0}}
@media(prefers-reduced-motion:reduce) {.loading {animation:none}}
.placeholder {height:100%;display:grid;place-content:center;justify-items:center;gap:3px;color:#805e3b;font-size:12px;
  background:repeating-linear-gradient(45deg,#c69f6010 0 1px,transparent 1px 6px)}
svg {width:70px;color:#aa8353}
h3 {font:600 20px/1.45 var(--song);color:#492d20;margin:0;padding-right:24px}
.subtitle,footer {color:#806744;font-size:12px}
.venue {display:inline-block;padding:2px 8px;border-radius:4px;background:#e5efe7;color:#355e4a;margin-top:7px}
.tags,.questions,.related,footer {display:flex;gap:6px;flex-wrap:wrap;margin-top:10px;align-items:center}
.tags span {background:#f7eedc;color:#77552e;padding:2px 7px;border-radius:4px;font-size:12px}
p {margin:6px 0 0}
.clamp {display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
footer {justify-content:space-between;border-top:1px solid #eadcc5;padding-top:9px}
.questions button,.related button {border:1px solid #dec5a1;border-radius:18px;padding:5px 11px;font-size:12px;background:#fffaf0;max-width:100%;overflow-wrap:anywhere}
.questions button:disabled {cursor:wait;color:#886f60;opacity:.7}
.lightbox {background:#15120ff2;padding:0;margin:auto;color:white;border:0;width:100vw;height:100dvh;max-width:none;max-height:none;overflow-wrap:anywhere}
.lightbox[open] {display:flex;flex-direction:column}
.lightbox header {display:flex;align-items:center;justify-content:space-between;padding:10px 18px}
.lightbox button {color:white;min-width:44px;height:44px;font-size:26px}
.lightbox img {flex:1;min-height:0;object-fit:contain;width:100%;padding-bottom:12px}
@container (min-width:520px) {
  .catalogue:not(.museum) {grid-template-columns:136px minmax(0,1fr)}
  .archive-frame {height:136px}
}
</style>
