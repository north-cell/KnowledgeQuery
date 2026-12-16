<script setup>
import {ref} from 'vue'
const props = defineProps({busy:Boolean, active:Boolean})
const emit = defineEmits(['send','stop'])
const draft = ref('')
const input = ref()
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
    <textarea ref="input" rows="1" v-model="draft" maxlength="300" aria-label="导览问题" placeholder="继续问这件展品…" @keydown.enter.exact="submit" />
    <button v-if="active" type="button" @click="emit('stop')">停止</button>
    <button v-else :disabled="busy || !draft.trim()">发送</button>
  </form>
</template>
<style scoped>
form {display:flex;gap:8px;align-items:center;background:white;border:1px solid #d6bd97;padding:10px;border-radius:10px;box-shadow:0 4px 20px #713c1410}
textarea {flex:1;min-width:0;resize:none;border:none;font:inherit;color:inherit;padding:6px;max-height:8em;field-sizing:content}
button {background:var(--cinnabar);color:white;border:0;padding:10px 20px;border-radius:5px;cursor:pointer;font:inherit}
form:focus-within {border-color:#a65c43}
button:disabled {opacity:.55}
</style>
