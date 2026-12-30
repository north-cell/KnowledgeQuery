<script setup>
import {ref} from 'vue'
import {Position, CircleClose} from '@element-plus/icons-vue'
import {sourceLabels} from '../../services/routing'

defineProps({source:String, smart:Boolean, welcome:Boolean, loading:Boolean, bases:Array, fetching:Boolean})
const emit = defineEmits(['send','stop','select'])
const text = defineModel({type:String, required:true})
const library = defineModel('library')
const consent = defineModel('consent')
const input = ref()
defineExpose({focus:()=>input.value?.focus()})
function enter(event) {
  if (!event.isComposing) {
    event.preventDefault()
    emit('send')
  }
}
</script>

<template>
  <section class="composer" :class="{smart, first:welcome}">
    <div class="private-bar" v-if="smart && source === 'personal_kb'">
      <select aria-label="个人知识库" v-model="library" :disabled="loading || fetching" @change="consent=false">
        <option value="" disabled>{{ fetching ? '正在读取…' : bases.length ? '请选择个人知识库' : '暂无个人知识库' }}</option>
        <option v-for="kb in bases" :key="kb.id" :value="kb.id">{{kb.name}}</option>
      </select>
      <router-link to="/knowledgebase">管理知识库</router-link>
      <label><input type="checkbox" :disabled="loading || !library" v-model="consent">同意将问题和相关原文片段发送给在线模型服务</label>
    </div>
    <el-input v-model="text" ref="input" placeholder="想了解哪件藏品，或哪段历史？" :disabled="loading"
      type="textarea" resize="none" :rows="welcome && !smart ? 3 : 2" @keydown.enter.exact="enter"/>
    <div class="toolbar">
      <div v-if="smart" class="sources" role="group" aria-label="数据源">
        <button v-for="(label,key) in sourceLabels" :key="key" :disabled="loading"
          :aria-pressed="source === key" @click="emit('select',key)">{{label}}</button>
      </div>
      <button class="submit" v-if="loading" aria-label="终止回答" title="终止回答" @click="emit('stop')">
        <span>终止回答</span><el-icon><CircleClose/></el-icon>
      </button>
      <button class="submit" v-else :disabled="!text.trim()" aria-label="发送" title="发送" @click="emit('send')">
        <span>{{welcome ? '开始提问' : '发送'}}</span><el-icon><Position/></el-icon>
      </button>
    </div>
  </section>
</template>

<style scoped>
.composer {display:flex;flex-direction:column;gap:10px;container-type:inline-size;border:1px solid #d6bd97;background:#fffdf8;border-radius:10px;padding:15px 16px;box-shadow:0 8px 28px #713c140a}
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
  .sources button {font-size:12px;padding:6px 5px}
}
@container (max-width:315px) {
  .sources {display:grid;grid-template-columns:1fr 1fr;flex:1}
  .smart .submit {width:40px;height:40px}
}
@media(max-width:520px) {.composer {padding:10px;gap:5px}}
</style>
