<script setup>
import {matchesSentence} from '../../services/citationMatch'
import {onMounted, onUnmounted, ref} from 'vue'
import {trusted} from '../../services/stream'
import {useSingleFingerSwipe} from '../../composables/useSingleFingerSwipe'
const props = defineProps({item:Object, answer:String})
const emit = defineEmits(['close'])
const close = ref()
const swipe = useSingleFingerSwipe((x, y) => {
  if (matchMedia('(max-width:1000px)').matches && y >= 80 && y > Math.abs(x)) emit('close')
})
function escape(e) { if (e.key === 'Escape') emit('close') }
onMounted(() => {
  close.value.focus({preventScroll:true})
  window.addEventListener('keydown',escape)
})
onUnmounted(() => window.removeEventListener('keydown',escape))
const matches = sentence => matchesSentence(sentence, props.answer)
</script>
<template>
  <aside aria-label="资料原文">
    <header @touchstart.passive="swipe.start" @touchend.passive="swipe.end" @touchcancel.passive="swipe.cancel">
      <div class="drawer-handle" aria-hidden="true"></div>
      资料原文<button ref="close" class="close" aria-label="关闭原文" @click="emit('close')">×</button>
    </header>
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
header {position:relative;flex:none;color:var(--cinnabar);font:600 19px var(--song);background:#fffaf0;border-bottom:1px solid #decaab;padding:calc(12px + env(safe-area-inset-top)) 14px 10px 24px;display:flex;align-items:center;justify-content:space-between;gap:12px}
.drawer-handle {display:none}
.drawer-scroll {flex:1 1 auto;min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;padding:20px 24px max(24px,env(safe-area-inset-bottom))}
.close {display:grid;place-items:center;width:44px;height:44px;padding:0;font-size:24px;border:0;background:none;cursor:pointer;color:inherit}
small {color:#786143}
h2 {margin:12px 0;font:600 22px/1.6 var(--song)}
blockquote {padding-left:14px;border-left:2px solid #bd9353;line-height:2;margin:18px 0 24px}
mark {background:#f7e7ba;color:inherit}
a {display:block;color:var(--cinnabar);margin-top:12px}
@media(max-width:1000px){
  aside {position:fixed;inset:auto 0 0;width:100%;height:78dvh;max-height:78dvh;border-radius:20px 20px 0 0;box-shadow:0 -8px 40px #16201f26;z-index:1100}
  header {padding-top:17px;touch-action:pan-x}
  .drawer-handle {display:block;position:absolute;top:8px;left:50%;translate:-50% 0;width:38px;height:4px;border-radius:4px;background:#b38748}
  a {display:flex;align-items:center;min-height:44px}
}
</style>
