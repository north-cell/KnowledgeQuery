import test from 'node:test'
import assert from 'node:assert/strict'
import { cleanTextForSpeech, splitSpeechChunks } from '../src/utils/speechText.js'
import { createSpeechPlayer } from '../src/services/speechPlayer.js'
import { selectChineseVoice, WebSpeechTtsAdapter } from '../src/services/tts/webSpeechAdapter.js'
import { createVoiceInput, recordingMime, selectVoiceMode } from '../src/services/voiceInput.js'

test('museum answer cleanup preserves headings and readable text without Markdown or citations', () => {
  const raw = [
    '【AI回答】【基于知识图谱】', '### 画面初步观察', '> **器型**为*方形*，纹饰清晰[1][2]。',
    '- 核对[馆藏登记](https://example.com/a)[E1]', '1. 取其__朝代__、~~旧标签~~和`器类`',
    '---', '| 名称 | 材质 |', '| :--- | ---: |', '| 方鼎 | 青铜 |', '### 馆藏权威核验',
    '结论：[1,2]可信！！ 🎉', 'https://example.com/source', '```cypher\nMATCH (n) RETURN n\n```',
    '[用户已终止回答]',
  ].join('\n')
  assert.equal(cleanTextForSpeech(raw), [
    '画面初步观察。', '器型为方形，纹饰清晰。', '核对馆藏登记。', '取其朝代、旧标签和器类。',
    '名称，材质', '方鼎，青铜', '馆藏权威核验。', '结论：可信！',
  ].join('\n'))
})

test('empty or decorative lines and unfinished code fences are silent', () => {
  for (const text of [null, '', '--- \n> 🌿 1️⃣ 🇨🇳', '[1, 2] [E3]', '```python\nincomplete = True']) {
    assert.equal(cleanTextForSpeech(text), '')
  }
  assert.equal(cleanTextForSpeech('## 第一节！\n   中文   2026'), '第一节！\n中文 2026')
})

test('chunks preserve terminal punctuation and split by sentence, clause, and code point', () => {
  assert.deepEqual(splitSpeechChunks('甲。乙！丙？丁；\n戊'), ['甲。', '乙！', '丙？', '丁；', '戊'])
  const long = `${'甲'.repeat(70)}，${'乙'.repeat(55)}、${'𠮷'.repeat(245)}。`
  const chunks = splitSpeechChunks(long)
  assert.deepEqual(chunks.map(chunk => Array.from(chunk).length), [71, 56, 120, 120, 6])
  assert.equal(chunks.join(''), long)
  assert.deepEqual(splitSpeechChunks('。！？；\n  '), [])
  assert.deepEqual(splitSpeechChunks('字字字', 0), ['字字字'])
})

test('selects a mainland Chinese natural voice before other available Chinese voices', () => {
  const hk = {name: '香港', lang: 'zh-HK'}
  const mainland = {name: 'Chinese', lang: 'zh_CN'}
  const preferred = {name: 'Microsoft Xiaoxiao Online', lang: 'zh-CN'}
  const en = {name: 'English', lang: 'en-US'}
  assert.equal(selectChineseVoice([en, hk, mainland, preferred]), preferred)
  assert.equal(selectChineseVoice([en, hk, mainland]), mainland)
  assert.equal(selectChineseVoice([en, hk]), hk)
  assert.equal(selectChineseVoice([en]), null)
})

test('pausing cancels the current sentence, resuming and changing rate replay it, and new playback replaces it', () => {
  const spoken = []
  let cancels = 0
  let voices = []
  let refresh
  const storage = new Map([['tts_rate_v1', '1.25']])
  const browser = {
    SpeechSynthesisUtterance: class { constructor(text) { this.text = text } },
    speechSynthesis: {
      speak: utterance => spoken.push(utterance),
      cancel: () => { cancels++ },
      getVoices: () => voices,
      addEventListener: (_, callback) => { refresh = callback },
    },
    localStorage: {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value)},
  }
  const player = createSpeechPlayer(new WebSpeechTtsAdapter(browser), browser)
  assert.equal(player.state.rate, 1.25)
  const long = '第二句'.repeat(100)
  assert(player.play('first', '第一句。' + long))
  assert.equal(spoken[0].text, '第一句。')
  assert.equal(spoken[0].lang, 'zh-CN')
  assert.equal(spoken[0].voice, null)
  spoken[0].onend()
  assert.equal(spoken[1].text.length, 120)
  player.pause()
  assert.equal(player.state.status, 'paused')
  assert.equal(cancels, 1)
  spoken[1].onerror()
  assert.equal(player.state.message, 'first')
  voices = [{lang: 'zh-CN', name: 'Google 普通话'}]
  refresh()
  player.resume()
  assert.equal(spoken[2].text, spoken[1].text)
  assert.equal(spoken[2].voice, voices[0])
  player.setRate(1.5)
  assert.equal(spoken[3].rate, 1.5)
  assert.equal(storage.get('tts_rate_v1'), '1.5')
  spoken[3].onend()
  spoken[4].onend()
  spoken[5].onend()
  assert.equal(player.state.status, 'idle')
  assert.equal(spoken.slice(3).map(it => it.text).join(''), long)
  player.play('old', '前一条。')
  player.play('new', '下一条。')
  assert.equal(player.state.message, 'new')
  spoken.at(-2).onend()
  assert.equal(player.state.message, 'new')
  spoken.at(-1).onend()
  assert.equal(player.state.status, 'idle')
})

test('browser mode prioritizes configured recording, supports native fallback, and explains unsupported or insecure contexts', () => {
  const browser = {
    isSecureContext: true, SpeechRecognition: class {},
    MediaRecorder: class { static isTypeSupported(type) { return type === 'audio/mp4' } },
    navigator: {mediaDevices: {getUserMedia() {}}},
  }
  assert.deepEqual(selectVoiceMode(true, browser), {mode: 'backend'})
  assert.deepEqual(selectVoiceMode(false, browser), {mode: 'native'})
  assert.deepEqual(selectVoiceMode(true, {...browser, MediaRecorder: undefined}), {mode: 'native'})
  assert.match(selectVoiceMode(false, {isSecureContext:true}).reason, /不支持/)
  assert.match(selectVoiceMode(true, {...browser, isSecureContext:false}).reason, /HTTPS/)
  assert.equal(recordingMime(browser.MediaRecorder), 'audio/mp4')
})

function voiceHarness(browser, transcribe = async () => '器物名称') {
  const states = []
  const errors = []
  const texts = []
  const actions = []
  const voice = createVoiceInput({
    browser, transcribe,
    beforeStart: () => actions.push('stop-speech'),
    onState: state => states.push(state),
    onError: message => errors.push(message),
    onText: text => texts.push(text),
  })
  return {voice, states, errors, texts, actions}
}

function fakeRecorder(size = 2048) {
  const track = {stops: 0, stop() { this.stops++ }}
  const stream = {getTracks: () => [track]}
  class MediaRecorder {
    static isTypeSupported(type) { return type === 'audio/webm;codecs=opus' }
    constructor(_, options) { this.mimeType = options.mimeType }
    start() { this.state = 'recording' }
    stop() {
      this.state = 'inactive'
      this.ondataavailable?.({data: new Blob([new Uint8Array(size)])})
      this.onstop?.()
    }
  }
  const browser = {
    isSecureContext: true, MediaRecorder, navigator: {mediaDevices: {getUserMedia: async () => stream}},
  }
  return {browser, stream, track}
}

test('short and tiny recordings release the microphone without uploading', async t => {
  t.mock.timers.enable({apis: ['Date'], now: 0})
  for (const [size, duration] of [[2048, 799], [1023, 900]]) {
    const {browser, track} = fakeRecorder(size)
    const {voice, states, errors, texts} = voiceHarness(browser, () => assert.fail('unexpected upload'))
    await voice.start(true)
    t.mock.timers.tick(duration)
    voice.finish()
    assert.equal(track.stops, 1)
    assert.equal(states.at(-1).phase, 'idle')
    assert.equal(texts.length, 0)
    assert.match(errors[0], /时间太短/)
  }
})

test('backend recorder counts down at 50 seconds, stops automatically at 60 and uploads after releasing hardware', async t => {
  t.mock.timers.enable({apis: ['Date', 'setInterval', 'setTimeout'], now: 0})
  const {browser, track} = fakeRecorder()
  const {voice, states, texts, actions} = voiceHarness(browser, async (blob, filename, signal) => {
    assert.equal(track.stops, 1)
    assert.equal(blob.size, 2048)
    assert.equal(filename, 'recording.webm')
    assert.equal(signal.aborted, false)
    return '器物名称'
  })
  await voice.start(true)
  assert.deepEqual(actions, ['stop-speech'])
  t.mock.timers.tick(50_000)
  assert.equal(states.at(-1).seconds, 50)
  t.mock.timers.tick(10_000)
  await Promise.resolve()
  assert.deepEqual(texts, ['器物名称'])
  assert.equal(states.at(-1).phase, 'idle')
})

test('cancel releases a microphone stream authorized after leaving', async () => {
  const {browser, stream, track} = fakeRecorder()
  let allowMic
  browser.navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { allowMic = resolve })
  const {voice, states, texts} = voiceHarness(browser)
  const start = voice.start(true)
  voice.cancel()
  allowMic(stream)
  await start
  assert.equal(track.stops, 1)
  assert.equal(states.at(-1).phase, 'idle')
  assert.deepEqual(texts, [])
})

test('cancel during backend transcription aborts the request and ignores late text', async t => {
  t.mock.timers.enable({apis: ['Date'], now: 0})
  const {browser, track} = fakeRecorder()
  let receivedSignal
  let respond
  const {voice, states, texts} = voiceHarness(browser, (_, __, signal) => {
    receivedSignal = signal
    return new Promise(resolve => { respond = resolve })
  })
  await voice.start(true)
  t.mock.timers.tick(1000)
  voice.finish()
  assert.equal(states.at(-1).phase, 'transcribing')
  voice.cancel()
  assert(receivedSignal.aborted)
  assert.equal(track.stops, 1)
  respond('晚到的结果')
  await Promise.resolve()
  assert.equal(states.at(-1).phase, 'idle')
  assert.deepEqual(texts, [])
})

test('native recognition previews Chinese speech, fills results, and recovers from network errors', async () => {
  let recognition
  const browser = {
    isSecureContext: true,
    webkitSpeechRecognition: class {
      constructor() { recognition = this }
      start() {}
      stop() { this.onend() }
      abort() {}
    },
  }
  const {voice, states, texts, errors} = voiceHarness(browser)
  await voice.start(false)
  assert.equal(recognition.lang, 'zh-CN')
  assert.equal(recognition.interimResults, true)
  assert.equal(recognition.continuous, false)
  recognition.onresult({results: [[{transcript:'青花瓷'}]]})
  assert.equal(states.at(-1).preview, '青花瓷')
  voice.finish()
  assert.deepEqual(texts, ['青花瓷'])
  await voice.start(false)
  recognition.onerror({error:'network'})
  assert.match(errors[0], /国内 Chrome/)
  assert.equal(states.at(-1).phase, 'idle')
})
