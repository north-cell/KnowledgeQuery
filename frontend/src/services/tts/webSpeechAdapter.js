const chineseVoice = /tingting|xiaoxiao|xiaoyi|yunxi|yunjian|sinji|meijia|google 普通话|microsoft/i

export function selectChineseVoice(voices) {
  const mainland = voices.filter(voice => /^zh[-_]cn$/i.test(voice.lang))
  return mainland.find(voice => chineseVoice.test(voice.name)) ?? mainland[0]
    ?? voices.find(voice => /^zh(?:[-_]|$)/i.test(voice.lang)) ?? null
}

/** TtsAdapter contract: isSupported, speak, pause, resume, stop and setRate. */
export class WebSpeechTtsAdapter {
  constructor(browser = globalThis) {
    this.engine = browser.speechSynthesis
    this.Utterance = browser.SpeechSynthesisUtterance
    this.rate = 1
    this.chunks = []
    this.currentChunkIndex = 0
    this.current = null
    this.paused = false
    this.options = {}
    if (this.isSupported()) {
      const refresh = () => { this.voice = selectChineseVoice(this.engine.getVoices()) }
      refresh()
      this.engine.addEventListener?.('voiceschanged', refresh)
    }
  }

  isSupported() {
    return Boolean(this.engine && this.Utterance)
  }

  speak(chunks, options = {}) {
    this.stop()
    if (!this.isSupported() || !chunks.length) return
    this.chunks = chunks
    this.options = options
    this.playChunk()
  }

  playChunk() {
    const utterance = new this.Utterance(this.chunks[this.currentChunkIndex])
    utterance.lang = 'zh-CN'
    utterance.voice = this.voice ?? null
    utterance.rate = this.rate
    this.current = utterance
    utterance.onend = () => {
      if (this.current !== utterance) return
      this.current = null
      this.currentChunkIndex++
      if (this.currentChunkIndex < this.chunks.length) this.playChunk()
      else {
        this.chunks = []
        this.options.onEnd?.()
      }
    }
    utterance.onerror = () => this.fail(utterance)
    try {
      this.engine.speak(utterance)
    } catch {
      this.fail(utterance)
    }
  }

  fail(utterance) {
    if (this.current !== utterance) return
    this.current = null
    this.chunks = []
    this.options.onError?.()
  }

  silence() {
    if (!this.current) return
    this.current = null
    this.engine.cancel()
  }

  pause() {
    if (!this.current) return
    this.paused = true
    this.silence()
  }

  resume() {
    if (!this.paused) return
    this.paused = false
    this.playChunk()
  }

  stop() {
    this.silence()
    this.paused = false
    this.chunks = []
    this.currentChunkIndex = 0
    this.options = {}
  }

  setRate(rate) {
    if (this.rate === rate) return
    this.rate = rate
    if (this.current) {
      this.silence()
      this.playChunk()
    }
  }
}
