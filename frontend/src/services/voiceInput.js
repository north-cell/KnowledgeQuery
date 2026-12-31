const MAX_SECONDS = 60
const formats = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']
const emptyState = { phase: 'idle', preview: '', seconds: 0 }
const tooShort = '说话时间太短，请再试一次'
const nativeErrors = {
  network: '浏览器语音识别网络不可用（国内 Chrome 可能无法连接），请打字或拍照提问。',
  'not-allowed': '麦克风权限被拒绝，请在浏览器中允许使用麦克风。',
  'service-not-allowed': '浏览器未开放语音识别，请打字或拍照提问。',
  'audio-capture': '无法访问麦克风，请检查设备和浏览器权限。',
  'no-speech': '没有听清您的问题，请再试一次。',
}
const backendErrors = {
  asr_unconfigured: '服务端语音识别未启用，请再试一次以使用浏览器语音识别。',
  asr_timeout: '语音识别超时，请再试一次。',
  asr_rate_limited: '语音识别服务繁忙，请稍后再试。',
  asr_error: '语音识别暂时不可用，请稍后再试或打字提问。',
  guest_asr_quota_exceeded: '今日游客语音识别次数已用完，仍可打字或拍照提问，也可登录后继续使用。',
  invalid_audio: '无法识别这段录音，请再试一次。',
  audio_too_large: '录音文件过大，请缩短后再试。',
}

export function selectVoiceMode(asrEnabled, browser = globalThis) {
  if (!browser.isSecureContext) {
    return {reason: '语音输入需要 HTTPS 或本机地址（localhost），可先打字或拍照提问。'}
  }
  if (asrEnabled && browser.navigator?.mediaDevices?.getUserMedia && browser.MediaRecorder) {
    return {mode: 'backend'}
  }
  if (browser.SpeechRecognition || browser.webkitSpeechRecognition) return {mode: 'native'}
  return {reason: '当前浏览器不支持语音输入，请打字或拍照提问。'}
}

export function recordingMime(Recorder) {
  return formats.find(mime => Recorder.isTypeSupported?.(mime))
}

function recordingName(mime) {
  const type = mime?.split(';')[0]
  const extensions = {'audio/mp4':'m4a', 'audio/ogg':'ogg', 'audio/wav':'wav', 'audio/mpeg':'mp3'}
  return `recording.${extensions[type] ?? 'webm'}`
}

export function createVoiceInput({ onState, onText, onError, beforeStart, transcribe, browser = globalThis }) {
  let active = null
  let state = emptyState

  function update(patch) {
    state = {...state, ...patch}
    onState(state)
  }

  function releaseMic(job) {
    for (const track of job.stream?.getTracks() ?? []) track.stop()
    job.stream = null
  }

  function clearTimers(job) {
    clearInterval(job.clock)
    clearTimeout(job.timeout)
  }

  function cancel() {
    if (!active) return
    const job = active
    active = null
    clearTimers(job)
    job.abort?.abort()
    if (job.recorder) {
      job.recorder.onstop = job.recorder.onerror = job.recorder.ondataavailable = null
      if (job.recorder.state !== 'inactive') {
        try { job.recorder.stop() } catch { /* A disconnected recorder may already be stopping. */ }
      }
    }
    if (job.recognition) {
      job.recognition.onend = job.recognition.onerror = job.recognition.onresult = null
      try { job.recognition.abort() } catch { /* The browser may have ended recognition already. */ }
    }
    releaseMic(job)
    update(emptyState)
  }

  function failed(job, reason) {
    if (job !== active) return
    cancel()
    onError(reason)
  }

  function complete(job, text) {
    if (job !== active) return
    cancel()
    if (text.trim()) onText(text.trim())
    else onError('没有听清您的问题，请再试一次。')
  }

  function beginTimer(job) {
    job.started = Date.now()
    update({phase: 'recording'})
    job.clock = setInterval(() => {
      update({seconds: Math.min(MAX_SECONDS - 1, Math.floor((Date.now() - job.started) / 1000))})
    }, 250)
    job.timeout = setTimeout(finish, MAX_SECONDS * 1000)
  }

  async function upload(job) {
    releaseMic(job)
    if (job !== active) return
    clearTimers(job)
    const mime = job.recorder.mimeType || job.parts[0]?.type
    const blob = new Blob(job.parts, {type: mime})
    job.parts.length = 0
    if ((job.stoppedAt ?? Date.now()) - job.started < 800 || blob.size < 1024) return failed(job, tooShort)
    update({phase: 'transcribing'})
    job.abort = new AbortController()
    try {
      complete(job, await transcribe(blob, recordingName(mime), job.abort.signal))
    } catch (error) {
      const code = error.response?.data?.error?.code
      failed(job, backendErrors[code] ?? '语音识别请求失败，请检查网络后再试。')
    }
  }

  async function startRecording(job) {
    const stream = await browser.navigator.mediaDevices.getUserMedia({audio: true})
    job.stream = stream
    if (job !== active) return releaseMic(job)
    const mime = recordingMime(browser.MediaRecorder)
    const recorder = new browser.MediaRecorder(stream, mime ? {mimeType: mime} : undefined)
    job.recorder = recorder
    job.parts = []
    recorder.ondataavailable = event => {
      if (job === active && event.data.size) job.parts.push(event.data)
    }
    recorder.onerror = () => failed(job, nativeErrors['audio-capture'])
    recorder.onstop = () => upload(job)
    recorder.start()
    beginTimer(job)
  }

  function startNative(job) {
    const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition
    const recognition = new Recognition()
    job.recognition = recognition
    recognition.lang = 'zh-CN'
    recognition.interimResults = true
    recognition.continuous = false
    job.transcript = ''
    recognition.onresult = event => {
      if (job !== active) return
      job.transcript = Array.from(event.results, result => result[0].transcript).join('')
      update({preview: job.transcript})
    }
    recognition.onerror = event => failed(job, nativeErrors[event.error] ?? '语音识别失败，请再试一次。')
    recognition.onend = () => complete(job, job.transcript)
    beginTimer(job)
    recognition.start()
  }

  function finish() {
    const job = active
    if (!job || state.phase !== 'recording') return
    job.stoppedAt = Date.now()
    clearTimers(job)
    update({phase: 'transcribing'})
    try {
      if (job.recorder) {
        if (job.recorder.state !== 'inactive') job.recorder.stop()
        releaseMic(job)
      } else job.recognition.stop()
    } catch {
      failed(job, '无法完成语音识别，请再试一次。')
    }
  }

  return {
    async start(asrEnabled) {
      if (active) return
      const {mode, reason} = selectVoiceMode(asrEnabled, browser)
      if (!mode) return onError(reason)
      beforeStart()
      const job = {}
      active = job
      update({phase: 'requesting'})
      try {
        if (mode === 'backend') await startRecording(job)
        else startNative(job)
      } catch (error) {
        failed(job, error.name === 'NotAllowedError' || error.name === 'SecurityError'
          ? nativeErrors['not-allowed'] : nativeErrors['audio-capture'])
      }
    },
    finish,
    cancel,
  }
}
