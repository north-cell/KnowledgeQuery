<script setup>
import {ref, watch, onBeforeUnmount} from 'vue'
import {ElMessage} from 'element-plus'
import {compressImage, canSend} from '../../utils/imageCompress'
import {visionErrors} from '../../services/stages'
import {isGuest, guestQuota} from '../../stores/auth'
import {Position, CircleClose, Camera} from '@element-plus/icons-vue'
import {sourceLabels} from '../../services/routing'

const props = defineProps({source:String, smart:Boolean, retry:Boolean, welcome:Boolean, loading:Boolean, bases:Array, fetching:Boolean})
const emit = defineEmits(['send','stop','select','preview'])
const text = defineModel({type:String, required:true})
const library = defineModel('library')
const consent = defineModel('consent')
const input = ref()
const photo = defineModel('photo')
const picker = ref()
const camera = ref()
const menu = ref()
const preview = ref('')
const compressing = ref(false)
const dragging = ref(false)
let disposed = false
watch(photo, (blob, _, cleanup) => {
  if (!blob) return
  const url = URL.createObjectURL(blob)
  preview.value = url
  cleanup(() => URL.revokeObjectURL(url))
}, {immediate:true})
onBeforeUnmount(() => { disposed = true })
function available() {
  if (!props.smart || props.loading || compressing.value) return false
  if (guestQuota.value.vision_enabled !== false) return true
  ElMessage.warning(visionErrors.vision_unconfigured)
  return false
}
function choosePhoto() {
  if (!available()) return
  if (matchMedia('(max-width:768px), (pointer:coarse)').matches || navigator.maxTouchPoints) menu.value.showModal()
  else picker.value.click()
}
async function selectFile(file) {
  if (!file || !available()) return
  compressing.value = true
  try {
    const blob = await compressImage(file)
    if (!disposed) photo.value = blob
  } catch (error) {
    if (!disposed) ElMessage.warning(error.message)
  } finally {
    compressing.value = false
  }
}
function change(event) {
  selectFile(event.target.files[0])
  event.target.value = ''
}
function paste(event) {
  if (!props.smart) return
  const image = Array.from(event.clipboardData?.files ?? []).find(file => file.type.startsWith('image/'))
  if (image) {
    event.preventDefault()
    selectFile(image)
  }
}
function drop(event) {
  dragging.value = false
  if (props.smart) selectFile(event.dataTransfer?.files[0])
}
defineExpose({focus:()=>input.value?.focus(), choosePhoto})
function enter(event) {
  if (!event.isComposing) {
    event.preventDefault()
    if (canSend(text.value, photo.value, compressing.value)) emit('send')
  }
}
</script>

<template>
  <section class="composer" :class="{smart, first:welcome}" @paste="paste" @drop.prevent="drop"
    @dragover.prevent="dragging = smart && !loading && !compressing && $event.dataTransfer.types.includes('Files')"
    @dragleave="!$event.currentTarget.contains($event.relatedTarget) && (dragging=false)">
    <div v-if="dragging" class="drop-zone">松开即可上传文物照片</div>
    <div class="private-bar" v-if="smart && source === 'personal_kb'">
      <select aria-label="个人知识库" v-model="library" :disabled="loading || fetching" @change="consent=false">
        <option value="" disabled>{{ fetching ? '正在读取…' : bases.length ? '请选择个人知识库' : '暂无个人知识库' }}</option>
        <option v-for="kb in bases" :key="kb.id" :value="kb.id">{{kb.name}}</option>
      </select>
      <router-link to="/knowledgebase">管理知识库</router-link>
      <label><input type="checkbox" :disabled="loading || !library" v-model="consent">同意将问题和相关原文片段发送给在线模型服务</label>
    </div>
    <div v-if="smart && photo" class="photo-strip">
      <button aria-label="预览照片" @click="emit('preview',preview)"><img :src="preview" alt="待发照片"></button>
      <div>已选文物照片 · {{Math.ceil(photo.size / 1024)}} KB
        <small v-if="isGuest" :class="{empty:guestQuota.vision_remaining===0}">
          今日还可识图 {{guestQuota.vision_remaining ?? '…'}}/{{guestQuota.vision_limit}} 次
        </small>
      </div>
      <button v-if="retry" class="retry" :disabled="loading || compressing" @click="emit('send')">重试</button>
      <button class="remove" aria-label="移除照片" @click="photo=null">×</button>
    </div>
    <el-input v-model="text" ref="input"
      :placeholder="photo ? '可补充问题（如：这是什么朝代的？），留空将自动识别并核验馆藏' : '想了解哪件藏品，或哪段历史？'" :disabled="loading"
      type="textarea" resize="none" :rows="welcome && !smart ? 3 : 2" @keydown.enter.exact="enter"/>
    <div class="toolbar">
      <div v-if="smart" class="sources" role="group" aria-label="数据源">
        <button v-for="(label,key) in sourceLabels" :key="key" :disabled="loading"
          :aria-pressed="source === key" @click="emit('select',key)">{{label}}</button>
      </div>
      <template v-if="smart">
        <button class="camera" aria-label="拍照/传图识文物" :disabled="loading || compressing" @click="choosePhoto"
          :title="guestQuota.vision_enabled===false ? visionErrors.vision_unconfigured : '拍照/传图识文物'">
          <span v-if="compressing">…</span><el-icon v-else><Camera/></el-icon>
        </button>
        <input hidden ref="picker" type="file" accept="image/jpeg,image/png,image/webp" @change="change">
        <input hidden ref="camera" type="file" accept="image/*" capture="environment" @change="change">
        <Teleport to="body">
          <dialog ref="menu" class="photo-menu" aria-label="选择照片来源" @click.self="menu.close()">
            <button @click="menu.close(); camera.click()">现场拍照识物</button>
            <button @click="menu.close(); picker.click()">从手机相册选择</button>
            <button @click="menu.close()">取消</button>
          </dialog>
        </Teleport>
      </template>
      <button class="submit" v-if="loading" aria-label="终止回答" title="终止回答" @click="emit('stop')">
        <span>终止回答</span><el-icon><CircleClose/></el-icon>
      </button>
      <button class="submit" v-else :disabled="!canSend(text,photo,compressing)" aria-label="发送" title="发送" @click="emit('send')">
        <span>{{welcome ? '开始提问' : '发送'}}</span><el-icon><Position/></el-icon>
      </button>
    </div>
  </section>
</template>

<style scoped>
.composer {position:relative;display:flex;flex-direction:column;gap:10px;container-type:inline-size;border:1px solid #d6bd97;background:#fffdf8;border-radius:10px;padding:15px 16px;box-shadow:0 8px 28px #713c140a}
.camera {display:grid;place-items:center;flex:none;width:32px;height:32px;font-size:19px;padding:0;border:1px solid #b38748;border-radius:6px;color:#8f472c}
.camera:hover {background:#f5ebd4}
.camera:disabled {opacity:.5}
.photo-menu {margin:auto;width:min(320px,90vw);padding:8px;border:1px solid #c8a060;border-radius:12px;background:#faf6ec}
.photo-menu::backdrop {background:#2e1c1470}
.photo-menu button {display:block;width:100%;height:50px;background:transparent;border:none;color:#942e25;font-size:16px}
.photo-menu button+button {border-top:1px solid #dcc6a7}
.photo-strip {display:flex;align-items:center;gap:10px;padding:8px;height:60px;background:#f5ebd4;color:#704c31;font-size:13px;border-radius:7px}
.photo-strip button {border:0;padding:0;background:none}
.photo-strip img {display:block;width:44px;height:44px;object-fit:cover;border-radius:5px;cursor:zoom-in}
.photo-strip small {display:block;width:fit-content;border-radius:12px;background:#fff9ec;color:#416652;padding:2px 8px;margin-top:3px}
.photo-strip .empty,.photo-strip .remove {color:#942e25}
.photo-strip .retry {margin-left:auto;border:1px solid #c8a060;border-radius:6px;color:#942e25;padding:6px 10px}
.photo-strip .remove {margin-left:auto;width:44px;height:44px;font-size:22px}
.drop-zone {pointer-events:none;position:absolute;inset:4px;z-index:5;display:grid;place-items:center;border:2px dashed #942e25;box-shadow:0 0 0 2px #c8a060;background:#faf6ecf5;color:#942e25;border-radius:8px}
.composer:focus-within {border-color:#a65c43}
.composer:not(.smart,.first) {flex-direction:row;align-items:end}
:deep(.el-textarea__inner) {box-shadow:none;padding:0;background:transparent;color:#352d24;font-family:inherit;font-size:16px;line-height:1.7}
.toolbar,.sources,.submit,.private-bar,.private-bar label {display:flex;align-items:center;gap:6px}
.toolbar {justify-content:flex-end}
.sources {margin-right:auto;flex-wrap:wrap}
button,select {cursor:pointer;border:1px solid #dcc6a7;color:#705538;background:#fffaf0;font-family:inherit;font-size:13px;white-space:nowrap}
.sources button {padding:6px 11px;border-radius:18px}
.sources button[aria-pressed=true],.sources button:hover {background:#f8e8de;border-color:#b46955;color:var(--cinnabar)}
button:disabled {cursor:default}
.submit {flex:none;justify-content:center;background:var(--cinnabar);color:white;border:none;border-radius:6px;height:36px;padding:0 15px;font-size:14px}
.submit:disabled {opacity:.58}
.private-bar {flex-wrap:wrap;border-bottom:1px solid #e7d8be;padding-bottom:9px;font-size:12px;color:#654c34}
.private-bar select {max-width:65%;padding:5px;border-radius:4px}
.private-bar a {color:var(--cinnabar)}
.private-bar label {line-height:1.5}
.private-bar input {accent-color:var(--cinnabar)}
@container (max-width:500px) {
  .smart .submit {width:32px;height:32px;padding:0;font-size:17px}
  .smart .submit span {display:none}
  .sources {gap:4px}
  .sources button {font-size:12px;padding:6px 2px}
  .toolbar {gap:4px}
}
@container (max-width:320px) {
  .sources {display:grid;grid-template-columns:1fr 1fr;flex:1}
  .smart .submit {width:40px;height:40px}
}
@media(max-width:520px) {.composer {padding:10px;gap:5px}}
</style>
