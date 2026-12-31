<script setup>
import {ref} from 'vue'
defineProps({title:{type:String,default:'文物照片'}})
defineEmits(['error'])
const dialog = ref()
const src = ref('')
function show(url) {
  src.value = url
  dialog.value.showModal()
}
function close() { dialog.value?.close() }
defineExpose({show, close})
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="lightbox" :aria-label="title" @click.self="close" @close="src=''" @keydown.esc.stop>
      <header>{{title}}<button autofocus aria-label="关闭影像" @click="close">×</button></header>
      <img v-if="src" :src="src" :alt="title" decoding="async" referrerpolicy="no-referrer" @error="close(); $emit('error')">
    </dialog>
  </Teleport>
</template>

<style scoped>
button {background:none;border:0;cursor:pointer}
.lightbox {box-sizing:border-box;background:#15120ff2;padding:env(safe-area-inset-top) 0 env(safe-area-inset-bottom);margin:auto;color:white;border:0;width:100vw;height:100dvh;max-width:none;max-height:none;overflow-wrap:anywhere}
.lightbox[open] {display:flex;flex-direction:column}
.lightbox header {display:flex;align-items:center;justify-content:space-between;padding:10px 18px}
.lightbox button {color:white;min-width:44px;height:44px;font-size:26px}
.lightbox img {flex:1;min-height:0;object-fit:contain;width:100%;padding-bottom:12px}
</style>
