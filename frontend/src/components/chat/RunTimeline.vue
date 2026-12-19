<script setup>
import { computed } from 'vue'
import { stage } from '../../services/stages'
const props = defineProps({ run:Object })
const label = computed(() => {
  const r = props.run
  if (r.status === 'cancelled') return '已停止'
  if (['timeout','error'].includes(r.tool) || /tool|search/i.test(r.error_code || '')) return '检索工具离线，请稍后重试'
  if (r.status === 'failed') return '生成失败，请重新提问'
  if (r.status !== 'completed') return stage(r.step)
  const refs = new Set(r.content?.match(/\[E\d+\]/g))
  if (refs.size) return '已检索馆藏资料 · 使用 ' + refs.size + ' 条依据'
  if (r.tool === 'empty' || /资料不足|未找到/.test(r.content)) return '查无依据'
  return '智能导览'
})
</script>
<template>
  <div>
    <span role="status">{{ label }}</span>
    <router-link v-if="run.run_id" :to="{name:'Execution',params:{rid:run.run_id}}">执行过程 ↗</router-link>
  </div>
</template>
<style scoped>
a {border-left:1px solid #d7c5aa;padding-left:12px;margin-left:12px;white-space:nowrap}
div {font-size:14px;color:var(--cinnabar);margin-bottom:8px}
</style>
