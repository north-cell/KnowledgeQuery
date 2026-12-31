<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import cytoscape from 'cytoscape'
import RelicArchiveCard from './RelicArchiveCard.vue'
import {imageUrl, isKind, nodeName} from '../../services/relic'
import {graphCache} from '../../stores/graphCache'

const props = defineProps({
  focusNode:String, result:{type:Object, required:true}, mode:{type:String, default:'drawer'},
  interactionLocked:Boolean, askingDisabled:Boolean, readonly:Boolean
})
const emit = defineEmits(['ask','select'])
const nodes = computed(() => props.result.nodes || [])
const relationships = computed(() => props.result.relationships || [])
const selection = ref('')
const selected = computed(() => nodes.value.find(node => node.id === selection.value))
const relics = computed(() => nodes.value.filter(node => isKind(node,'CulturalRelic')))
const host = ref(null)
const panel = ref(null)
const embedded = computed(() => props.mode === 'embedded')
const locked = computed(() => props.mode !== 'fullscreen' && props.interactionLocked)
const touchZoom = computed(() => !locked.value && (!embedded.value || graphCache.mobile.value))
let graph, observer
let autoFit = true
let nodesMoved = false

const typeStyles = {
  CulturalRelic: {name:'文物', fill:'#f5ebd4', border:'#b38748'},
  Museum: {name:'博物馆', fill:'#dce9e2', border:'#557a68'},
  Image: {name:'影像', fill:'#f2deda', border:'#aa5a4d'}
}
const kind = node => node.labels?.find(value => Object.hasOwn(typeStyles,value)) || 'CulturalRelic'
const legend = computed(() => [...new Set(nodes.value.map(kind))].map(key => typeStyles[key]))
const hasPictures = computed(() => nodes.value.some(node => isKind(node,'CulturalRelic') && imageUrl(props.result,node)))
function caption(node) {
  if (isKind(node,'Image')) return '藏品影像'
  const chars = Array.from(nodeName(node))
  return chars.length > 16 ? chars.slice(0,15).join('') + '…' : chars.join('')
}
const elements = computed(() => [
  ...nodes.value.map(node => ({group:'nodes',
    classes:kind(node) + (imageUrl(props.result,node) ? ' pictured' : ''),
    data:{id:'node:' + node.id, key:node.id, caption:caption(node), ...typeStyles[kind(node)]}
  })),
  ...relationships.value.map(rel => ({group:'edges', data:{
    id:'rel:' + rel.id, source:'node:' + rel.source, target:'node:' + rel.target,
    caption:rel.type === 'HAS_IMAGE' ? '馆藏影像' : rel.type
  }}))
])

const graphStyles = [
  {selector:'node', style:{
    width:92, height:92, shape:'ellipse', 'background-color':'data(fill)',
    'border-color':'data(border)', 'border-width':1.8, label:'data(caption)',
    'text-valign':'center', 'text-halign':'center', 'text-wrap':'wrap',
    'text-max-width':'78px', 'text-overflow-wrap':'anywhere',
    'font-family':'Microsoft YaHei, PingFang SC, sans-serif', 'font-size':13, 'line-height':1.24, color:'#3e352b',
    'underlay-shape':'ellipse'
  }},
  {selector:'node.Museum', style:{shape:'round-rectangle',width:118,height:58,'border-width':2,
    'text-max-width':'104px','underlay-shape':'round-rectangle'}},
  {selector:'node.Image', style:{width:72,height:72}},
  {selector:'node.CulturalRelic.pictured', style:{'border-style':'double','border-width':4,
    'underlay-color':'#c99e52','underlay-opacity':0.16,'underlay-padding':4}},
  {selector:'.dim', style:{opacity:0.35}},
  {selector:'edge', style:{
    width:1.8, 'curve-style':'bezier', 'line-color':'#99866c',
    'target-arrow-shape':'triangle', 'target-arrow-color':'#99866c', 'arrow-scale':0.9,
    'source-distance-from-node':4, 'target-distance-from-node':4,
    label:'data(caption)', 'text-rotation':'autorotate', 'font-size':12, color:'#6d5b47',
    'font-family':'Microsoft YaHei, PingFang SC, sans-serif',
    'text-background-color':'#fffcf5', 'text-background-opacity':1,
    'text-background-padding':'3px', 'text-background-shape':'roundrectangle'
  }},
  {selector:'node.inspected', style:{'border-style':'solid','border-color':'#942e25','border-width':3,'underlay-color':'#c3936a','underlay-opacity':0.22,'underlay-padding':6}},
]

function fitGraph() {
  if (!graph || !graph.elements().length || !graph.width() || !graph.height()) return
  graph.fit(undefined, graph.width() < 400 ? 12 : 24)
  const maximum = props.mode === 'fullscreen' ? 1.85 : 1.25
  if (graph.zoom() > maximum) {
    graph.zoom({level:maximum, renderedPosition:{x:graph.width()/2, y:graph.height()/2}})
  }
}

function fitView() {
  autoFit = true
  fitGraph()
}

function zoomBy(factor) {
  if (!graph) return
  autoFit = false
  graph.zoom({level:graph.zoom()*factor, renderedPosition:{x:graph.width()/2, y:graph.height()/2}})
}

// Choose the orientation that makes the best use of the current viewport.
function orientLayout() {
  if (!graph || graph.nodes().length < 2) return
  const bounds = graph.elements().boundingBox()
  const width = graph.width() - 48
  const height = graph.height() - 48
  const normal = Math.min(width/bounds.w, height/bounds.h)
  const rotated = Math.min(width/bounds.h, height/bounds.w)
  if (rotated <= normal * 1.1) return
  const cx = (bounds.x1 + bounds.x2) / 2
  const cy = (bounds.y1 + bounds.y2) / 2
  graph.nodes().positions(node => {
    const {x,y} = node.position()
    return {x:cx+y-cy, y:cy-x+cx}
  })
}

function resetLayout() {
  if (!graph) return
  autoFit = true
  nodesMoved = false
  // A single collection reads more clearly as a balanced fan than a force layout.
  const museums = graph.nodes('.Museum')
  const items = graph.nodes('.CulturalRelic')
  if (museums.length === 1 && items.length >= 2 && items.length <= 4 &&
      museums.neighborhood('node').length === items.length && items.length + 1 === graph.nodes().length) {
    const wide = graph.width() > graph.height() * 1.3
    const spacing = wide ? 156 : 108
    const half = (items.length - 1) / 2
    const horizontal = wide && items.length === 2
    museums.position({x:0,y:horizontal ? 0 : 112})
    items.positions((_,i) => ({
      x:(i-half) * (horizontal ? 360 : spacing),
      y:horizontal ? 0 : -82 + Math.abs(i-half)*34
    }))
    fitGraph()
    return
  }
  const layout = graph.layout(graph.edges().length ? {
    name:'cose', animate:false, fit:false, randomize:true, componentSpacing:100,
    nodeRepulsion:()=>12000, idealEdgeLength:()=>110, nodeOverlap:12, gravity:0.3, numIter:750
  } : {name:'grid', animate:false, fit:false, avoidOverlap:true, avoidOverlapPadding:30})
  layout.one('layoutstop', () => {
    orientLayout()
    fitGraph()
  })
  layout.run()
}

function selectNode(id, center = false) {
  if (!graph) return
  const node = graph.getElementById('node:' + id)
  selection.value = node.length ? id : ''
  emit('select', selection.value)
  graph.batch(() => {
    graph.elements().removeClass('inspected dim')
    if (!node.length) return
    graph.elements().difference(node.closedNeighborhood()).addClass('dim')
    node.addClass('inspected')
  })
  if (panel.value) panel.value.scrollTop = 0
  graph.stop(true)
  if (center && node.length) {
    autoFit = false
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) graph.center(node)
    else graph.animate({center:{eles:node}, duration:260})
  }
}

// A transparent tap surface lets the browser own pan-y even over a draggable
// node. Native clicks are cancelled on swipe and forwarded as Cytoscape taps.
function tapLocked(event) {
  if (!graph) return
  const box = event.currentTarget.getBoundingClientRect()
  const x = event.clientX - box.left, y = event.clientY - box.top
  const node = graph.nodes().toArray().reverse().find(node => {
    const b = node.renderedBoundingBox({includeLabels:false, includeOverlays:false})
    return x >= b.x1 && x <= b.x2 && y >= b.y1 && y <= b.y2
  })
  const target = node || graph
  target.emit('tap')
}

function wheel(event) {
  if (!embedded.value || touchZoom.value) return
  event.stopPropagation()
  if (!locked.value && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    zoomBy(event.deltaY < 0 ? 1.12 : 1/1.12)
  }
}

function destroyGraph() {
  observer?.disconnect()
  graph?.destroy()
  graph = undefined
}

function initializeGraph() {
  destroyGraph()
  if (!host.value || !nodes.value.length) return
  graph = cytoscape({
    container:host.value, elements:elements.value, style:graphStyles,
    layout:{name:'preset'}, minZoom:0.15, maxZoom:3, boxSelectionEnabled:false, autounselectify:true,
    userPanningEnabled:!locked.value, userZoomingEnabled:touchZoom.value
  })
  graph.on('tap', 'node', event => {
    selectNode(event.target.data('key'))
    if (embedded.value && graphCache.mobile.value) nextTick(() => {
      panel.value?.scrollIntoView({block:'nearest', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'})
    })
  })
  graph.on('tap', event => { if (event.target === graph) selectNode('') })
  graph.on('drag', 'node', () => {
    autoFit = false
    nodesMoved = true
  })
  graph.on('dragpan scrollzoom pinchzoom', () => { autoFit = false })
  resetLayout()
  const active = props.focusNode || selection.value
  if (active) selectNode(active)
  let wide = graph.width() > graph.height() * 1.3
  observer = new ResizeObserver(() => {
    graph?.resize()
    if (autoFit) {
      const nowWide = graph.width() > graph.height() * 1.3
      if (!nodesMoved && wide !== nowWide) {
        wide = nowWide
        resetLayout()
        return
      }
      if (!nodesMoved) orientLayout()
      fitGraph()
    }
  })
  observer.observe(host.value)
}

watch([host, nodes, relationships], initializeGraph, {flush:'post'})
watch(() => props.focusNode, id => selectNode(id, true))
watch([locked,touchZoom], () => {
  graph?.userPanningEnabled(!locked.value)
  graph?.userZoomingEnabled(touchZoom.value)
})
onBeforeUnmount(destroyGraph)
defineExpose({selectNode})
</script>

<template>
  <section v-if="nodes.length" class="graph-result" :class="mode">
    <div class="workspace">
      <div class="graph-toolbar" aria-label="图谱操作">
        <button class="zoom" aria-label="缩小图谱" @click="zoomBy(0.8)">−</button>
        <button class="zoom" aria-label="放大图谱" @click="zoomBy(1.25)">+</button>
        <button @click="fitView">{{embedded && graphCache.mobile.value ? '适应' : '适应画布'}}</button>
        <button class="relayout" @click="resetLayout">重新布局</button>
        <slot name="actions"/>
      </div>
      <div class="surface" @wheel.capture="wheel">
        <div ref="host" class="canvas" aria-label="文物关系图谱"></div>
        <div v-if="locked" class="tap-layer" @click="tapLocked"></div>
      </div>
      <div class="graph-caption">
        <div class="legend">
          <span v-for="item in legend" :key="item.name"><i :style="{background:item.fill,borderColor:item.border}"></i>{{item.name}}</span>
          <span v-if="hasPictures"><i class="ring"></i>含影像</span>
        </div>
        <span v-if="graphCache.mobile.value && mode!=='fullscreen'">{{locked ? '轻点查看档案' : '双指缩放'}}</span>
        <span v-else>{{embedded ? '点选查看档案 · Ctrl / ⌘ + 滚轮缩放' : '点选查看档案 · 拖动平移'}}</span>
      </div>
    </div>
    <aside ref="panel" v-if="selected || mode==='fullscreen'" class="panel">
      <button v-if="selected" class="dismiss" aria-label="关闭档案卡" @click="selectNode('')">×</button>
      <RelicArchiveCard v-if="selected" :key="selected.id" :node="selected" :result="result"
        :asking-disabled="askingDisabled" :readonly="readonly" @select="selectNode($event,true)"
        @ask="(question,opts)=>emit('ask',question,opts)" />
      <template v-if="mode==='fullscreen'">
        <h3>本图谱藏品清单 · {{relics.length}}</h3>
        <button v-for="node in relics" :key="node.id" class="list-item"
          :aria-pressed="node.id===selection" @click="selectNode(node.id,true)">{{nodeName(node)}}</button>
      </template>
    </aside>
  </section>
  <p v-else>{{result.rows?.length ? '本次仅返回查询记录，无可展示的节点。' : '本次未查到关联文物。'}}</p>
</template>

<style scoped>
.graph-result,.workspace,.panel {min-width:0;min-height:0}
.graph-toolbar,.graph-caption,.legend {display:flex;flex-wrap:wrap;align-items:center;gap:5px}
.graph-toolbar {margin:0 0 9px}
.graph-toolbar button,.graph-toolbar :slotted(button) {border:1px solid #dfcbae;background:#fffaf0;color:#765131;font:12px/1.5 "Microsoft YaHei",sans-serif;padding:5px 8px;border-radius:5px;cursor:pointer}
.graph-toolbar button:nth-child(-n+2) {min-width:30px;font-size:17px;line-height:18px}
.graph-toolbar button:hover,.list-item:hover,.list-item[aria-pressed=true] {background:#f0e2cd;color:var(--cinnabar)}
.surface {position:relative;overflow:hidden;border:1px solid #e0cdb0;border-radius:6px;height:var(--graph-height,360px);
  background:radial-gradient(#dec9a855 .8px,transparent 1px) 0 0/16px 16px,#fffcf5}
.canvas,.tap-layer {position:absolute;inset:0;touch-action:none;cursor:grab}
.tap-layer {touch-action:pan-y;cursor:pointer;z-index:1}
.canvas:active {cursor:grabbing}
.graph-caption {justify-content:space-between;margin-top:8px;color:#786651;font-size:11px}
.legend {gap:10px}
.legend span {display:inline-flex;align-items:center;gap:4px}
.legend i {width:10px;height:10px;border:1px solid;border-radius:50%}
.legend .ring {border:3px double #b38748}
.panel {position:relative;margin-top:12px;background:#fffdf7;padding:14px;border:1px solid #e6d7bf;border-radius:7px}
.dismiss {position:absolute;z-index:1;right:4px;top:4px;border:1px solid #e6d7bf;background:#fffaf0ed;color:#942e25;cursor:pointer;width:44px;height:44px;border-radius:50%;font-size:20px}
.fullscreen {flex:1;display:grid;grid-template-columns:minmax(0,1fr) max(32%,340px)}
.fullscreen .workspace {display:flex;flex-direction:column;padding:14px}
.fullscreen .surface {flex:1;min-height:0}
.fullscreen .panel {overflow:auto;overscroll-behavior:contain;margin:0;border-radius:0}
h3 {font:600 17px var(--song);color:#6a452c;margin:16px 0 9px}
.list-item {display:block;width:100%;text-align:left;background:none;border:0;border-top:1px solid #ecdcc4;padding:10px 5px;color:#694932;cursor:pointer;overflow-wrap:anywhere}
@media(max-width:768px) {
  .embedded .surface {height:280px}
  .embedded .graph-toolbar {flex-wrap:nowrap}
  .embedded .graph-toolbar .zoom,.embedded .graph-toolbar .relayout {display:none}
  .fullscreen {grid-template-columns:minmax(0,1fr);grid-template-rows:45% 55%}
  .fullscreen .workspace {padding:8px}
  .fullscreen .panel {border-radius:16px 16px 0 0;padding-bottom:max(18px,env(safe-area-inset-bottom))}
  .graph-toolbar button,.graph-toolbar :slotted(button) {padding:6px 8px;min-height:44px;min-width:44px;white-space:nowrap}
  .panel {padding:10px}
}
</style>
