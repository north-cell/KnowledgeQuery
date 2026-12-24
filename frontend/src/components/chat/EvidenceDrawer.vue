<script setup>
import {onMounted, onUnmounted, ref} from 'vue'
import {trusted} from '../../services/stream'
const props = defineProps({item:Object, answer:String})
const emit = defineEmits(['close'])
const close = ref()
function escape(e) { if (e.key === 'Escape') emit('close') }
onMounted(() => {
  close.value.focus()
  window.addEventListener('keydown',escape)
})
onUnmounted(() => window.removeEventListener('keydown',escape))
function matches(sentence) {
  return sentence.length > 3 && (props.answer.includes(sentence) ||
    sentence.match(/\d+(?:\.\d+)?/g)?.some(n => props.answer.includes(n)))
}
</script>
<template>
  <aside aria-label="资料原文">
    <header>资料原文<button ref="close" aria-label="关闭原文" @click="emit('close')">×</button></header>
    <div class="drawer-scroll">
      <small>{{ item.ref }}　/　{{ item.locator }}</small>
      <h2>{{ item.title }}</h2>
      <blockquote><template v-for="(line,i) in item.excerpt.split(/(?<=[。！？])/)" :key="i"><mark v-if="matches(line)">{{ line }}</mark><template v-else>{{ line }}</template></template></blockquote>
      <small v-if="item.checked_at">资料核对日　{{ item.checked_at }}</small>
      <a v-for="(url,i) in item.urls?.filter(trusted)" :key="url" :href="url" target="_blank" rel="noopener noreferrer">资料来源 {{ i+1 }} ↗</a>
    </div>
  </aside>
</template>
<style scoped>
aside {display:flex;flex-direction:column;width:var(--chat-right-width,440px);flex:0 0 var(--chat-right-width,440px);min-width:0;min-height:0;max-width:100%;background:#fffaf0;overflow:hidden;border-left:1px solid #d7bd9a;overflow-wrap:anywhere}
header {flex:none;color:var(--cinnabar);font:600 19px var(--song);background:#fffaf0;border-bottom:1px solid #decaab;padding:20px 24px 12px;display:flex;align-items:center;justify-content:space-between;gap:12px}
.drawer-scroll {flex:1 1 auto;min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;padding:20px 24px 24px}
button {font-size:24px;border:0;background:none;cursor:pointer;color:inherit}
small {color:#786143}
h2 {margin:12px 0;font:600 22px/1.6 var(--song)}
blockquote {padding-left:14px;border-left:2px solid #bd9353;line-height:2;margin:18px 0 24px}
mark {background:#f7e7ba;color:inherit}
a {display:block;color:var(--cinnabar);margin-top:12px}
@media(max-width:1000px){
  aside {position:fixed;inset:auto 0 0;width:100%;max-height:64dvh;border-radius:20px 20px 0 0;box-shadow:0 -8px 40px #16201f26;z-index:1100}
}
</style>
