<script setup>
import {ref} from 'vue'
import {Document, Close, Top, VideoPause, Loading} from '@element-plus/icons-vue'
import AttachmentButton from './AttachmentButton.vue'
const props = defineProps({
  busy:Boolean, active:Boolean, attachmentDisabled:Boolean,
  documents:{type:Array, default:()=>[]}, documentsReady:Boolean,
  documentError:String, uploadingName:String,
  showAttachments:{type:Boolean, default:true},
  placeholder:{type:String, default:'提出你的文档问题…'}
})
const emit = defineEmits(['send','stop','files','remove','reload'])
const draft = ref('')
const input = ref()
function useExample(question) {
  draft.value = question
  input.value?.focus()
}
defineExpose({useExample})
function submit(e) {
  if (e.isComposing) return
  e.preventDefault()
  if (!draft.value.trim() || props.busy) return
  emit('send', draft.value.trim())
  draft.value = ''
  input.value.focus()
}
</script>
<template>
  <form @submit="submit">
    <div v-if="showAttachments && (documents.length || uploadingName)" class="attachments" aria-label="会话附件">
      <div v-for="document in documents" :key="document.id" class="file-card">
        <div class="file-icon"><el-icon><Document /></el-icon></div>
        <div class="file-info">
          <span :title="document.filename">{{ document.filename }}</span>
          <small>{{ document.chunk_count }} 个片段 · {{ Math.max(1, Math.round(document.size_bytes / 1024)) }} KB</small>
        </div>
        <button type="button" class="remove" :aria-label="'移除 '+document.filename"
          :disabled="attachmentDisabled"
          @click="emit('remove',document)"><el-icon><Close /></el-icon></button>
      </div>
      <div v-if="uploadingName" class="file-card pending" role="status">
        <div class="file-icon"><el-icon class="is-loading"><Loading /></el-icon></div>
        <div class="file-info"><span>{{ uploadingName }}</span><small>正在解析…</small></div>
      </div>
    </div>
    <p v-if="documentError" class="file-error" role="alert">{{ documentError }}
      <button v-if="!documentsReady" type="button" class="retry" @click="emit('reload')">重试</button>
    </p>
    <textarea ref="input" rows="2" v-model="draft" maxlength="2000" aria-label="文档问题" :placeholder="placeholder" @keydown.enter.exact="submit" />
    <div class="composer-actions">
      <div v-if="showAttachments" class="attachment-tools">
        <AttachmentButton :disabled="attachmentDisabled || documents.length>=5" @files="emit('files',$event)" />
        <span class="attachment-label" v-if="!documentsReady && !documentError">正在加载文件…</span>
        <span class="attachment-label" v-else-if="documents.length">{{ documents.length }} / 5 个文件</span>
        <span class="attachment-label" v-else>上传文件 · 最大 10 MB</span>
      </div>
      <button v-if="active" class="send" type="button" aria-label="停止" title="停止" @click="emit('stop')"><el-icon><VideoPause /></el-icon></button>
      <button v-else class="send" type="submit" aria-label="发送" title="发送" :disabled="busy || !draft.trim()"><el-icon><Top /></el-icon></button>
    </div>
  </form>
</template>
<style scoped>
form {display:flex;flex-direction:column;gap:8px;background:#fffdf8;border:1px solid #d6bd97;padding:12px 14px;border-radius:14px;box-shadow:0 4px 20px #713c1410}
textarea {width:100%;min-width:0;resize:none;border:none;background:transparent;font:inherit;color:inherit;padding:4px;min-height:3em;max-height:8em;field-sizing:content}
textarea:focus {outline:none}
.composer-actions,.attachment-tools {display:flex;align-items:center;gap:9px;min-width:0}
.composer-actions {justify-content:space-between}
.attachment-label {color:#786651;font-size:12px;line-height:1.3}
.send {display:grid;place-items:center;flex:none;width:40px;height:40px;margin-left:auto;background:var(--cinnabar);color:white;border:0;border-radius:50%;cursor:pointer;font-size:20px}
.send:hover:not(:disabled) {background:#79261e}
.attachments {display:flex;gap:8px;overflow-x:auto;padding:2px 0 5px}
.file-card {display:flex;align-items:center;gap:8px;flex:0 0 210px;max-width:100%;min-width:0;border:1px solid #decbb0;border-radius:8px;padding:8px;background:#faf2e5}
.file-icon {display:grid;place-items:center;flex:none;width:34px;height:38px;color:var(--cinnabar);background:#f0dfc5;border-radius:5px;font-size:19px}
.file-info {flex:1;min-width:0;line-height:1.5}
.file-info span {display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;color:#49372b;font-size:13px}
.file-info small {display:block;color:#786651;font-size:11px}
.remove,.retry {background:none;color:var(--cinnabar);border:0;cursor:pointer}
.remove {display:grid;place-items:center;width:24px;height:28px;flex:none;font-size:15px}
.remove:hover:not(:disabled) {background:#f0dfc5;border-radius:5px}
.file-error {font-size:12px;line-height:1.5;color:#942e25;overflow-wrap:anywhere}
.pending {border-style:dashed}
form:focus-within {border-color:#a65c43}
button:disabled {opacity:.55;cursor:not-allowed}
@media(max-width:540px){form{padding:10px}.file-card{flex-basis:190px}}
</style>
