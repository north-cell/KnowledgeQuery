<script setup>
import { computed, inject, onMounted, onBeforeUnmount, ref } from 'vue'

const props = defineProps({ side: {type:String, required:true} })
const layout = inject('chat-pane-layout')
const pane = computed(() => layout[props.side])
const direction = computed(() => props.side === 'left' ? 1 : -1)
const label = computed(() => props.side === 'left' ? '调整左侧栏宽度' : '调整右侧栏宽度')
const dragging = ref(false)
let pointerId = null
let startX = 0
let startWidth = 0

onMounted(() => {
  if (props.side === 'right') layout.rightPaneCount.value++
})
onBeforeUnmount(() => {
  if (props.side === 'right') layout.rightPaneCount.value--
  if (dragging.value) finish()
})

function start(event) {
  if (event.button !== 0 || !event.isPrimary) return
  event.preventDefault()
  pointerId = event.pointerId
  startX = event.clientX
  startWidth = pane.value.width.value
  event.currentTarget.focus({preventScroll:true})
  event.currentTarget.setPointerCapture(pointerId)
  dragging.value = true
  layout.resizing.value = true
}

function move(event) {
  if (pointerId !== event.pointerId) return
  layout.setPaneWidth(props.side, startWidth + direction.value * (event.clientX - startX))
}

function finish(event) {
  if (event && pointerId !== event.pointerId) return
  pointerId = null
  dragging.value = false
  layout.resizing.value = false
}

function keydown(event) {
  const {width,min,max} = pane.value
  const step = event.shiftKey ? 50 : 16
  let nextWidth
  switch (event.key) {
    case 'ArrowLeft': nextWidth = width.value - direction.value * step; break
    case 'ArrowRight': nextWidth = width.value + direction.value * step; break
    case 'Home': nextWidth = min; break
    case 'End': nextWidth = max.value; break
    default: return
  }
  event.preventDefault()
  layout.setPaneWidth(props.side, nextWidth)
}
</script>

<template>
  <div class="pane-divider" :class="[side, {dragging}]" role="separator" tabindex="0"
    aria-orientation="vertical" :aria-label="label" :title="label"
    :aria-valuemin="pane.min" :aria-valuemax="pane.max.value" :aria-valuenow="pane.width.value"
    @pointerdown="start" @pointermove="move" @pointerup="finish" @pointercancel="finish"
    @lostpointercapture="finish" @keydown="keydown" />
</template>

<style scoped>
.pane-divider {position:relative;flex:0 0 var(--chat-divider-width,8px);width:var(--chat-divider-width,8px);align-self:stretch;cursor:col-resize;touch-action:none;background:#e6d5bc;z-index:2;outline-offset:-2px}
.pane-divider::after {content:'';position:absolute;top:50%;left:50%;width:2px;height:32px;transform:translate(-50%,-50%);border-radius:3px;background:#b29166}
.pane-divider:hover,.pane-divider:focus-visible,.pane-divider.dragging {background:#c4a378}
.pane-divider:hover::after,.pane-divider.dragging::after {background:#912e25}
@media(max-width:768px){.pane-divider.left {display:none}}
@media(max-width:1000px){.pane-divider.right {display:none}}
</style>
