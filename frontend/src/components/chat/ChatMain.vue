<template>
  <GuideChat v-if="sessionType === 4" :key="currentSessionId" :sid="currentSessionId" :collapsed="sidebarCollapsed"
    @updated="emit('messages-updated')" />
  <div v-else class="main-content" :class="{ 'content-expanded': sidebarCollapsed }">
    <header class="mode-title" :class="{collapsed:sidebarCollapsed}">{{ ['','博物馆问答','知识库问答','知识图谱问答'][sessionType] }}</header>
    <KnowledgePicker v-if="sessionType===2" :key="currentSessionId" v-model="kbId" :disabled="loading"
      @consent="kbConsent=$event" @ready="kbReady=$event"/>
    <div class="chat-content custom-scrollbar" ref="chatContentRef">
      <div v-if="chatMessages.length === 0" class="welcome">
        <GalleryOpening :mode="sessionType" @ask="useExample">
          <!-- 中间大型搜索框 -->
          <div class="center-search">
            <el-input v-model="userInput" placeholder="想了解哪件藏品，或哪段历史？" :disabled="loading" type="textarea" :rows="3"
              resize="none" @keydown.enter.exact="handleEnterKeyPress" ref="centerInputRef" class="welcome-input" />

            <!-- 添加按钮组：模型选择器和开始提问按钮 -->
            <div class="welcome-button-group">
              <div class="welcome-model-select-container">
                <el-select v-model="currentModel" placeholder="选择AI模型" size="large" :disabled="loading"
                  class="welcome-model-select">
                  <el-option v-for="model in availableModels" :key="model.value" :label="model.label"
                    :value="model.value" />
                </el-select>
              </div>

              <div class="input-actions">
                <el-button type="primary" size="large" :disabled="loading || !userInput.trim()" @click="sendMessage"
                  class="welcome-button">
                  开始提问 <el-icon class="el-icon--right">
                    <Position />
                  </el-icon>
                </el-button>
              </div>
            </div>
          </div>
        </GalleryOpening>
      </div>

      <div v-else class="message-list">
        <div v-for="(message, index) in chatMessages" :key="index"
          :class="['message', message.type === 'user' ? 'user-message' : 'ai-message']">
          <!-- AI消息 -->
          <template v-if="message.type !== 'user'">
            <PalaceMark class="assistant-mark"/>
            <div class="message-content ai-content">
              <RunTimeline v-if="message.run_id" :run="message" :mode="sessionType" @open="showExecution" />
              <div v-if="loading && index === chatMessages.length - 1 && message.content === ''"
                class="typing-indicator">
                <span></span>
                <span></span>
                <span></span>
                <el-button v-if="message.run_id" size="small" @click="stopGenerating" :icon="CircleClose">终止回答</el-button>
              </div>
              <div v-else-if="loading && index === chatMessages.length - 1" class="message-text markdown-body">
                <!-- 使用更高级的流式输出指示器 -->
                <div class="streaming-indicator">
                  <div class="streaming-badge">
                    <span class="streaming-dot"></span>
                    正在整理回答
                  </div>
                  <!-- 添加终止按钮 -->
                  <el-button 
                    class="stop-button" 
                    type="danger" 
                    size="small" 
                    @click="stopGenerating"
                    :icon="CircleClose">
                    终止回答
                  </el-button>
                </div>
                <v-md-preview :text="message.content" />
              </div>
              <div v-else class="message-text markdown-body">
                <v-md-preview :text="message.content" />
                <!-- 添加复制按钮 -->
                <div v-if="message.content" class="message-actions">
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
              <div class="message-text">{{ message.content }}</div>
            </div>
          </template>
        </div>
      </div>
    </div>

    <!-- 输入区域 - 只在有消息时显示 -->
    <div class="chat-input-area" v-if="chatMessages.length > 0">
      <!-- 添加模型选择器 -->
      <div class="model-selector">
        <span class="model-label">选择模型：</span>
        <el-select v-model="currentModel" placeholder="选择AI模型" size="small" :disabled="loading">
          <el-option v-for="model in availableModels" :key="model.value" :label="model.label" :value="model.value" />
        </el-select>
      </div>

      <el-input v-model="userInput" placeholder="想了解哪件藏品，或哪段历史？" :disabled="loading" type="textarea" :rows="2"
        resize="none" @keydown.enter.exact="handleEnterKeyPress" ref="inputRef" />
      <div class="input-actions">
        <el-button type="primary" :disabled="loading || !userInput.trim()" @click="sendMessage">
          发送 <el-icon class="el-icon--right">
            <Position />
          </el-icon>
        </el-button>
      </div>
    </div>
  </div>
  <PaneDivider v-if="sessionType!==4 && selectedRun" side="right" />
  <ExecutionDrawer v-if="sessionType!==4 && selectedRun" :key="selectedRun" :rid="selectedRun" @close="closeExecution" />
</template>

<script setup>
import PalaceMark from '../PalaceMark.vue'
import GalleryOpening from './GalleryOpening.vue'
import GuideChat from './GuideChat.vue'
import KnowledgePicker from './KnowledgePicker.vue'
import RunTimeline from './RunTimeline.vue'
import ExecutionDrawer from './ExecutionDrawer.vue'
import PaneDivider from './PaneDivider.vue'
import { legacy, frames, accept } from '../../services/stream'
import { ref, reactive, nextTick, watch, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { chatApi, agentApi } from '../../services/api'
// 修改导入，添加更多图标
import { Position, Document, CircleClose } from '@element-plus/icons-vue'

// 导入 VMdEditor 和 VMdPreview
import VMdPreview from '@kangc/v-md-editor/lib/preview';
import '@kangc/v-md-editor/lib/style/base-editor.css';
import githubTheme from '@kangc/v-md-editor/lib/theme/github.js';
import '@kangc/v-md-editor/lib/theme/style/github.css';

// 导入代码高亮
import hljs from 'highlight.js';
import 'highlight.js/styles/github.css';

// 配置 VMdPreview
VMdPreview.use(githubTheme, {
  Hljs: hljs,
});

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
    default: 1
  }
})

const emit = defineEmits(['session-created', 'messages-updated'])

const loading = ref(false)
const kbId = ref('public')
const kbConsent = ref(false)
const kbReady = ref(false)
const userInput = ref('')
const chatContentRef = ref(null)
const inputRef = ref(null)
const centerInputRef = ref(null)
const chatMessages = reactive([])
// 添加 abortController 用于终止请求
const abortController = ref(null)
const selectedRun = ref(null)
let executionTrigger
const pendingStatus = status => ['queued','running'].includes(status)
function showExecution(rid,event) {
  executionTrigger = event.currentTarget
  selectedRun.value = rid
}
function closeExecution() {
  selectedRun.value = null
  nextTick(()=>executionTrigger?.focus())
}
watch(()=>props.currentSessionId,()=>{
  kbId.value = 'public'
  kbConsent.value = false
  selectedRun.value = null
  abortController.value?.abort()
  abortController.value = null
  loading.value = false
},{flush:'sync'})
onUnmounted(()=>abortController.value?.abort())


// 使用示例问题
const useExample = (question) => {
  userInput.value = question
  nextTick(() => {
    if (centerInputRef.value && typeof centerInputRef.value.focus === 'function') {
      try {
        centerInputRef.value.focus()
      } catch (error) {
        console.error('聚焦输入框失败:', error)
      }
    }
  })
}

// 滚动到底部
const scrollToBottom = () => {
  if (chatContentRef.value) {
    chatContentRef.value.scrollTop = chatContentRef.value.scrollHeight
  }
}

// 处理回车键
const handleEnterKeyPress = (e) => {
  // 如果按下了Shift键+回车，允许换行
  if (e.isComposing || e.shiftKey) {
    return;
  }

  e.preventDefault()
  sendMessage();
}

// 添加一个缓冲区状态，用于临时存储流式响应内容
const streamBuffer = ref('')

// 添加可用模型列表
const availableModels = [
  { label: 'DeepSeek Flash', value: 'deepseek-flash' }
]

// 当前选择的模型
const currentModel = ref(availableModels[0].value)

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
          message.step = event.type
          message.stepPayload = event.payload
          if (event.type === 'tool.finished') message.tool = event.payload.status
          if (event.type === 'answer.delta') {
            message.content += event.payload.text
            await nextTick()
            scrollToBottom()
          }
          if (['run.completed','run.failed','run.cancelled'].includes(event.type)) {
            message.status = event.type.split('.')[1]
            message.error_code = event.payload.error_code
            break
          }
          message.status = 'running'
        }
      }
      const {data} = await agentApi.detail(message.run_id)
      if (controller.signal.aborted || sid !== props.currentSessionId) return
      if (!pendingStatus(data.status)) {
        Object.assign(message,{status:data.status,error_code:data.error_code,closed:true})
        if (data.content != null) message.content = data.content
        return
      }
      if (response.status === 410) throw new Error('执行事件已过期')
      failures++
    } catch (e) {
      if (controller.signal.aborted || sid !== props.currentSessionId) return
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

const sendMessage = async () => {
  const content = userInput.value.trim()
  if (!content || loading.value) return
  if (props.sessionType === 2 && (!kbReady.value || (kbId.value !== 'public' && !kbConsent.value))) {
    ElMessage.warning('请选择知识库并确认个人资料发送授权')
    return
  }
  loading.value = true
  if (!props.currentSessionId) {
    try {
      const {data} = await chatApi.createSession('新对话',props.sessionType)
      if (!data.data?.id) throw new Error()
      emit('session-created',data.data)
      await nextTick()
    } catch {
      loading.value = false
      ElMessage.error('创建会话失败，请稍后再试')
      return
    }
  }

  const sid = props.currentSessionId
  const controller = new AbortController()
  abortController.value = controller
  loading.value = true
  chatMessages.push({type:'user',content},{type:'system',content:''})
  const message = chatMessages.at(-1)
  userInput.value = ''
  await nextTick()
  scrollToBottom()

  try {
    const knowledge = props.sessionType === 2 ? {kb_id:kbId.value, model_consent:kbConsent.value} : {}
    const {url,options} = chatApi.sendStreamMessage(sid,content,currentModel.value,true,knowledge)
    options.signal = controller.signal
    const response = await fetch(url,options)
    if (!response.ok) {
      const failure = await response.json().catch(()=>({}))
      const reason = {
        index_not_ready:'所选知识库的向量索引尚未构建，请更新文档',
        model_consent_required:'请先确认资料发送授权',
        knowledge_not_found:'所选知识库不存在，请重新选择'
      }[failure.error?.code]
      throw new Error(reason || 'HTTP ' + response.status)
    }
    if (controller.signal.aborted || sid !== props.currentSessionId) return
    const rid = response.headers.get('X-Run-ID')
    if (rid) {
      Object.assign(message,{run_id:rid,sid,seq:0,status:'queued'})
      await followTrace(message,sid,controller,response)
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
    if (sid === props.currentSessionId && !controller.signal.aborted) emit('messages-updated')
  } catch (error) {
    if (sid !== props.currentSessionId) return
    if (controller.signal.aborted) {
      if (!message.run_id && message.content) message.content += '\n\n[用户已终止回答]'
    } else {
      message.content = message.content || '消息发送失败，请稍后再试。'
      ElMessage.error('发送消息失败: ' + error.message)
    }
  } finally {
    if (abortController.value === controller) {
      loading.value = false
      abortController.value = null
      nextTick(scrollToBottom)
    }
  }
}

// 改进的Markdown流式处理函数
const processMarkdownStreaming = (text) => {
  if (!text) return '';

  // 输入文本拆分为行
  const lines = text.split('\n');

  // 处理未完成的标题
  const processedLines = lines.map((line, index, array) => {
    // 是否为最后一行
    const isLastLine = index === array.length - 1;

    // 处理标题格式（# 开头的行）
    if (line.match(/^#{1,6}\s+/)) {
      // 如果是最后一行且不以换行符结束，可能是未完成的标题
      if (isLastLine && text[text.length - 1] !== '\n') {
        // 暂时处理为普通文本，但保留前缀
        return line;
      }
    }

    // 处理代码块（```开头的行）
    if (line.trim().startsWith('```')) {
      const codeBlockStart = line.trim();

      // 找出后续是否有对应的代码块结束标记
      let hasClosing = false;
      for (let i = index + 1; i < array.length; i++) {
        if (array[i].trim() === '```') {
          hasClosing = true;
          break;
        }
      }

      // 如果没有结束标记且当前是最后一行，添加虚拟结束标记
      if (!hasClosing && isLastLine) {
        return line + '\n\n```\n<!-- 临时代码块结束标记 -->';
      }
    }

    // 处理无序列表项（可能未完成）
    if (line.match(/^[*\-+]\s+/)) {
      // 确保列表项格式正确
      return line;
    }

    // 处理有序列表项（可能未完成）
    if (line.match(/^\d+\.\s+/)) {
      // 确保列表项格式正确
      return line;
    }

    return line;
  });

  return processedLines.join('\n');
}

// 对外暴露加载消息的方法
const loadMessages = (messages) => {
  chatMessages.length = 0
  if (!messages?.length) return
  const answered = new Set(messages.filter(msg=>!msg.is_user && msg.run_id).map(msg=>msg.run_id))
  let pending
  for (const msg of messages) {
    chatMessages.push({...msg,type:msg.is_user?'user':'system'})
    if (msg.is_user && msg.run_id && !answered.has(msg.run_id)) {
      chatMessages.push({
        type:'system',content:'',run_id:msg.run_id,status:msg.status,error_code:msg.error_code,
        sid:props.currentSessionId,seq:0,
      })
      if (pendingStatus(msg.status)) pending = chatMessages.at(-1)
    }
  }
  nextTick(scrollToBottom)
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

// 暴露方法给父组件
defineExpose({
  loadMessages,
  scrollToBottom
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
.chat-content {flex:1;min-height:0;overflow:auto}
.welcome,.message-list,.chat-input-area {width:min(760px,calc(100% - 36px));margin:auto}
.welcome {padding:clamp(20px,6vh,80px) 0 36px}
.center-search,.chat-input-area {border:1px solid #d6bd97;background:#fffdf8;border-radius:10px;padding:16px 18px;box-shadow:0 8px 28px #713c140a}
.center-search:focus-within,.chat-input-area:focus-within {border-color:#a65c43}
.welcome-button-group,.message,.streaming-indicator,.model-selector {display:flex;align-items:center;gap:12px}
.welcome-button-group {justify-content:space-between;margin-top:5px}
.welcome-model-select-container,.model-selector .el-select {width:190px;min-width:0}
.welcome-model-select-container {flex:0 1 190px}
.input-actions {display:flex;align-items:center;gap:8px;flex:none}
.model-selector {min-width:0}
:deep(.el-select__wrapper) {box-shadow:none;background:#f7efe3;border-radius:5px}
:deep(.el-select__selected-item) {color:#65503c}
:deep(.el-textarea__inner) {box-shadow:none;padding:0;background:transparent;color:#352d24;font-family:inherit;font-size:16px;line-height:1.7}
:deep(.el-button--primary) {border-radius:5px;background:var(--cinnabar);border:none;color:white}
:deep(.el-button--primary:hover) {background:#7d231d}
:deep(.el-button.is-disabled) {opacity:.58}
.message {align-items:flex-start;margin:30px 0;overflow-wrap:anywhere}
.assistant-mark {width:32px;height:32px;flex:none}
.ai-content {min-width:0;flex:1}
.user-message {justify-content:flex-end}
.user-content {background:#f0e2cd;border-radius:10px 10px 2px 10px;padding:12px 18px;max-width:90%;white-space:pre-wrap;font-size:16px;line-height:1.7}
:deep(.github-markdown-body) {padding:0;line-height:1.85;color:inherit;background:none;font-size:16px}
.message-actions,.streaming-indicator {margin:10px 0;font-size:13px;color:var(--cinnabar)}
.copy-button {color:#755736;background:none;border-color:#decbb0}
.chat-input-area {display:grid;grid-template-columns:1fr auto;align-items:center;gap:8px;margin:12px auto max(20px,env(safe-area-inset-bottom))}
.chat-input-area .el-textarea {grid-area:1/1/2/3}
.model-label {display:none}
.typing-indicator {display:flex;align-items:center;gap:4px;padding-top:12px}
.typing-indicator > span {width:7px;height:7px;background:#b17a44;border-radius:50%;animation:pulse .8s infinite alternate}
.typing-indicator > span:nth-child(2) {animation-delay:.18s}
.typing-indicator > span:nth-child(3) {animation-delay:.36s}
@keyframes pulse {to {opacity:.3;transform:translateY(-4px)}}
@media(max-width:520px){
  .welcome-model-select-container,.model-selector .el-select {width:min(165px,45vw)}
  .center-search,.chat-input-area {padding:12px}
  .welcome-button {padding:0 13px}
  .assistant-mark {width:25px;height:25px}
}
</style>
