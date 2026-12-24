<script setup>
import {computed,ref,watch,nextTick,onMounted,onUnmounted} from 'vue'
import {agentApi} from '../../services/api'
import {useAgentRun} from '../../composables/useAgentRun'
import GalleryOpening from './GalleryOpening.vue'
import RunTimeline from './RunTimeline.vue'
import EvidenceDrawer from './EvidenceDrawer.vue'
import ExecutionDrawer from './ExecutionDrawer.vue'
import PaneDivider from './PaneDivider.vue'
import MessageComposer from './MessageComposer.vue'
import KnowledgePicker from './KnowledgePicker.vue'

const props = defineProps({sid:[Number,String],collapsed:Boolean})
const emit = defineEmits(['updated'])
const {messages,active,busy,error,send,stop,restore} = useAgentRun(props.sid,()=>emit('updated'))
const documents = ref([])
const documentsReady = ref(false)
const managing = ref(false)
const documentError = ref('')
const uploadingName = ref('')
const attachmentDisabled = computed(()=>busy.value || managing.value || !documentsReady.value)
const kbId = ref('uploads')
const consent = ref(false)
const kbReady = ref(false)
const composerBusy = computed(()=>busy.value || managing.value || !kbReady.value ||
  (kbId.value === 'uploads' && (!documentsReady.value || !documents.value.length)) ||
  (kbId.value !== 'public' && !consent.value))
const docErrors = {
  unsupported_file_type:'仅支持 TXT、Markdown、PDF、DOCX 文件。',
  file_too_large:'文件超过 10 MB。',
  document_too_long:'文档过长（最多 300 页 PDF 或 30 万字符）。',
  no_extractable_text:'未找到可提取的文字。扫描版 PDF 需要先进行 OCR。',
  encrypted_document:'请先解除 PDF 密码保护。',
  invalid_document:'文件内容无法解析，请检查文件格式。',
  invalid_filename:'文件名无效或过长。',
  duplicate_document:'该文件已经上传。',
  document_limit:'每个会话最多上传 5 个文件。',
  run_active:'请等待当前问答完成或停止后管理文件。',
  not_found:'文件或会话不存在。',
}
function explain(e) {
  return docErrors[e.response?.data?.error?.code] || '操作失败，请重试。'
}
async function loadDocuments() {
  documentsReady.value = false
  documentError.value = ''
  try {
    const {data} = await agentApi.documents(props.sid)
    documents.value = data
    documentsReady.value = true
  } catch (e) {
    documentError.value = explain(e)
  }
}
async function uploadFiles(files) {
  if (!files.length || attachmentDisabled.value) return
  managing.value = true
  documentError.value = ''
  const failures = []
  for (const file of files) {
    if (documents.value.length >= 5) {
      failures.push('每个会话最多上传 5 个文件。')
      break
    }
    if (file.size > 10 * 1024 * 1024) {
      failures.push(file.name + '：文件超过 10 MB。')
      continue
    }
    try {
      uploadingName.value = file.name
      const {data} = await agentApi.uploadDocument(props.sid,file)
      documents.value.push(data)
    } catch (e) {
      failures.push(file.name + '：' + explain(e))
    }
  }
  uploadingName.value = ''
  managing.value = false
  documentError.value = failures.join(' ')
}
async function removeDocument(document) {
  if (busy.value || managing.value) return
  managing.value = true
  documentError.value = ''
  try {
    await agentApi.deleteDocument(props.sid,document.id)
    documents.value = documents.value.filter(item=>item.id!==document.id)
  } catch (e) {
    documentError.value = explain(e)
  } finally {
    managing.value = false
  }
}
function question(content) {
  if (composerBusy.value) return
  if ((kbId.value === 'uploads' || kbId.value !== 'public') && !consent.value) {
    documentError.value = '请先确认原文发送授权。'
    return
  }
  send(content, {kb_id:kbId.value === 'uploads' ? null : kbId.value, model_consent:consent.value})
}
function reload() {
  loadDocuments()
  restore()
}
const selected = ref(null)
const selectedRun = ref(null)
const thread = ref()
const paused = ref(false)
const height = ref()
let trigger
function size() { height.value = window.visualViewport?.height + 'px' }
onMounted(()=>{
  size()
  loadDocuments()
  window.visualViewport?.addEventListener('resize',size)
})
onUnmounted(()=>window.visualViewport?.removeEventListener('resize',size))
function show(item,answer,event) {
  trigger = event.currentTarget
  selectedRun.value = null
  selected.value = {item,answer}
}
function showExecution(rid,event) {
  trigger = event.currentTarget
  selected.value = null
  selectedRun.value = rid
}
function close() {
  selected.value = null
  selectedRun.value = null
  nextTick(()=>trigger?.focus())
}
function latest() {
  paused.value = false
  thread.value.scrollTop = thread.value.scrollHeight
}
function scroll({target}) {
  paused.value = target.scrollHeight - target.scrollTop - target.clientHeight > 48
}
watch(messages,()=>{ if (!paused.value) latest() },{deep:true,flush:'post'})
function source(m,part) { return m.evidence?.find(e=>'['+e.ref+']' === part) }
function first(m) {return source(m,m.content.match(/\[E\d+\]/)?.[0])}
</script>
<template>
  <section class="guide" :style="{height}">
    <main>
      <header class="mode-title" :class="{collapsed}">文档问答</header>
      <div class="thread" ref="thread" @scroll="scroll">
        <div class="page" :class="{empty:!messages.length}">
          <GalleryOpening v-if="!messages.length && !busy" :mode="4">
            <p class="intro-note">{{ kbId !== 'uploads' ? '从所选知识库中查找答案，点击引用即可核对原文。' : documents.length ? '从已上传的文件中查找答案，点击引用即可核对原文。' : '上传资料，或选择已有知识库后提问。' }}</p>
            <p class="file-hint">使用在线模型时，相关原文片段会随问题发送给模型服务。</p>
          </GalleryOpening>
          <article v-for="(m,i) in messages" :key="i">
            <p v-if="m.is_user" class="question">{{ m.content }}</p>
            <template v-else>
              <RunTimeline :run="m" @open="showExecution" />
              <p><template v-for="(part,j) in m.content.split(/(\[E\d+\])/)" :key="j"><button class="cite" v-if="source(m,part)" @click="show(source(m,part),m.content,$event)">{{ part }}</button><template v-else>{{ part }}</template></template></p>
              <button v-if="first(m)" class="source" @click="show(first(m),m.content,$event)">查看原文</button>
            </template>
          </article>
          <p v-if="error" role="alert">{{ error }} <button @click="reload">重新加载</button></p>
          <p v-else-if="busy && !active" role="status">正在加载…</p>
        </div>
      </div>
      <footer class="page">
        <button v-if="paused" class="latest" @click="latest">回到最新 ↓</button>
        <KnowledgePicker v-model="kbId" attachments :disabled="busy" @consent="consent=$event" @ready="kbReady=$event"/>
        <MessageComposer :busy="composerBusy" :active="!!active && !active.closed"
          :show-attachments="kbId==='uploads'"
          :documents="documents" :documents-ready="documentsReady" :attachment-disabled="attachmentDisabled"
          :uploading-name="uploadingName" :document-error="documentError"
          :placeholder="kbId !== 'uploads' ? '根据知识库提问…' : documents.length?'根据文件内容提问…':'请先上传文件'"
          @files="uploadFiles" @remove="removeDocument" @reload="loadDocuments"
          @send="question" @stop="stop"/>
      </footer>
    </main>
    <PaneDivider v-if="selected || selectedRun" side="right" />
    <EvidenceDrawer v-if="selected" :key="selected.item.source_id || selected.item.ref" v-bind="selected" @close="close" />
    <ExecutionDrawer v-else-if="selectedRun" :key="selectedRun" :rid="selectedRun" @close="close" />
  </section>
</template>
<style scoped>
.guide {display:flex;flex:1;min-width:0;color:#372c24;font:16px/1.7 'Microsoft YaHei',sans-serif}
main {display:flex;flex-direction:column;min-width:0;flex:1}
.thread {overflow:auto;flex:1;min-height:0}
.page {width:min(760px,calc(100% - 36px));margin:auto}
article {margin:32px 0;overflow-wrap:anywhere}
p {white-space:pre-wrap}
.question {width:fit-content;max-width:90%;margin-left:auto;background:#f0e2cd;padding:12px 18px;border-radius:10px 10px 2px 10px}
footer {position:relative;flex:none;padding:12px 0 max(22px,env(safe-area-inset-bottom))}
button {background:white;color:var(--cinnabar);border:1px solid #d3bd9c;border-radius:5px;cursor:pointer;font:inherit;padding:8px 14px}
button:hover {background:#f3e6d3}
.cite {font-size:14px;padding:0 5px;margin:0 3px}
.source {font-size:14px;margin-top:14px}
.latest {position:absolute;bottom:100%;left:50%;transform:translateX(-50%);white-space:nowrap}
.empty {padding-top:clamp(24px,7vh,80px)}
article p {margin:0}
.file-hint {font-size:12px;color:#786651;margin:7px 0 0}
.intro-note {font-size:16px;color:#5f4837}
</style>
