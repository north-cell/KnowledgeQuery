<template>
  <GuideChat v-if="sessionType === 4" :key="currentSessionId" :sid="currentSessionId" :collapsed="sidebarCollapsed" @updated="emit('messages-updated')" />
  <div v-else class="main-content" :class="{ 'content-expanded': sidebarCollapsed }">
    <header class="mode-title" :class="{collapsed:sidebarCollapsed}">{{ ['','博物馆问答','知识库问答','知识图谱问答'][sessionType] }}</header>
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

              <el-button type="primary" size="large" :disabled="loading || !userInput.trim()" @click="sendMessage"
                class="welcome-button">
                开始提问 <el-icon class="el-icon--right">
                  <Position />
                </el-icon>
              </el-button>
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
              <div v-if="loading && index === chatMessages.length - 1 && message.content === ''"
                class="typing-indicator">
                <span></span>
                <span></span>
                <span></span>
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
                <div class="message-actions">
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
</template>

<script setup>
import PalaceMark from '../PalaceMark.vue'
import GalleryOpening from './GalleryOpening.vue'
import GuideChat from './GuideChat.vue'
import { legacy } from '../../services/stream'
import { ref, reactive, nextTick, watch, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { chatApi } from '../../services/api'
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
const userInput = ref('')
const chatContentRef = ref(null)
const inputRef = ref(null)
const centerInputRef = ref(null)
const chatMessages = reactive([])
// 添加 abortController 用于终止请求
const abortController = ref(null)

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
  { label: 'Gemini 2.5 Flash', value: 'gemini-2.5-flash-preview-04-17-nothink' },
  { label: 'DeepSeek Flash', value: 'deepseek-flash' },
  { label: 'Qwen 3.0 (30B)', value: 'Qwen/Qwen3-30B-A3B' },
  { label: 'gpt-4o-search-preview', value: 'gpt-4o-search-preview' },
  { label: 'moonshotai', value: 'moonshotai/Moonlight-16B-A3B-Instruct' },
  { label: 'Doubao-1.5-thinking-pro', value: 'Doubao-1.5-thinking-pro' }
]

// 当前选择的模型
const currentModel = ref('deepseek-flash')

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

// 终止AI回答生成
const stopGenerating = () => {
  if (abortController.value) {
    abortController.value.abort()
    abortController.value = null
    console.log('已终止AI回答生成')
    loading.value = false
  }
}

// 发送消息（流式响应版本）- 修复流式输出问题
const sendMessage = async () => {
  const message = userInput.value.trim()
  if (!message || loading.value) return

  // 如果没有会话ID，先创建会话
  if (!props.currentSessionId) {
    try {
      const response = await chatApi.createSession('新对话', props.sessionType)
      const newSession = response.data.data
      emit('session-created', newSession)
    } catch (error) {
      ElMessage.error('创建会话失败，请稍后再试')
      return
    }
  }

  // 添加用户消息到聊天记录
  chatMessages.push({
    type: 'user',
    content: message
  })

  // 清空输入框
  userInput.value = ''

  // 设置加载状态
  loading.value = true

  // 自动滚动到底部
  await nextTick()
  scrollToBottom()

  // 添加AI响应占位
  const aiMessageIndex = chatMessages.length
  const sid = props.currentSessionId
  let aiContent = ''

  // 先插入空字符串用于显示打字指示器
  chatMessages.push({
    type: 'system',
    content: ''
  })

  try {
    console.log('准备发送流式请求...')
    // 准备流式请求，传递选择的模型
    const { url, options } = chatApi.sendStreamMessage(props.currentSessionId, message, currentModel.value)
    console.log('请求URL:', url)

    // 创建 AbortController 用于终止请求
    abortController.value = new AbortController()
    options.signal = abortController.value.signal

    const response = await fetch(url, options)
    if (!response.ok) {
      throw new Error(`HTTP错误: ${response.status}`)
    }

    console.log('成功建立流式连接')

    for await (const content of legacy(response.body)) {
      if (sid !== props.currentSessionId) return
      aiContent += content
      if (aiMessageIndex < chatMessages.length) {
        chatMessages[aiMessageIndex].content = aiContent
        await nextTick()
        scrollToBottom()
      }
    }

    // 通知父组件消息已更新
    emit('messages-updated', chatMessages)

    // 流式响应结束后，从服务器获取最新的会话消息
    if (props.currentSessionId) {
      try {
        const response = await chatApi.getSession(props.currentSessionId)
        if (sid === props.currentSessionId && response.data?.data?.messages) {
          // 用服务器返回的完整消息替换本地消息
          loadMessages(response.data.data.messages)
        }
      } catch (error) {
        console.error('获取会话消息失败:', error)
      }
    }

  } catch (error) {
    if (sid !== props.currentSessionId) return
    // 判断是否是用户主动终止
    if (error.name === 'AbortError') {
      console.log('用户取消了请求')
      // 保留已生成的内容
      if (aiMessageIndex < chatMessages.length && aiContent) {
        chatMessages[aiMessageIndex].content = aiContent + '\n\n[用户已终止回答]'
      }
    } else {
      console.error('流式消息接收失败:', error)
      if (aiMessageIndex < chatMessages.length) {
        chatMessages[aiMessageIndex].content = '消息发送失败，请稍后再试。错误: ' + error.message
      }
      ElMessage.error('发送消息失败: ' + error.message)
    }
  } finally {
    loading.value = false
    abortController.value = null
    nextTick(() => {
      scrollToBottom()
    })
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
  if (messages && messages.length) {
    messages.forEach(msg => {
      chatMessages.push({
        type: msg.is_user ? 'user' : 'system',
        content: msg.content
      })
    })
    nextTick(() => {
      scrollToBottom()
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
.welcome-model-select-container,.model-selector .el-select {width:190px}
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
.typing-indicator {display:flex;gap:4px;padding-top:12px}
.typing-indicator span {width:7px;height:7px;background:#b17a44;border-radius:50%;animation:pulse .8s infinite alternate}
.typing-indicator span:nth-child(2) {animation-delay:.18s}
.typing-indicator span:nth-child(3) {animation-delay:.36s}
@keyframes pulse {to {opacity:.3;transform:translateY(-4px)}}
@media(max-width:520px){
  .welcome-model-select-container,.model-selector .el-select {width:min(165px,45vw)}
  .center-search,.chat-input-area {padding:12px}
  .welcome-button {padding:0 13px}
  .assistant-mark {width:25px;height:25px}
}
</style>
