import { reactive, readonly } from 'vue'
import { cleanTextForSpeech, splitSpeechChunks } from '../utils/speechText.js'
import { WebSpeechTtsAdapter } from './tts/webSpeechAdapter.js'

export const speechRates = [1, 1.25, 1.5]
const rateKey = 'tts_rate_v1'

export function createSpeechPlayer(adapter, browser = globalThis) {
  let saved
  try { saved = Number(browser.localStorage.getItem(rateKey)) } catch { /* Storage is optional. */ }
  const state = reactive({message: null, status: 'idle', rate: speechRates.includes(saved) ? saved : 1})
  adapter.setRate(state.rate)
  function reset() {
    state.message = null
    state.status = 'idle'
  }
  function stop() {
    adapter.stop()
    reset()
  }
  return {
    state: readonly(state),
    isSupported: () => adapter.isSupported(),
    play(message, raw, onError) {
      const chunks = splitSpeechChunks(cleanTextForSpeech(raw))
      if (!adapter.isSupported() || !chunks.length) return false
      stop()
      state.message = message
      state.status = 'playing'
      adapter.speak(chunks, {
        onEnd: reset,
        onError: () => { reset(); onError?.() },
      })
      return true
    },
    pause() {
      if (state.status !== 'playing') return
      state.status = 'paused'
      adapter.pause()
    },
    resume() {
      if (state.status !== 'paused') return
      state.status = 'playing'
      adapter.resume()
    },
    stop,
    setRate(rate) {
      if (!speechRates.includes(rate)) return
      state.rate = rate
      adapter.setRate(rate)
      try { browser.localStorage.setItem(rateKey, String(rate)) } catch { /* Storage is optional. */ }
    },
  }
}

export const speechPlayer = createSpeechPlayer(new WebSpeechTtsAdapter())
