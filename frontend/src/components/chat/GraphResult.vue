<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import cytoscape from 'cytoscape'

const props = defineProps({ focusNode:String, result: {type:Object, required:true} })
const nodes = computed(() => props.result.nodes || [])
const relationships = computed(() => props.result.relationships || [])
const rows = computed(() => props.result.rows || [])
const selection = ref(props.focusNode ? 'node:' + props.focusNode : '')
const host = ref(null)
let graph
let observer
let autoFit = true
let nodesMoved = false

const typeStyles = {
  CulturalRelic: {name:'文物', fill:'#ead6ad', border:'#ab824c'},
  Museum: {name:'博物馆', fill:'#d5e5dc', border:'#668b79'},
  Image: {name:'图片', fill:'#ead4d1', border:'#aa7770'}
}
const kind = node => node.labels?.find(value => Object.hasOwn(typeStyles,value)) || node.labels?.[0] || '节点'
const colors = type => Object.hasOwn(typeStyles,type) ? typeStyles[type] : {name:type, fill:'#e4dfd4', border:'#948878'}
const label = node => String(node?.properties?.name || node?.properties?.museum_name || node?.properties?.description || node?.labels?.join(' / ') || node?.id || '')
function short(value, limit=24) {
  const characters = Array.from(String(value))
  return characters.length > limit ? characters.slice(0, limit-1).join('') + '…' : String(value)
}
const nodeById = computed(() => new Map(nodes.value.map(node => [node.id, node])))
const legend = computed(() => [...new Set(nodes.value.map(kind))].map(colors))
const nameCounts = computed(() => {
  const counts = new Map()
  for (const node of nodes.value) counts.set(label(node), (counts.get(label(node)) || 0) + 1)
  return counts
})
const optionLabel = node => nameCounts.value.get(label(node)) > 1 ? `${label(node)} · ${node.id}` : label(node)
const nodeId = id => 'node:' + id
const relationshipId = id => 'rel:' + id
const elements = computed(() => [
  ...nodes.value.map(node => ({group:'nodes', data:{
    id:nodeId(node.id), caption:short(label(node)), ...colors(kind(node))
  }})),
  ...relationships.value.filter(rel => nodeById.value.has(rel.source) && nodeById.value.has(rel.target))
    .map(rel => ({group:'edges', data:{
      id:relationshipId(rel.id), source:nodeId(rel.source), target:nodeId(rel.target), caption:rel.type
    }}))
])
const selected = computed(() => {
  if (selection.value.startsWith('rel:')) return relationships.value.find(rel => selection.value === relationshipId(rel.id))
  return nodes.value.find(node => selection.value === nodeId(node.id))
})

const graphStyles = [
  {selector:'node', style:{
    width:88, height:88, shape:'ellipse', 'background-color':'data(fill)',
    'border-color':'data(border)', 'border-width':1.5, label:'data(caption)',
    'text-valign':'center', 'text-halign':'center', 'text-wrap':'wrap',
    'text-max-width':'74px', 'text-overflow-wrap':'anywhere',
    'font-family':'Microsoft YaHei, PingFang SC, sans-serif', 'font-size':13, color:'#3e352b'
  }},
  {selector:'edge', style:{
    width:1.8, 'curve-style':'bezier', 'line-color':'#99866c',
    'target-arrow-shape':'triangle', 'target-arrow-color':'#99866c', 'arrow-scale':0.9,
    'source-distance-from-node':4, 'target-distance-from-node':4,
    label:'data(caption)', 'text-rotation':'autorotate', 'font-size':12, color:'#6d5b47',
    'font-family':'Microsoft YaHei, PingFang SC, sans-serif',
    'text-background-color':'#fffcf5', 'text-background-opacity':1,
    'text-background-padding':'3px', 'text-background-shape':'roundrectangle'
  }},
  {selector:'node.inspected', style:{'border-color':'#942e25','border-width':3,'underlay-color':'#c3936a','underlay-opacity':0.22,'underlay-padding':6}},
  {selector:'edge.inspected', style:{'line-color':'#942e25','target-arrow-color':'#942e25',width:3,color:'#942e25'}}
]

function fitGraph() {
  if (!graph || !graph.elements().length || !graph.width() || !graph.height()) return
  graph.fit(undefined, 24)
  if (graph.zoom() > 1.25) {
    graph.zoom({level:1.25, renderedPosition:{x:graph.width()/2, y:graph.height()/2}})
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

function syncSelection() {
  if (!graph) return
  graph.batch(() => {
    graph.elements('.inspected').removeClass('inspected')
    if (selection.value) graph.getElementById(selection.value).addClass('inspected')
  })
}

function destroyGraph() {
  observer?.disconnect()
  observer = undefined
  graph?.destroy()
  graph = undefined
}

function initializeGraph() {
  destroyGraph()
  if (!host.value || !nodes.value.length) return
  graph = cytoscape({
    container:host.value, elements:elements.value, style:graphStyles,
    layout:{name:'preset'}, minZoom:0.15, maxZoom:3, boxSelectionEnabled:false, autounselectify:true
  })
  graph.on('tap', 'node, edge', event => { selection.value = event.target.id() })
  graph.on('tap', event => { if (event.target === graph) selection.value = '' })
  graph.on('grab', 'node', event => { selection.value = event.target.id() })
  graph.on('drag', 'node', () => {
    autoFit = false
    nodesMoved = true
  })
  graph.on('dragpan scrollzoom pinchzoom', () => { autoFit = false })
  if (!selected.value) selection.value = ''
  syncSelection()
  resetLayout()
  observer = new ResizeObserver(() => {
    graph?.resize()
    if (autoFit) {
      if (!nodesMoved) orientLayout()
      fitGraph()
    }
  })
  observer.observe(host.value)
}

watch([host, nodes, relationships], initializeGraph, {flush:'post'})
watch(selection, syncSelection)
onBeforeUnmount(destroyGraph)

function display(value) {
  return value !== null && typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value)
}
</script>

<template>
  <section class="graph-result">
    <template v-if="nodes.length">
      <div class="counts">{{result.node_count}} 个节点 · {{result.relationship_count}} 条关系</div>
      <div v-if="nodes.length < result.node_count || relationships.length < result.relationship_count" class="counts">图谱预览展示前 {{nodes.length}} 个节点及 {{relationships.length}} 条关系</div>
      <div class="graph-toolbar" aria-label="图谱操作">
        <button type="button" aria-label="缩小图谱" title="缩小图谱" @click="zoomBy(0.8)">−</button>
        <button type="button" aria-label="放大图谱" title="放大图谱" @click="zoomBy(1.25)">+</button>
        <button type="button" @click="fitView">适应画布</button>
        <button type="button" @click="resetLayout">重新布局</button>
      </div>
      <div ref="host" class="canvas" tabindex="0" aria-label="Neo4j 交互式查询图谱，可拖动节点、平移及缩放"></div>
      <div class="graph-caption">
        <div class="legend"><span v-for="item in legend" :key="item.name"><i :style="{background:item.fill,borderColor:item.border}"></i>{{item.name}}</span></div>
        <small>拖动节点或空白处，滚轮缩放</small>
      </div>
      <label class="inspect">查看实体或关系属性
        <select v-model="selection">
          <option value="">请选择</option>
          <optgroup label="节点"><option v-for="node in nodes" :key="node.id" :value="nodeId(node.id)">{{optionLabel(node)}}</option></optgroup>
          <optgroup v-if="relationships.length" label="关系"><option v-for="rel in relationships" :key="rel.id" :value="relationshipId(rel.id)">{{rel.type}} · {{short(label(nodeById.get(rel.source)),12)}} → {{short(label(nodeById.get(rel.target)),12)}}</option></optgroup>
        </select>
      </label>
      <dl v-if="selected" class="properties">
        <dt>{{selected.type ? '关系类型' : '节点标签'}}</dt><dd>{{selected.type || selected.labels?.join(' / ')}}</dd>
        <dt>Element ID</dt><dd>{{selected.id}}</dd>
        <template v-for="(value,key) in selected.properties" :key="key"><dt>{{key}}</dt><dd>{{display(value)}}</dd></template>
        <dd v-if="!Object.keys(selected.properties || {}).length">没有额外属性</dd>
      </dl>
    </template>
    <p v-else-if="rows.length" class="counts">查询仅返回记录或属性值，可查看下方原始记录。</p>
    <p v-else class="counts">Neo4j 未返回记录。</p>
    <details v-if="rows.length" :open="!nodes.length">
      <summary>查询记录（{{result.row_count}} 条）</summary>
      <small v-if="rows.length < result.row_count">显示前 {{rows.length}} 条记录</small>
      <div v-for="(row,i) in rows" :key="i" class="record">
        <strong>记录 {{i+1}}</strong>
        <dl class="properties"><template v-for="(value,key) in row" :key="key"><dt>{{key}}</dt><dd>{{display(value)}}</dd></template></dl>
      </div>
    </details>
  </section>
</template>

<style scoped>
.counts {font-size:12px;color:#786651;margin:7px 0}
.graph-toolbar {display:flex;flex-wrap:wrap;gap:5px;margin:8px 0}
.graph-toolbar button {border:1px solid #dfcbae;background:#fffaf0;color:#765131;font:inherit;font-size:12px;padding:4px 8px;border-radius:4px;cursor:pointer}
.graph-toolbar button:hover {background:#f0e2cd;color:var(--cinnabar)}
.canvas {position:relative;overflow:hidden;overscroll-behavior:contain;touch-action:none;border:1px solid #e0cdb0;border-radius:5px;background:#fffcf5;width:100%;height:clamp(300px,45vh,500px);cursor:grab}
.canvas:active {cursor:grabbing}
.graph-caption {display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 12px;margin:6px 0;color:#786651;font-size:11px}
.legend {display:flex;flex-wrap:wrap;gap:4px 10px}
.legend span {display:inline-flex;align-items:center;gap:4px}
.legend i {width:10px;height:10px;border:1px solid;border-radius:50%}
.graph-caption small {font-size:11px}
.inspect {display:grid;gap:4px;font-size:12px;color:#786651;margin-top:10px}
select {max-width:100%;min-width:0;padding:6px;border:1px solid #e0cdb0;border-radius:4px;background:#fffaf0;color:#372c24}
.properties {margin:6px 0;font-size:12px}
dt {font-weight:600;color:#786651;margin-top:5px}
dd {margin:0;white-space:pre-wrap;overflow-wrap:anywhere}
summary {cursor:pointer;color:#8f4a2e;font-size:13px;margin-top:9px}
.record {border-top:1px solid #e0cdb0;margin-top:8px;padding-top:8px}
.record strong {font-size:12px;color:#786651}
</style>
