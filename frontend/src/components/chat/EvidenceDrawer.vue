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
    <small>{{ item.ref }}　/　{{ item.locator }}</small>
    <h2>{{ item.title }}</h2>
    <blockquote><template v-for="(line,i) in item.excerpt.split(/(?<=[。！？])/)" :key="i"><mark v-if="matches(line)">{{ line }}</mark><template v-else>{{ line }}</template></template></blockquote>
    <small v-if="item.checked_at">资料核对日　{{ item.checked_at }}</small>
    <a v-for="(url,i) in item.urls?.filter(trusted)" :key="url" :href="url" target="_blank" rel="noopener noreferrer">中国国家博物馆 · 来源 {{ i+1 }} ↗</a>
  </aside>
</template>
<style scoped>
aside {width:360px;background:#fffaf0;overflow:auto;padding:24px;border-left:1px solid #d7bd9a;overflow-wrap:anywhere}
header {color:var(--cinnabar);font:600 19px var(--song);border-bottom:1px solid #decaab;padding-bottom:12px;display:flex;align-items:center;justify-content:space-between;margin-bottom:32px}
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
