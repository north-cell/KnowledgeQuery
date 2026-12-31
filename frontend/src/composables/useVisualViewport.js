import { onMounted, onUnmounted, ref } from 'vue'

export function useVisualViewport(narrow) {
  const viewport = window.visualViewport
  const styles = ref({})
  const keyboardOpen = ref(false)
  let baseline = window.innerHeight
  let width = window.innerWidth

  function measure() {
    if (!narrow.matches || !viewport || viewport.scale !== 1) {
      styles.value = {}
      keyboardOpen.value = false
      return
    }
    const height = Math.round(viewport.height)
    if (window.innerWidth !== width) {
      width = window.innerWidth
      baseline = window.innerHeight
    }
    const field = document.activeElement
    const focused = field?.matches('textarea, input:not([type="checkbox"]):not([type="file"]), [contenteditable="true"]')
    if (!focused && !keyboardOpen.value) baseline = window.innerHeight
    keyboardOpen.value = (focused || keyboardOpen.value) &&
      Math.max(window.innerHeight, baseline) - height > 100
    styles.value = {
      '--app-height': `${height}px`,
      '--app-offset-top': `${Math.max(0, Math.round(viewport.offsetTop))}px`,
    }
  }

  onMounted(() => {
    measure()
    viewport?.addEventListener('resize', measure)
    viewport?.addEventListener('scroll', measure)
    window.addEventListener('resize', measure)
  })
  onUnmounted(() => {
    viewport?.removeEventListener('resize', measure)
    viewport?.removeEventListener('scroll', measure)
    window.removeEventListener('resize', measure)
  })
  return {styles, keyboardOpen}
}
