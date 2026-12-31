export function useSingleFingerSwipe(onSwipe) {
  let origin
  function start(event) {
    origin = event.touches.length === 1 ? event.touches[0] : null
  }
  function cancel() {
    origin = null
  }
  function end(event) {
    const touch = origin && Array.from(event.changedTouches).find(t => t.identifier === origin.identifier)
    if (touch && event.touches.length === 0) onSwipe(touch.clientX - origin.clientX, touch.clientY - origin.clientY)
    cancel()
  }
  return {start, end, cancel}
}
