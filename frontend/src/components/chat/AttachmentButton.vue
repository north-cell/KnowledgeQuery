<script setup>
import { ref } from 'vue'
import { Paperclip } from '@element-plus/icons-vue'

defineProps({
  disabled: Boolean,
  title: {type: String, default: '上传文件（TXT、MD、PDF、DOCX）'},
})
const emit = defineEmits(['files'])
const picker = ref()

function selected(event) {
  const files = Array.from(event.target.files)
  event.target.value = ''
  if (files.length) emit('files', files)
}
</script>

<template>
  <div class="attachment-picker">
    <input ref="picker" type="file" accept=".txt,.md,.pdf,.docx" multiple hidden @change="selected" />
    <button type="button" class="attachment-button" aria-label="上传文件"
      :title="title" :disabled="disabled" @click="picker.click()">
      <el-icon><Paperclip /></el-icon>
    </button>
  </div>
</template>

<style scoped>
.attachment-picker {display:flex;flex:none}
.attachment-button {
  display:grid;place-items:center;width:38px;height:38px;border:1px solid #d6bd97;
  border-radius:8px;background:transparent;color:#795638;cursor:pointer;font-size:21px;
}
.attachment-button:hover:not(:disabled) {background:#f3e7d4;color:var(--cinnabar);border-color:#ba986d}
.attachment-button:disabled {opacity:.45;cursor:not-allowed}
</style>
