<template>
  <GuideChat v-if="sessionType === 4" :key="currentSessionId" :sid="currentSessionId" :collapsed="sidebarCollapsed"
    @updated="emit('messages-updated')" @new-chat="emit('new-chat')" />
  <div v-else class="main-content" :class="{ 'content-expanded': sidebarCollapsed, 'with-drawer':selectedRun }">
    <PhotoLightbox ref="lightbox"/>
    <header class="mode-title" :class="{collapsed:sidebarCollapsed}">
      <strong class="mode-name">{{ modeNames[sessionType] }}</strong>
      <div class="mode-actions">
        <div v-if="isGuest" class="quota">
          <b>游客试玩 · </b>剩 {{ guestQuota.remaining ?? '…' }}<b>/{{guestQuota.limit}}</b> 次
          <button @click="router.push('/login')">登录</button>
        </div>
        <button v-if="chatMessages.length" type="button" class="new-chat" title="新建对话"
          aria-label="新建对话" @click="emit('new-chat')"><el-icon><Plus/></el-icon></button>
      </div>
    </header>
    <div v-if="sessionType===2 && isGuest" class="collection">
      当前检索：国博公共资料库（923 节馆藏资料）<span>｜登录可上传个人知识库</span>
      <button @click="inviteLogin(router)">登录上传</button>
    </div>
    <KnowledgePicker v-else-if="sessionType===2" :key="currentSessionId" v-model="kbId" :disabled="loading"
      @consent="kbConsent=$event" @ready="kbReady=$event"/>
    <div v-else-if="sessionType===3 && chatMessages.length" class="collection">
      海外藏中国文物 · 大英博物馆、普林斯顿大学艺术博物馆、哈佛艺术博物馆
    </div>
    <div class="chat-content custom-scrollbar" ref="chatContentRef">
      <div v-if="chatMessages.length === 0" class="welcome">
        <GalleryOpening :mode="sessionType" @ask="useExample" @photo="inputRef?.choosePhoto()">
          <ChatComposer welcome ref="inputRef" :key="currentSessionId" v-model:photo="draftPhoto" :retry="retryPhoto" @preview="lightbox.show($event)"
          v-model="userInput" v-model:library="personalId" v-model:consent="kbConsent"
          :smart="sessionType===5" :loading="loading" :source="sourceMode" :bases="bases" :fetching="fetching"
          :voice="voiceState" @voice-start="startVoice" @voice-finish="voiceInput.finish" @voice-cancel="voiceInput.cancel"
          @select="selectSource" @send="sendMessage" @stop="stopGenerating" />
        </GalleryOpening>
      </div>

      <div v-else class="message-list">
        <div v-for="(message, index) in chatMessages" :key="index"
          :class="['message', message.type === 'user' ? 'user-message' : 'ai-message']">
          <!-- AI消息 -->
          <template v-if="message.type !== 'user'">
            <PalaceMark class="assistant-mark"/>
            <div class="message-content ai-content">
              <RunTimeline v-if="message.run_id && pendingStatus(message.status)" :run="message" :mode="sessionType" @open="showExecution" />
              <div v-if="loading && index === chatMessages.length - 1 && message.content === ''"
                class="typing-indicator">
                <span></span>
                <span></span>
                <span></span>
              </div>
              <div class="message-text">
                <div v-if="pendingStatus(message.status) && message.content" class="streaming-indicator">正在整理回答</div>
                <MarkdownAnswer :text="message.content" :evidence="message.evidence ?? message.evidenceSummary"
                  @cite-click="(ref, button) => openDrawer(message, 'evidence', button, ref)" />
                <InlineGraphCard v-if="hasInlineGraph(message,isGuest)" :key="message.run_id"
                  :ref="el => registerCard(message.run_id,el)" :message="message" :guest="isGuest"
                  :asking-disabled="loading" @ask="sendMessage" @return="selectedRun=null" />
                <RunTimeline v-if="message.run_id && !pendingStatus(message.status)" :run="message"
                  :mode="sessionType" @open="showExecution" />
                <div v-if="recommendations(message,sessionType).length" class="recommendations">
                  <p>试试这些馆内收录文物</p>
                  <button v-for="question in recommendations(message,sessionType)" :key="question"
                    :disabled="loading" @click="fillRecommendation(question)">{{question}}</button>
                </div>
                <div v-if="message.content && !pendingStatus(message.status) &&
                  !(loading && index === chatMessages.length - 1)" class="message-actions">
                  <button v-if="canSpeak(message)" type="button" @click="toggleSpeech(message, index)">
                    <el-icon><Headset/></el-icon>{{ speech.message === index
                      ? (speech.status === 'paused' ? '继续' : '暂停') : '听讲解' }}
                  </button>
                  <template v-if="speech.message === index">
                    <button type="button" @click="speechPlayer.stop()">停止</button>
                    <button type="button" :aria-label="`播放倍速 ${rateLabel}，点击切换`" @click="cycleRate">{{rateLabel}}</button>
                  </template>
                  <el-button 
                    class="copy-button" 
                    type="info" 
                    size="small" 
                    @click="copyMessage(message.content)"
                    :icon="Document">
                    复制回答
                  </el-button>
                </div>
              </div>
            </div>
          </template>

          <!-- 用户消息 -->
          <template v-else>
            <div class="message-content user-content">
              <button v-if="message.localImageUrl" class="user-photo" aria-label="放大文物照片" @click="lightbox.show(message.localImageUrl)">
                <img :src="message.localImageUrl" alt="已上传文物照片">
              </button>
              <div v-else-if="message.image" class="photo-note" :class="{skeleton:!message.imageFailed}">
                {{message.imageFailed ? '原图已不可用' : '正在加载照片…'}}
              </div>
              <div v-else-if="message.hasImage" class="photo-note">已上传文物照片 · 游客图片仅本次浏览可见</div>
              <div class="message-text">{{ message.content }}</div>
            </div>
          </template>
        </div>
      </div>
    </div>

    <!-- 输入区域 - 只在有消息时显示 -->
    <div class="chat-input-area" v-if="chatMessages.length > 0">
      <ChatComposer ref="inputRef" :key="currentSessionId" v-model:photo="draftPhoto" :retry="retryPhoto" @preview="lightbox.show($event)"
          v-model="userInput" v-model:library="personalId" v-model:consent="kbConsent"
          :smart="sessionType===5" :loading="loading" :source="sourceMode" :bases="bases" :fetching="fetching"
          :voice="voiceState" @voice-start="startVoice" @voice-finish="voiceInput.finish" @voice-cancel="voiceInput.cancel"
          @select="selectSource" @send="sendMessage" @stop="stopGenerating" />
    </div>
  </div>
  <PaneDivider v-if="sessionType!==4 && selectedRun" side="right" />
  <div v-if="selectedRun && sessionType!==4" class="drawer-mask" @click="closeExecution"></div>
  <ExecutionDrawer v-if="sessionType!==4 && selectedRun" :key="selectedRun.run_id"
    :rid="selectedRun.run_id" :message="selectedRun" :request="drawerRequest" :guest="isGuest"
    :localRun="selectedRun.localRun" :localEvents="selectedRun.localEvents"
    :asking-disabled="loading" @ask="sendMessage" @graph="revealGraph"
    @stop="stopGenerating" @close="closeExecution" />
</template>

<script setup>
import PalaceMark from '../PalaceMark.vue'
import ChatComposer from './ChatComposer.vue'
import PhotoLightbox from './PhotoLightbox.vue'
import {withPhoto} from '../../utils/imageCompress'
import {modeNames, visionErrors} from '../../services/stages'
import {recordStep, restoreUsage, recommendations} from '../../services/routing'
import GalleryOpening from './GalleryOpening.vue'
import GuideChat from './GuideChat.vue'
import KnowledgePicker from './KnowledgePicker.vue'
import RunTimeline from './RunTimeline.vue'
import ExecutionDrawer from './ExecutionDrawer.vue'
import PaneDivider from './PaneDivider.vue'
import { legacy, frames, accept } from '../../services/stream'
import { computed, ref, reactive, nextTick, watch, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { chatApi, agentApi, guestApi, knowledgeApi } from '../../services/api'
import { isGuest, guestQuota, updateQuota, updateAsrQuota, inviteLogin } from '../../stores/auth'
import { newGuestSession, nameGuestSession, questionTitle, saveGuestMessages, recentHistory } from '../../stores/guestSessions'
import { Document, Headset, Plus } from '@element-plus/icons-vue'
import { cleanTextForSpeech } from '../../utils/speechText'
import { speechPlayer, speechRates } from '../../services/speechPlayer'
import { createVoiceInput } from '../../services/voiceInput'

import MarkdownAnswer from './MarkdownAnswer.vue'
import InlineGraphCard from './InlineGraphCard.vue'
import {graphCache, hasInlineGraph} from '../../stores/graphCache'

const props = defineProps({
  currentSessionId: {
    type: [String, Number],
    default: null
  },
  sidebarCollapsed: {
    type: Boolean,
    default: false
  },
  sessionType: {
    type: Number,
    default: 5
  }
})

const emit = defineEmits(['session-created', 'messages-updated', 'refresh-quota', 'new-chat'])

const router = useRouter()
const sourceMode = ref('auto')
const personalId = ref('')
const bases = ref([])
const fetching = ref(false)
let creatingId

async function selectSource(mode) {
  if (mode === 'personal_kb' && isGuest.value) return inviteLogin(router)
  if (mode !== sourceMode.value) kbConsent.value = false
  sourceMode.value = mode
  if (mode !== 'personal_kb' || fetching.value) return
  fetching.value = true
  try {
    const {data} = await knowledgeApi.list()
    bases.value = data.data.filter(kb => kb.visibility === 'private')
    if (!bases.value.some(kb => kb.id === personalId.value)) personalId.value = ''
  } catch {
    bases.value = []
    personalId.value = ''
    if (sourceMode.value === mode) ElMessage.warning('知识库列表加载失败，请重新选择')
  } finally {
    fetching.value = false
  }
}
const loading = ref(false)
const kbId = ref('public')
const kbConsent = ref(false)
const kbReady = ref(isGuest.value)
const userInput = ref('')
const speech = speechPlayer.state
const rateLabel = computed(() => (speech.rate === 1 ? '1.0' : speech.rate) + 'x')
const voiceState = ref({phase: 'idle', preview: '', seconds: 0})
const voiceInput = createVoiceInput({
  onState: state => { voiceState.value = state },
  onText: text => {
    const draft = userInput.value
    userInput.value = draft + (draft && !/\s$/.test(draft) ? '\n' : '') + text
  },
  onError: reason => ElMessage.warning(reason),
  beforeStart: speechPlayer.stop,
  async transcribe(blob, filename, signal) {
    const guest = isGuest.value
    try {
      const result = await (guest ? guestApi : chatApi).transcribeAudio(blob, filename, signal)
      if (guest && !signal.aborted) updateAsrQuota(result)
      return result.text
    } catch (error) {
      if (!signal.aborted) {
        if (guest && error.asrQuota) updateAsrQuota(error.asrQuota)
        if (error.response?.data?.error?.code === 'asr_unconfigured') updateAsrQuota({asr_enabled:false})
      }
      throw error
    }
  },
})
function startVoice() {
  if (!loading.value && props.sessionType !== 4) voiceInput.start(guestQuota.value.asr_enabled)
}
function stopVoice() {
  speechPlayer.stop()
  voiceInput.cancel()
}
function onVisibility() {
  if (document.hidden) stopVoice()
}
onMounted(() => {
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('pagehide', stopVoice)
  window.addEventListener('beforeunload', stopVoice)
})
function canSpeak(message) {
  return Boolean(cleanTextForSpeech(message.content))
}
function toggleSpeech(message, index) {
  if (speech.message === index) {
    if (speech.status === 'paused') speechPlayer.resume()
    else speechPlayer.pause()
    return
  }
  if (!speechPlayer.isSupported()) return ElMessage.warning('当前浏览器不支持讲解播报。')
  voiceInput.cancel()
  speechPlayer.play(index, message.content, () => ElMessage.warning('无法播放讲解，请检查设备的语音设置。'))
}
function cycleRate() {
  speechPlayer.setRate(speechRates[(speechRates.indexOf(speech.rate) + 1) % speechRates.length])
}
const chatContentRef = ref(null)
const inputRef = ref(null)
const chatMessages = reactive([])
const draftPhoto = ref(null)
const retryPhoto = ref(false)
watch(draftPhoto, photo => { if (!photo) retryPhoto.value = false }, {flush:'sync'})
const lightbox = ref()
const photoCache = new Map()
const localPhotos = new Set()
function photoUrl(blob) {
  const url = URL.createObjectURL(blob)
  localPhotos.add(url)
  return url
}
function clearPhotos() {
  lightbox.value?.close()
  draftPhoto.value = null
  photoCache.clear()
  for (const url of localPhotos) URL.revokeObjectURL(url)
  localPhotos.clear()
}
async function loadPhoto(message) {
  const id = message.image.id
  if (!photoCache.has(id)) {
    const pending = chatApi.fetchImageBlob(id).then(blob => {
      if (photoCache.get(id) === pending) return photoUrl(blob)
    })
    photoCache.set(id, pending)
  }
  const request = photoCache.get(id)
  try {
    message.localImageUrl = await request
  } catch {
    if (photoCache.get(id) === request) message.imageFailed = true
  }
}
// 添加 abortController 用于终止请求
const abortController = ref(null)
const selectedRun = ref(null)
const cards = new Map()
function registerCard(id, el) {
  if (el) cards.set(id, el)
  else cards.delete(id)
}
function revealGraph(node) {
  const card = cards.get(selectedRun.value?.run_id)
  if (!card) return
  selectedRun.value = null
  nextTick(() => card.reveal(node))
}
function receiveGraph(message, graph) {
  if (!graph) return
  const first = !message.localGraph?.result?.nodes?.length
  message.localGraph = graphCache.seedGraph(message.run_id, graph)
  if (first && graph.result?.nodes?.length) {
    graphCache.expand(message.run_id)
    nextTick(scrollToBottom)
  }
}
let executionTrigger, citationContainer
const pendingStatus = status => ['queued','running'].includes(status)
const drawerRequest = ref({})
function showExecution(rid, event, tab = 'trace') {
  const message = chatMessages.find(m => m.type === 'system' && m.run_id === rid)
  if (message) openDrawer(message, tab, event.currentTarget)
}
function openDrawer(message, initialTab, trigger, highlightRef) {
  executionTrigger = trigger
  citationContainer = trigger?.closest('.answer')
  drawerRequest.value = {initialTab, highlightRef}
  selectedRun.value = message
}
function closeExecution() {
  selectedRun.value = null
  nextTick(() => {
    const target = executionTrigger?.isConnected ? executionTrigger :
      citationContainer?.querySelector('[data-cite="' + drawerRequest.value.highlightRef + '"]')
    target?.focus({preventScroll:true})
  })
}
watch(()=>props.currentSessionId,(sid)=>{
  if (sid === creatingId) return
  stopVoice()
  clearPhotos()
  graphCache.clearCache()
  sourceMode.value = 'auto'
  personalId.value = ''
  kbId.value = 'public'
  kbConsent.value = false
  selectedRun.value = null
  abortController.value?.abort()
  abortController.value = null
  loading.value = false
},{flush:'sync'})
onUnmounted(() => {
  stopVoice()
  document.removeEventListener('visibilitychange', onVisibility)
  window.removeEventListener('pagehide', stopVoice)
  window.removeEventListener('beforeunload', stopVoice)
  clearPhotos()
  graphCache.clearCache()
  if (abortController.value && chatMessages.at(-1)?.localEvents) stopGenerating()
  else abortController.value?.abort()
})


// 使用示例问题
const useExample = (question) => {
  userInput.value = question
  nextTick(() => inputRef.value?.focus())
}

function fillRecommendation(question) {
  useExample(question)
  ElMessage.info('已填入输入框，点击发送即可提问')
}

// 滚动到底部
const scrollToBottom = () => {
  if (chatContentRef.value) {
    chatContentRef.value.scrollTop = chatContentRef.value.scrollHeight
  }
}

// 复制消息内容
const copyMessage = (content) => {
  if (!content) return
  
  navigator.clipboard.writeText(content)
    .then(() => {
      ElMessage({
        message: '已复制到剪贴板',
        type: 'success',
        duration: 2000
      })
    })
    .catch(err => {
      console.error('复制失败:', err)
      ElMessage.error('复制失败，请手动复制')
    })
}

// A traced run survives connection loss. Closing the reader never cancels it.
async function followTrace(message, sid, controller, response = null) {
  let failures = 0
  while (!controller.signal.aborted && sid === props.currentSessionId) {
    try {
      if (!response) response = await agentApi.events(message.run_id,message.seq,controller.signal)
      if (response.status !== 410) {
        if (!response.ok) throw new Error('读取执行事件失败')
        for await (const frame of frames(response.body)) {
          if (controller.signal.aborted || sid !== props.currentSessionId) return
          const event = JSON.parse(frame)
          if (!accept(message,sid,event)) continue
          failures = 0
          if (message.localEvents) {
            message.localEvents.push(event)
            if (event.type === 'run.started') message.localRun.started_at = event.created_at
          }
          message.step = event.type
          message.stepPayload = event.payload
          recordStep(message, event)
          const p = event.payload
          if (event.type === 'vision.analyzed') {
            const question = chatMessages[chatMessages.indexOf(message) - 1]
            if (question?.hasImage) question.visionSummary = p.summary
          }
          if (event.type === 'evidence.ready') message.evidence = p.evidence
          if (event.type === 'tool.finished' && p.name === 'cypher.generate') message.cypher = p.cypher
          if (event.type === 'tool.finished' && p.name === 'neo4j.query' && p.status === 'ok' && p.result) {
            receiveGraph(message, {cypher:p.cypher || message.cypher, result:p.result})
          }
          if (event.type === 'answer.delta') {
            message.content += event.payload.text
            await nextTick()
            scrollToBottom()
          }
          if (['run.completed','run.failed','run.cancelled'].includes(event.type)) {
            message.status = event.type.split('.')[1]
            message.error_code = event.payload.error_code
            if (message.localRun) {
              if (message.status === 'failed' && !message.content) message.content = '暂时无法完成回答，请稍后再试。'
              Object.assign(message.localRun, {status:message.status, ended_at:event.created_at})
              return
            }
            break
          }
          message.status = 'running'
        }
      }
      if (message.localEvents) throw new Error('游客连接已中断')
      const data = await graphCache.loadDetail(message.run_id)
      if (controller.signal.aborted || sid !== props.currentSessionId) return
      if (!pendingStatus(data.status)) {
        Object.assign(message,{status:data.status,error_code:data.error_code,closed:true})
        Object.assign(message, {usage:data.usage, evidence:data.evidence})
        receiveGraph(message, data.graph)
        restoreUsage(message, data.usage)
        if (data.content != null) message.content = data.content
        return
      }
      if (response.status === 410) throw new Error('执行事件已过期')
      failures++
    } catch (e) {
      if (controller.signal.aborted || sid !== props.currentSessionId) return
      if (message.localEvents) throw e
      if (!pendingStatus(message.status)) return
      failures++
    }
    response = null
    if (failures >= 4) {
      ElMessage.warning('连接中断，重新选择会话可继续查看执行过程。')
      return
    }
    await new Promise(resolve=>setTimeout(resolve,500*failures))
  }
}

const stopGenerating = async () => {
  const run = chatMessages.at(-1)
  if (run?.localEvents) {
    if (!abortController.value || !pendingStatus(run.status)) return
    abortController.value.abort()
    run.status = run.localRun.status = 'cancelled'
    run.content += '\n\n[用户已终止回答]'
    run.localEvents.push({v:1, run_id:run.run_id, seq:run.seq+1, created_at:new Date().toISOString(),
      type:'run.cancelled', payload:{}})
    loading.value = false
    saveGuestMessages(run.sid, chatMessages)
    emit('refresh-quota')
    return
  }
  if (run?.run_id && pendingStatus(run.status)) {
    try {
      await agentApi.cancel(run.run_id)
    } catch {
      ElMessage.error('未能确认停止状态，请重试')
    }
    return
  }
  abortController.value?.abort()
}

const sendMessage = async (overrideText, opts = {}) => {
  const draft = overrideText ?? userInput.value
  const photo = props.sessionType === 5 && !overrideText ? draftPhoto.value : null
  const content = draft.trim() || (photo ? '请帮我识别这件文物，并核验馆藏资料' : '')
  if (!content || loading.value) return
  const guest = isGuest.value
  if (guest && Array.from(content).length > 800) return ElMessage.warning('游客提问请控制在 800 字以内')
  if (props.sessionType === 2 && (!kbReady.value || (kbId.value !== 'public' && !kbConsent.value))) {
    ElMessage.warning('请选择知识库并确认个人资料发送授权')
    return
  }
  const smart = props.sessionType === 5
  if (opts.preferSource === 'overseas_kg') {
    selectedRun.value = null
    if (smart && ['personal_kb','public_kb'].includes(sourceMode.value)) {
      selectSource('overseas_kg')
      ElMessage.info('已切换至海外图谱，继续追问馆藏')
    }
  }
  const personal = smart && sourceMode.value === 'personal_kb'
  if (personal && (guest || fetching.value || !personalId.value || !kbConsent.value)) {
    ElMessage.warning(!personalId.value ? '请先选择个人知识库' : '请确认个人资料发送授权')
    return
  }
  const source = smart ? {source_mode:sourceMode.value} : {}
  const knowledge = personal || props.sessionType === 2
    ? {kb_id:personal ? personalId.value : kbId.value, model_consent:kbConsent.value} : {}
  stopVoice()
  loading.value = true
  if (!props.currentSessionId) {
    try {
      const session = guest ? newGuestSession(questionTitle(content), props.sessionType)
        : (await chatApi.createSession('新对话',props.sessionType)).data.data
      if (guest !== isGuest.value || props.currentSessionId) return
      if (!session?.id) throw new Error()
      creatingId = session.id
      emit('session-created', session)
      await nextTick()
      creatingId = undefined
      if (props.currentSessionId !== session.id) return
    } catch (error) {
      loading.value = false
      if (error.response?.status === 401) return
      ElMessage.error('创建会话失败，请稍后再试')
      return
    }
  }

  const sid = props.currentSessionId
  const controller = new AbortController()
  abortController.value = controller
  loading.value = true
  const history = guest ? recentHistory(chatMessages) : []
  const question = {type:'user', content}
  if (photo) {
    question.hasImage = true
    question.localImageUrl = photoUrl(photo)
    if (guest) question.localPhoto = photo
    draftPhoto.value = null
  }
  chatMessages.push(question,{type:'system',content:''})
  const message = chatMessages.at(-1)
  if (props.sessionType === 2) message.scope = guest || kbId.value === 'public' ? 'public' : 'personal'
  if (guest) Object.assign(message, {
    sid, seq:0, status:'queued', localEvents:[],
    localRun:{question:content, session_type:props.sessionType, session_id:sid, status:'running'},
  })
  if (!overrideText) userInput.value = ''
  await nextTick()
  scrollToBottom()

  function restoreDraft() {
    if (chatMessages.at(-1) !== message) return
    chatMessages.splice(-2)
    if (selectedRun.value === message) selectedRun.value = null
    userInput.value = draft
    if (photo) {
      draftPhoto.value = photo
      URL.revokeObjectURL(question.localImageUrl)
      localPhotos.delete(question.localImageUrl)
    }
  }
  try {
    const response = guest
      ? await guestApi.stream(withPhoto({session_type:props.sessionType, content, history, ...source}, photo), controller.signal)
      : await chatApi.sendStreamMessage(sid, withPhoto({content, ...source, ...knowledge}, photo), controller.signal)
    if (controller.signal.aborted || sid !== props.currentSessionId) return
    if (guest) updateQuota({
      limit:response.headers.get('X-Guest-Limit'), remaining:response.headers.get('X-Guest-Remaining'),
      vision_limit:response.headers.get('X-Guest-Vision-Limit'),
      vision_remaining:response.headers.get('X-Guest-Vision-Remaining'),
      reset_at:response.headers.get('X-Guest-Reset-At'),
    })
    if (!response.ok) {
      if (response.status === 401 && !guest) return
      const failure = await response.json().catch(()=>({}))
      if (controller.signal.aborted || sid !== props.currentSessionId) return
      const code = failure.error?.code
      if (photo && code === 'guest_vision_quota_exceeded') {
        restoreDraft()
        ElMessageBox.confirm(visionErrors[code], '今日识图已满', {
          customClass:'palace-invite', confirmButtonText:'前往登录', cancelButtonText:'返回提问',
        }).then(() => router.push('/login')).catch(() => {})
        return
      }
      if (photo && visionErrors[code]) throw new Error(visionErrors[code])
      if (guest) {
        restoreDraft()
        if (failure.error?.code === 'guest_quota_exceeded') {
          updateQuota(failure.error)
          inviteLogin(router, true)
        } else {
          ElMessage.warning(failure.error?.message || (failure.error?.code === 'index_not_ready'
            ? '公共资料库索引尚未就绪，请稍后再试' : '提问未能发送，请稍后再试'))
        }
        return
      }
      const reason = {
        run_active:'当前有回答正在生成，请稍后重试',
        index_not_ready:'所选知识库的向量索引尚未构建，请更新文档',
        model_consent_required:'请先确认资料发送授权',
        knowledge_not_found:'所选知识库不存在，请重新选择'
      }[failure.error?.code]
      throw new Error(reason || 'HTTP ' + response.status)
    }
    const rid = response.headers.get('X-Run-ID')
    if (guest && !rid) throw new Error('缺少游客执行记录')
    if (rid) {
      if (guest) {
        message.localRun.run_id = rid
        nameGuestSession(sid, content)
      }
      Object.assign(message,{run_id:rid,sid,seq:0,status:'queued'})
      await followTrace(message,sid,controller,response)
      if (photo && visionErrors[message.error_code] && sid === props.currentSessionId && !controller.signal.aborted) {
        restoreDraft()
        retryPhoto.value = true
        if (guest) emit('refresh-quota')
        ElMessage.warning(visionErrors[message.error_code])
      }
    } else {
      // A server with AGENT_ENABLED=false continues using the original SSE format.
      for await (const chunk of legacy(response.body)) {
        if (controller.signal.aborted || sid !== props.currentSessionId) return
        message.content += chunk
        await nextTick()
        scrollToBottom()
      }
      const {data} = await chatApi.getSession(sid)
      if (sid === props.currentSessionId && !controller.signal.aborted && data.data?.messages?.length) {
        loadMessages(data.data.messages)
      }
    }
    if (!guest && sid === props.currentSessionId && !controller.signal.aborted) emit('messages-updated')
  } catch (error) {
    if (sid !== props.currentSessionId) return
    if (controller.signal.aborted) {
      if (!guest && !message.run_id && message.content) message.content += '\n\n[用户已终止回答]'
    } else {
      if (photo && !message.content) {
        restoreDraft()
        retryPhoto.value = true
        if (guest) emit('refresh-quota')
        ElMessage.warning(error instanceof TypeError ? '网络连接中断，照片已保留，请重试' : error.message)
        return
      }
      if (guest) message.status = message.localRun.status = 'failed'
      message.content = message.content || '消息发送失败，请稍后再试。'
      ElMessage.error('发送消息失败: ' + error.message)
    }
  } finally {
    if (abortController.value === controller) {
      if (guest && props.currentSessionId === sid) {
        if (!controller.signal.aborted) saveGuestMessages(sid, chatMessages)
      }
      loading.value = false
      abortController.value = null
      nextTick(scrollToBottom)
    }
  }
}

// 对外暴露加载消息的方法
const loadMessages = (messages) => {
  stopVoice()
  if (abortController.value && chatMessages.at(-1)?.localEvents) stopGenerating()
  chatMessages.length = 0
  userInput.value = ''
  if (!messages?.length) return
  if (isGuest.value) {
    // The sidebar invokes loadMessages before the new session prop arrives.
    // Recreate guest URLs after the previous session's URLs have been revoked.
    for (const msg of messages) {
      if (msg.localPhoto) delete msg.localImageUrl
    }
    chatMessages.push(...messages)
    nextTick(() => {
      for (const msg of chatMessages) {
        if (msg.localPhoto && !msg.localImageUrl) msg.localImageUrl = photoUrl(msg.localPhoto)
      }
      restoreLatestGraph()
    })
    return
  }
  const answered = new Set(messages.filter(msg=>!msg.is_user && msg.run_id).map(msg=>msg.run_id))
  let pending
  for (const msg of messages) {
    chatMessages.push({...msg,type:msg.is_user?'user':'system'})
    if (msg.is_user && msg.image) loadPhoto(chatMessages.at(-1))
    if (!msg.is_user) restoreUsage(chatMessages.at(-1), msg.usage)
    if (msg.is_user && msg.run_id && !answered.has(msg.run_id)) {
      chatMessages.push({
        type:'system',content:'',run_id:msg.run_id,status:msg.status,error_code:msg.error_code,
        sid:props.currentSessionId,seq:0,
      })
      if (pendingStatus(msg.status)) pending = chatMessages.at(-1)
    }
  }
  nextTick(restoreLatestGraph)
  if (pending) {
    const sid = props.currentSessionId
    const controller = new AbortController()
    abortController.value?.abort()
    abortController.value = controller
    loading.value = true
    followTrace(pending,sid,controller).finally(()=>{
      if (abortController.value === controller) {
        abortController.value = null
        loading.value = false
        emit('messages-updated')
      }
    })
  }
}

function restoreLatestGraph() {
  const latest = chatMessages.findLast(m => hasInlineGraph(m,isGuest.value) && (!isGuest.value || m.localGraph))
  if (latest) graphCache.expand(latest.run_id)
  nextTick(scrollToBottom)
}

// 暴露方法给父组件
defineExpose({
  loadMessages,
  scrollToBottom,
  stopVoice
})

// 监听消息列表变化，自动滚动到底部
watch(() => chatMessages.length, () => {
  nextTick(() => {
    scrollToBottom()
  })
})
</script>

<style scoped>
.main-content {display:flex;flex:1;min-width:0;flex-direction:column;color:#34271f}
.with-drawer {--graph-height:310px}
.chat-content {flex:1;min-height:0;overflow:auto}
.welcome,.message-list,.chat-input-area {width:min(760px,calc(100% - 36px));margin:auto}
.welcome {padding:clamp(20px,6vh,80px) 0 max(36px,env(safe-area-inset-bottom))}
.message,.streaming-indicator {display:flex;align-items:center;gap:12px}
.mode-title {justify-content:space-between;gap:6px}
.mode-name {overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:inherit}
.mode-actions {display:flex;align-items:center;gap:5px;flex:none}
.new-chat {display:none}
.quota,.collection {color:#775839;font:13px/1.6 "Microsoft YaHei",sans-serif;letter-spacing:0}
.quota {white-space:nowrap}
.quota b {font-weight:400}
.quota button,.collection button {border:0;background:none;font:inherit;color:var(--cinnabar);cursor:pointer;padding:4px 6px}
.quota button {margin-left:8px;padding:4px 12px;border:1px solid #d4b88e;border-radius:5px}
.collection {padding:7px 24px;border-bottom:1px solid #e6d5bb;background:#f6ecdb;display:flex;align-items:center;flex-wrap:wrap}
.collection button {margin-left:auto;white-space:nowrap}
.recommendations {display:flex;flex-wrap:wrap;gap:8px;margin:14px 0;font-size:13px;color:#805735}
.recommendations p {width:100%}
.recommendations button {max-width:100%;font:inherit;cursor:pointer;white-space:normal;overflow-wrap:anywhere;text-align:left;
  background:#fcf5e8;color:var(--cinnabar);border:1px solid #dec49f;padding:6px 12px;border-radius:18px}
.recommendations button:hover {background:#f4e2c7}
.message {align-items:flex-start;margin:30px 0;overflow-wrap:anywhere}
.assistant-mark {width:32px;height:32px;flex:none}
.ai-content {min-width:0;flex:1}
.user-message {justify-content:flex-end}
.user-photo {display:block;max-width:min(220px,100%);border:1px solid #d9c5a0;background:#efe7d6;border-radius:6px;overflow:hidden;margin:0 0 8px auto;padding:0;cursor:zoom-in}
.user-photo img {display:block;max-width:100%;max-height:180px;object-fit:contain}
.photo-note {padding:6px 10px;background:#faf6ec;border:1px solid #d9c5a0;border-radius:6px;font-size:12px;color:#775839;margin-bottom:8px}
.skeleton {height:108px;animation:pulse 1.4s infinite}
.user-content {background:#f0e2cd;border-radius:10px 10px 2px 10px;padding:12px 18px;max-width:90%;white-space:pre-wrap;font-size:16px;line-height:1.7}
.drawer-mask {display:none}
@media(max-width:1000px) {
  .drawer-mask {display:block;position:fixed;inset:0;background:#2b1a1340;z-index:1099}
}
.message-actions,.streaming-indicator {margin:10px 0;font-size:13px;color:var(--cinnabar)}
.message-actions {display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.message-actions button {display:inline-flex;align-items:center;justify-content:center;gap:4px;min-height:30px;
  padding:4px 9px;color:#755736;background:none;border:1px solid #decbb0;border-radius:5px;font:inherit;cursor:pointer}
.message-actions button:hover {color:var(--cinnabar);border-color:#b38748;background:#faf1e2}
.chat-input-area {margin:12px auto max(20px,env(safe-area-inset-bottom))}

.typing-indicator {display:flex;align-items:center;gap:4px;padding-top:12px}
.typing-indicator > span {width:7px;height:7px;background:#b17a44;border-radius:50%;animation:pulse .8s infinite alternate}
.typing-indicator > span:nth-child(2) {animation-delay:.18s}
.typing-indicator > span:nth-child(3) {animation-delay:.36s}
@keyframes pulse {to {opacity:.3;transform:translateY(-4px)}}
@media(max-width:768px) {
  .new-chat {display:grid;place-items:center;width:44px;height:44px;color:var(--cinnabar);
    border:1px solid #d6bd97;border-radius:6px;background:#fffaf0;font-size:20px;cursor:pointer}
  .quota button {min-height:36px}
  .message-actions button {min-height:36px}
}
@media(max-width:520px){
  .welcome {padding:8px 0 max(12px,env(safe-area-inset-bottom))}
  .welcome,.chat-input-area {width:calc(100% - 26px)}
  .quota,.collection {font-size:12px}
  .quota b,.collection span {display:none}
  .quota button {border-radius:18px;margin-left:5px;padding:0 8px}
  .collection {padding:5px 10px}
  .chat-input-area {margin:6px auto max(10px,env(safe-area-inset-bottom))}
  .message-list {width:calc(100% - 20px)}
  .ai-message {display:block;margin:18px 0}
  .assistant-mark {display:block;width:22px;height:22px;margin-bottom:4px}
}
</style>
