<script setup>
import { computed } from 'vue'
import 'highlight.js/styles/github.css'
import { renderAnswer } from '../../services/markdownAnswer'

const props = defineProps({text:String, evidence:Array})
const emit = defineEmits(['cite-click'])
const html = computed(() => renderAnswer(props.text, props.evidence))
function cite(event) {
  const button = event.target.closest('button.cite-badge')
  if (button) emit('cite-click', button.dataset.cite, button)
}
</script>

<template>
  <div class="answer" @click="cite" v-html="html"></div>
</template>

<style scoped>
.answer {line-height:1.85;font-size:16px;overflow-wrap:anywhere}
.answer :deep(:is(p,ul,ol,blockquote,pre,table,h1,h2,h3,h4)) {margin:0 0 .75em}
.answer :deep(:is(ol,ul)) {padding-left:1.5em}
.answer :deep(:is(pre,blockquote)) {padding:10px 14px;background:#f5ebda;border-radius:6px}
.answer :deep(:is(pre,table)) {display:block;overflow:auto;max-width:100%}
.answer :deep(:is(td,th)) {border:1px solid #dec49f;padding:4px 10px}
.answer :deep(a) {color:var(--cinnabar)}
.answer :deep(.cite-badge) {position:relative;vertical-align:super;min-width:22px;padding:0 5px;margin:0 2px;
  background:#fcf2da;border:1px solid #c8a060;border-radius:6px;color:#942e25;font:600 11px/16px sans-serif;cursor:pointer}
.answer :deep(.cite-badge:is(:hover,:focus-visible)) {color:white;background:#942e25}
@media(max-width:520px) {
  .answer :deep(.cite-badge) {min-width:26px;line-height:20px}
  .answer :deep(.cite-badge::after) {content:'';position:absolute;inset:-5px -2px}
}
</style>
