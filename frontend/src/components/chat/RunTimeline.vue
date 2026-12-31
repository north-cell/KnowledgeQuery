<script setup>
import { computed } from 'vue'
import { badge } from '../../services/routing'
import { stage, visionErrors } from '../../services/stages'
const props = defineProps({ run:Object, mode:{type:Number,default:4} })
const emit = defineEmits(['open'])
const count = computed(() => (props.run.evidence ?? props.run.evidenceSummary)?.length)
const nodes = computed(() => props.run.localGraph?.result?.nodes?.length ?? props.run.usage?.graph_nodes)
const label = computed(() => {
  const r = props.run
  if (visionErrors[r.error_code]) return visionErrors[r.error_code]
  if (r.visionInfo && r.status === 'running') {
    if (r.step === 'tool.started') return r.stepPayload.name === 'search_docs'
      ? (r.routeInfo?.route === 'personal_kb' ? '正在检索个人知识库' : '正在检索国博资料库') : '正在查询海外文物图谱'
    if (['answer.started','answer.delta'].includes(r.step)) return '正在核验并生成讲解'
  }
  if (r.error_code === 'unsafe_cypher') return '仅支持安全的只读图谱查询，请简化问题后重试'
  if (r.status === 'cancelled') return '已停止'
  if (['timeout','error'].includes(r.tool) || /tool|search/i.test(r.error_code || '')) return '检索工具离线，请稍后重试'
  if (r.status === 'failed') return '生成失败，请重新提问'
  if (r.status !== 'completed') return stage(r.step,r.stepPayload)
  if (props.mode !== 4) return '已完成'
  const refs = new Set(r.content?.match(/\[E\d+\]/g))
  if (refs.size) return '已检索资料 · 使用 ' + refs.size + ' 条依据'
  if (r.tool === 'empty' || /资料不足|未找到/.test(r.content)) return '查无依据'
  return '文档问答'
})
</script>
<template>
  <div>
    <span v-if="run.rewrittenQuery" class="rewrite">{{run.visionInfo ? '已提取图像线索' : '已结合上文改写检索'}}</span>
    <span v-if="run.status==='completed' && badge(run)" role="status" class="badge">{{badge(run)}}</span>
    <span v-else role="status">{{ label }}</span>
    <button v-if="mode!==4 && count" type="button" @click="emit('open',run.run_id,$event,'evidence')">溯源依据（{{count}}）</button>
    <button v-if="mode!==4 && (run.localGraph || run.usage?.has_graph || run.hasGraph)" type="button"
      @click="emit('open',run.run_id,$event,'graph')">关联图谱<template v-if="nodes">（{{nodes}} 节点）</template></button>
    <button v-if="run.run_id" type="button" @click="emit('open',run.run_id,$event)">执行过程</button>
  </div>
</template>
<style scoped>
button {border:1px solid #dec49f;border-radius:20px;background:#fffaf0;color:var(--cinnabar);font:inherit;padding:5px 10px;white-space:nowrap;cursor:pointer}
button:hover {text-decoration:underline;text-underline-offset:3px}
div {display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px;margin-top:8px;color:var(--cinnabar);margin-bottom:8px}
.rewrite {color:#82684b;font-size:12px}
.badge {background:#f8efdd;color:#805733;border-radius:4px;padding:4px 7px}
@media(max-width:768px) {button {min-height:36px;padding:6px 12px}}
</style>
