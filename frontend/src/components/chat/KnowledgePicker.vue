<script setup>
import {computed, onMounted, ref, watch} from 'vue'
import {knowledgeApi} from '../../services/api'

const props = defineProps({modelValue: String, attachments: Boolean, disabled: Boolean})
const emit = defineEmits(['update:modelValue', 'consent', 'ready'])
const bases = ref([])
const error = ref('')
const consent = ref(false)
const privateSource = computed(() => props.modelValue === 'uploads' ||
  bases.value.find(k => k.id === props.modelValue)?.visibility === 'private')
watch(() => props.modelValue, () => {
  consent.value = false
  emit('consent', false)
})
async function load() {
  error.value = ''
  emit('ready', false)
  try {
    const {data} = await knowledgeApi.list()
    bases.value = data.data
    if (props.modelValue !== 'uploads' && !bases.value.some(k => k.id === props.modelValue)) {
      emit('update:modelValue', 'public')
    }
    emit('ready', true)
  } catch {
    error.value = '知识库列表加载失败'
  }
}
onMounted(load)
</script>
<template>
  <div class="knowledge-picker">
    <label>资料来源
      <select :value="modelValue" :disabled="disabled" @change="$emit('update:modelValue', $event.target.value)">
        <option v-if="attachments" value="uploads">会话附件</option>
        <option v-for="kb in bases" :key="kb.id" :value="kb.id">
          {{ kb.name }}{{ kb.visibility === 'private' ? '（个人）' : '' }}
        </option>
      </select>
    </label>
    <router-link to="/knowledgebase">管理知识库</router-link>
    <label v-if="privateSource" class="consent">
      <input v-model="consent" type="checkbox" :disabled="disabled" @change="$emit('consent', consent)">
      同意将问题和所选资料的相关原文片段发送给在线模型服务
    </label>
    <span v-if="error" role="alert">{{error}} <button @click="load">重试</button></span>
  </div>
</template>
<style scoped>
.knowledge-picker {display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;padding:8px 12px;font-size:13px;color:#68513c;background:#f9f3e8}
select {background:#fffaf0;border:1px solid #d5c0a0;border-radius:5px;padding:6px 10px;max-width:240px;color:#3c2d25}
a {color:var(--cinnabar)}
.consent {display:flex;align-items:center;gap:5px;line-height:1.4}
</style>
