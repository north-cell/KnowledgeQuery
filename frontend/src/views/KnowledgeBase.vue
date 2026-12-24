<script setup>
import {computed, onMounted, onUnmounted, ref} from 'vue'
import {ElMessageBox} from 'element-plus'
import {Document, FolderOpened, Plus, Upload, ArrowLeft, Delete} from '@element-plus/icons-vue'
import PalaceMark from '../components/PalaceMark.vue'
import {knowledgeApi} from '../services/api'

const bases = ref([])
const selected = ref('')
const documents = ref([])
const mode = ref('')
const name = ref('')
const creating = ref(false)
const busy = ref(false)
const loading = ref(false)
const error = ref('')
const uploading = ref('')
const fileInput = ref()
const previewing = ref(null)
const chunks = ref([])
const selectedBase = computed(() => bases.value.find(k => k.id === selected.value))
const status = {indexing:'正在入库', ready:'已就绪', failed:'入库失败'}
const descriptions = {
  file_too_large:'文件超过 2 MB', invalid_document:'无法解析文档',
  unsupported_file_type:'不支持此文件类型', no_extractable_text:'文档没有可提取的文字',
  index_failed:'索引构建失败，请检查检索服务后重新上传',
  index_interrupted:'索引构建中断，请重新上传', indexing_active:'该知识库正在入库',
  knowledge_in_use:'此知识库正在被问答使用，请结束问答后重试',
  knowledge_read_only:'公共库仅管理员可维护，且不能删除公共库', document_limit:'知识库已达到文档数量上限',
  knowledge_not_found:'知识库不存在或已删除'
}
function explain(e) {
  const code = e.response?.data?.error?.code || e.response?.data?.detail
  return descriptions[code] || '操作失败，请重试。'
}
async function refresh() {
  const {data} = await knowledgeApi.list()
  bases.value = data.data
  mode.value = data.mode
  if (!bases.value.some(k => k.id === selected.value)) selected.value = bases.value[0]?.id || ''
}
async function loadDocuments() {
  const id = selected.value
  if (!id) { documents.value = []; return }
  const {data} = await knowledgeApi.documents(id)
  if (id === selected.value) documents.value = data
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    await refresh()
    await loadDocuments()
  } catch (e) { error.value = explain(e) }
  finally { loading.value = false }
}
async function select(id) {
  selected.value = id
  documents.value = []
  previewing.value = null
  error.value = ''
  try { await loadDocuments() } catch (e) { error.value = explain(e) }
}
async function createBase() {
  if (!name.value.trim()) return
  busy.value = true
  try {
    const {data} = await knowledgeApi.create(name.value.trim())
    await refresh()
    await select(data.id)
    creating.value = false
    name.value = ''
  } catch (e) { error.value = explain(e) }
  finally { busy.value = false }
}
async function ingest(event) {
  const files = Array.from(event.target.files)
  event.target.value = ''
  if (!files.length || busy.value) return
  const id = selected.value
  busy.value = true
  error.value = ''
  const failures = []
  for (const file of files) {
    uploading.value = file.name
    try {
      const {data} = await knowledgeApi.upload(id, file)
      if (data.status === 'failed') failures.push(file.name + ' · ' + (descriptions[data.error] || '入库失败'))
    } catch (e) { failures.push(file.name + ' · ' + explain(e)) }
  }
  uploading.value = ''
  busy.value = false
  error.value = failures.join('；')
  try { await refresh(); await loadDocuments() } catch (e) { error.value = explain(e) }
}
async function preview(doc) {
  previewing.value = doc
  chunks.value = []
  try {
    const {data} = await knowledgeApi.preview(selected.value, doc.id)
    if (previewing.value?.id === doc.id) chunks.value = data
  } catch (e) { error.value = explain(e); previewing.value = null }
}
async function remove(doc) {
  try {
    await ElMessageBox.confirm('删除后无法再检索该文档，历史引用的原文将移除，已生成的聊天正文仍保留。', '删除文档', {type:'warning'})
  } catch { return }
  busy.value = true
  try {
    await knowledgeApi.remove(selected.value, doc.id)
    if (previewing.value?.id === doc.id) previewing.value = null
    await refresh()
    await loadDocuments()
  } catch (e) { error.value = explain(e) }
  finally { busy.value = false }
}
async function removeBase() {
  const kb = selectedBase.value
  if (!kb || busy.value) return
  try {
    await ElMessageBox.confirm(`确定删除「${kb.name}」及其全部文档吗？文档片段、向量索引和历史引用原文将被移除，已生成的聊天正文仍保留。`, '删除知识库', {
      type:'warning', confirmButtonText:'删除知识库', cancelButtonText:'取消'
    })
  } catch { return }
  busy.value = true
  error.value = ''
  try {
    await knowledgeApi.removeBase(kb.id)
    previewing.value = null
    documents.value = []
    await refresh()
    await loadDocuments()
  } catch (e) { error.value = explain(e) }
  finally { busy.value = false }
}
let poll
onMounted(() => {
  load()
  poll = setInterval(() => {
    if (busy.value || documents.value.some(doc => doc.status === 'indexing')) {
      loadDocuments().catch(() => {})
    }
  }, 1500)
})
onUnmounted(() => clearInterval(poll))
</script>

<template>
  <div class="library">
    <header>
      <router-link class="back" to="/chat"><el-icon><ArrowLeft/></el-icon> 返回问答</router-link>
      <PalaceMark class="seal"/>
      <h1>知识库管理</h1>
      <span class="mode">{{ {lexical:'关键词检索',dense:'向量检索',hybrid:'混合检索'}[mode] || '加载中' }}</span>
    </header>
    <div class="layout">
      <nav>
        <div class="nav-heading"><h2>知识库</h2><el-button :icon="Plus" text :disabled="busy" @click="creating=true">新建</el-button></div>
        <button v-for="kb in bases" :key="kb.id" class="base" :class="{active:kb.id===selected}"
          :disabled="busy" @click="select(kb.id)">
          <el-icon><FolderOpened/></el-icon>
          <span>{{ kb.name }}<small>{{ kb.visibility==='public' ? '公共资料' : '个人资料' }}</small></span>
        </button>
      </nav>
      <main v-loading="loading">
        <p v-if="error" class="error" role="alert">{{error}} <el-button text @click="load">刷新</el-button></p>
        <template v-if="selectedBase">
          <div class="title">
            <div><h2>{{selectedBase.name}}</h2><p>{{documents.length}} 个文档 · 版本 {{selectedBase.active_revision}}</p></div>
            <div v-if="selectedBase.writable" class="base-actions">
              <el-button v-if="selectedBase.visibility==='private'" type="danger" plain :icon="Delete" :disabled="busy" @click="removeBase">删除知识库</el-button>
              <el-button type="primary" :icon="Upload" :disabled="busy" @click="fileInput.click()">上传文档</el-button>
            </div>
            <input ref="fileInput" type="file" accept=".txt,.md,.pdf,.docx" multiple hidden @change="ingest"/>
          </div>
          <p class="hint" v-if="selectedBase.writable">支持 TXT、Markdown、PDF、DOCX，单文件最大 2 MB。上传后自动解析并入库，向量检索启用时自动构建向量索引。同名文件入库成功后更新原文档。</p>
          <p v-else class="hint">公共资料库由管理员维护，可在问答中直接选择使用。</p>
          <p v-if="uploading" class="progress" role="status">正在解析并入库 {{uploading}}…</p>
          <div class="empty" v-if="!documents.length && !uploading">
            <el-icon :size="32"><Document/></el-icon><p>暂无文档</p>
          </div>
          <el-table v-else :data="documents" row-key="id">
            <el-table-column prop="filename" label="文档" min-width="170"/>
            <el-table-column label="片段" prop="chunk_count" width="76"/>
            <el-table-column label="入库状态" min-width="125">
              <template #default="{row}">
                <el-tag :type="row.status==='ready'?'success':row.status==='failed'?'danger':'warning'">{{status[row.status] || row.status}}</el-tag>
                <small v-if="row.error && row.status==='failed'" class="reason">{{descriptions[row.error] || row.error}}</small>
              </template>
            </el-table-column>
            <el-table-column label="向量索引" width="100"><template #default="{row}">{{row.status==='ready'&&row.dense_ready?'已构建':'未构建'}}</template></el-table-column>
            <el-table-column label="操作" width="145">
              <template #default="{row}">
                <el-button link type="primary" :disabled="row.status!=='ready'" @click="preview(row)">预览</el-button>
                <el-button v-if="selectedBase.writable" link type="danger" :disabled="busy||row.status==='indexing'" @click="remove(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </template>
      </main>
    </div>
    <el-dialog v-model="creating" title="新建个人知识库" width="min(90vw,440px)">
      <el-input v-model="name" maxlength="100" placeholder="知识库名称" @keydown.enter="createBase"/>
      <template #footer><el-button @click="creating=false">取消</el-button><el-button type="primary" :disabled="busy||!name.trim()" @click="createBase">创建</el-button></template>
    </el-dialog>
    <el-drawer :model-value="!!previewing" :title="previewing?.filename" size="min(92vw, 560px)" @close="previewing=null">
      <article v-for="chunk in chunks" :key="chunk.id"><h3>{{chunk.title}}</h3><small>{{chunk.locator}}</small><p>{{chunk.text}}</p></article>
    </el-drawer>
  </div>
</template>

<style scoped>
.library {min-height:100dvh;background:#faf6ec;color:#3c2d25}
header {display:flex;align-items:center;gap:14px;padding:20px clamp(20px,5vw,70px);background:#4c2921;color:#fff4df}
.back {color:inherit;display:flex;align-items:center;gap:5px;font-size:14px}
.seal {width:38px;height:38px;margin-left:auto}
h1 {font:600 23px var(--song);letter-spacing:2px}
.mode {font-size:13px;margin-left:auto;color:#e6cdb0}
.layout {display:grid;grid-template-columns:250px minmax(0,1fr);max-width:1300px;margin:32px auto;padding:0 22px;gap:22px}
nav,main {background:#fffdf7;border:1px solid #e3d4be;border-radius:10px;padding:20px}
main {min-width:0;overflow:hidden}
.nav-heading,.title {display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:18px}
.title {flex-wrap:wrap}
.base-actions {display:flex;flex-wrap:wrap;gap:8px}
.base-actions :deep(.el-button) {margin-left:0}
h2 {font:600 20px var(--song)}
.base {display:flex;width:100%;gap:10px;align-items:center;text-align:left;background:none;border:1px solid transparent;border-radius:6px;padding:12px;color:inherit;cursor:pointer;font:inherit}
.base.active {background:#f4e5cf;border-color:#dec0a0;color:var(--cinnabar)}
.base small,.title p,.hint,.reason {display:block;color:#80664b;font-size:12px;margin-top:5px}
.hint {margin:12px 0 20px}
.empty {display:grid;justify-items:center;padding:70px 16px;gap:12px;color:#92785e}
.progress,.error {padding:10px 12px;background:#f4e7d1;margin-bottom:12px;border-radius:5px}
.error {color:#942e25}
article {padding:14px 0;border-bottom:1px solid #e4d7c4;overflow-wrap:anywhere}
article h3 {font:600 16px var(--song)}
article p {white-space:pre-wrap;margin-top:8px}
@media(max-width:720px){.layout {grid-template-columns:minmax(0,1fr);margin:14px auto;padding:0 10px;gap:10px} nav,main {padding:14px}header {padding:14px;gap:8px}h1{font-size:19px}.seal{display:none}}
</style>
