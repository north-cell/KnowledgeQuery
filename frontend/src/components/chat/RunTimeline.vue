<script setup>
import { computed } from 'vue'
import { badge } from '../../services/routing'
import { stage } from '../../services/stages'
const props = defineProps({ run:Object, mode:{type:Number,default:4} })
const emit = defineEmits(['open'])
const label = computed(() => {
  const r = props.run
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
    <span v-if="run.rewrittenQuery" class="rewrite">已结合上文改写检索</span>
    <span v-if="run.status==='completed' && badge(run)" role="status" class="badge">{{badge(run)}}</span>
    <span v-else role="status">{{ label }}</span>
    <button v-if="run.run_id" type="button" @click="emit('open',run.run_id,$event)">执行过程</button>
  </div>
</template>
<style scoped>
button {border:0;border-left:1px solid #d7c5aa;background:none;color:var(--cinnabar);font:inherit;padding:0 0 0 12px;white-space:nowrap;cursor:pointer}
button:hover {text-decoration:underline;text-underline-offset:3px}
div {display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px;margin-top:8px;color:var(--cinnabar);margin-bottom:8px}
.rewrite {color:#82684b;font-size:12px}
.badge {background:#f8efdd;color:#805733;border-radius:4px;padding:4px 7px}
</style>
