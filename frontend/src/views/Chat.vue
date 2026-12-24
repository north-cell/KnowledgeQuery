<template>
  <div class="web-container" :class="{'is-resizing':resizing}" :style="paneStyles">
    <!-- 侧边栏组件 -->
    <ChatSidebar 
      :currentSessionId="currentSessionId"
      :chatSessions="chatSessions"
      :sidebarCollapsed="sidebarCollapsed"
      @update:currentSessionId="currentSessionId = $event"
      @update:sidebarCollapsed="sidebarCollapsed = $event"
      @session-switched="handleSessionSwitch"
      @session-created="handleSessionCreated"
      @session-deleted="handleSessionDeleted"
      @session-renamed="handleSessionRenamed"
      @logout="handleLogout"
    />
    <PaneDivider v-if="!sidebarCollapsed" side="left" />

    <button v-if="!sidebarCollapsed" class="veil" aria-label="收起侧栏" @click="toggleSidebar" />
    <button aria-label="展开侧栏" v-if="sidebarCollapsed" class="restore-sidebar-btn" @click="restoreSidebar">
      <el-icon :size="18">
        <Expand />
      </el-icon>
    </button>

    <!-- 主对话组件 -->
    <ChatMain 
      ref="chatMainRef"
      :currentSessionId="currentSessionId"
      :sidebarCollapsed="sidebarCollapsed"
      :sessionType="currentSessionType"
      @session-created="handleSessionCreated"
      @messages-updated="handleMessagesUpdated"
    />
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed, provide, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { chatApi } from '../services/api'
import ChatSidebar from '../components/chat/ChatSidebar.vue'
import ChatMain from '../components/chat/ChatMain.vue'
import PaneDivider from '../components/chat/PaneDivider.vue'
// 导入 Expand 图标
import { Expand } from '@element-plus/icons-vue'

const router = useRouter()
const chatMainRef = ref(null)
const currentSessionId = ref(null)
const chatSessions = ref([])
const narrow = matchMedia('(max-width: 768px)')
const sidebarCollapsed = ref(narrow.matches)
const viewportWidth = ref(window.innerWidth)
const rightPaneCount = ref(0)
const resizing = ref(false)
const dividerWidth = 8
const leftMin = 240
const rightMin = 320
const centerMin = 400
const leftLimit = 480

function savedWidth(key, fallback, min) {
  const value = Number(localStorage.getItem(key))
  return Number.isFinite(value) && value >= min ? value : fallback
}
const leftPreference = ref(savedWidth('chat-sidebar-width', 254, leftMin))
const rightPreference = ref(savedWidth('chat-right-width', 440, rightMin))
const desktopRight = computed(() => viewportWidth.value > 1000 && rightPaneCount.value > 0)
const clamp = (value, min, max) => Math.max(min, Math.min(value, max))

const leftWidth = computed(() => {
  if (viewportWidth.value <= 768) return Math.min(leftPreference.value, leftLimit, viewportWidth.value - 36)
  const reserve = desktopRight.value ? rightMin + dividerWidth : 0
  const max = Math.min(leftLimit, viewportWidth.value - centerMin - dividerWidth - reserve)
  return clamp(leftPreference.value, leftMin, max)
})
const rightMax = computed(() => {
  const left = sidebarCollapsed.value ? 0 : leftWidth.value + dividerWidth
  return Math.max(rightMin, viewportWidth.value - left - centerMin - dividerWidth)
})
const rightWidth = computed(() => desktopRight.value ? clamp(rightPreference.value, rightMin, rightMax.value) : rightPreference.value)
const leftMax = computed(() => {
  const right = desktopRight.value ? rightWidth.value + dividerWidth : 0
  return Math.max(leftMin, Math.min(leftLimit, viewportWidth.value - centerMin - right - dividerWidth))
})
const paneStyles = computed(() => ({
  '--chat-sidebar-width': `${leftWidth.value}px`,
  '--chat-right-width': `${rightWidth.value}px`,
  '--chat-divider-width': `${dividerWidth}px`
}))
function setPaneWidth(side, value) {
  const width = Math.round(value)
  if (side === 'left') {
    if (desktopRight.value) rightPreference.value = rightWidth.value
    leftPreference.value = clamp(width, leftMin, leftMax.value)
  } else {
    rightPreference.value = clamp(width, rightMin, rightMax.value)
  }
}
provide('chat-pane-layout', {
  left: {width:leftWidth, min:leftMin, max:leftMax},
  right: {width:rightWidth, min:rightMin, max:rightMax},
  rightPaneCount, resizing, setPaneWidth
})
watch(leftPreference, value => localStorage.setItem('chat-sidebar-width', String(value)))
watch(rightPreference, value => localStorage.setItem('chat-right-width', String(value)))

function measureViewport() {
  viewportWidth.value = window.innerWidth
}
window.addEventListener('resize', measureViewport)
onUnmounted(() => window.removeEventListener('resize', measureViewport))
function resizeSidebar(event) {
  measureViewport()
  sidebarCollapsed.value = event.matches
}
narrow.addEventListener('change', resizeSidebar)
onUnmounted(() => narrow.removeEventListener('change', resizeSidebar))

// 计算当前会话类型
const currentSessionType = computed(() => {
  if (!currentSessionId.value) return 1
  const currentSession = chatSessions.value.find(s => s.id === currentSessionId.value)
  return currentSession?.type || 1
})

// 切换侧边栏的展开/折叠状态
const toggleSidebar = () => {
  sidebarCollapsed.value = !sidebarCollapsed.value
}

// 添加恢复侧边栏的方法
const restoreSidebar = () => {
  sidebarCollapsed.value = false
}

// 处理会话切换
const handleSessionSwitch = async (sessionId) => {
  if (narrow.matches) sidebarCollapsed.value = true
  if (currentSessionType.value === 4) return
  chatMainRef.value.loadMessages([])
  try {
    const response = await chatApi.getSession(sessionId)
    
    if (currentSessionId.value === sessionId && response.data?.data) {
      const sessionData = response.data.data
      
      // 加载消息到主组件
      if (sessionData.messages && sessionData.messages.length > 0) {
        chatMainRef.value.loadMessages(sessionData.messages)
      } else {
        chatMainRef.value.loadMessages([])
      }
    }
  } catch (error) {
    console.error('加载会话消息失败:', error)
    ElMessage.error('加载会话消息失败')
  }
}

// 处理会话创建
const handleSessionCreated = (newSession) => {
  // 添加新会话到列表，确保包含类型信息
  chatSessions.value.unshift({
    id: newSession.id,
    title: newSession.title,
    type: newSession.type || 1,
    created_at: newSession.created_at,
    updated_at: newSession.updated_at
  })
  
  // 将当前会话ID设置为新会话ID
  currentSessionId.value = newSession.id
  if (narrow.matches) sidebarCollapsed.value = true
  
  // 清空消息列表
  chatMainRef.value.loadMessages([])
}

// 处理会话删除
const handleSessionDeleted = (sessionId) => {
  // 从会话列表中删除
  chatSessions.value = chatSessions.value.filter(s => s.id !== sessionId)
  
  // 如果删除的是当前会话，清空消息并重置当前会话ID
  if (currentSessionId.value === sessionId) {
    currentSessionId.value = null
    chatMainRef.value.loadMessages([])
  }
}

// 处理会话重命名
const handleSessionRenamed = ({ id, title }) => {
  const session = chatSessions.value.find(s => s.id === id)
  if (session) {
    session.title = title
  }
}

// 处理消息更新
const handleMessagesUpdated = async () => {
  await loadChatSessions()  // 刷新会话列表
}

// 加载所有聊天会话
const loadChatSessions = async () => {
  try {
    const response = await chatApi.getSessions()
    if (response.data && response.data.data) {
      // 确保所有会话都有类型字段，默认为1
      chatSessions.value = response.data.data.map(session => ({
        ...session,
        type: session.type || 1
      }))
    }
  } catch (error) {
    console.error('获取聊天会话列表失败:', error)
    ElMessage.error('获取会话列表失败')
  }
}

// 退出登录
const handleLogout = () => {
  localStorage.removeItem('token')
  localStorage.removeItem('user')
  router.push('/login')
  ElMessage.success('已退出登录')
}

onMounted(async () => {
  // 检查用户是否已登录
  if (!localStorage.getItem('token')) {
    router.push('/login')
    return
  }
  
  // 加载会话列表
  await loadChatSessions()
  
  // 加载最近的聊天会话
  if (!currentSessionId.value && chatSessions.value.length) {
    const sid = router.currentRoute.value.query.sid
    currentSessionId.value = chatSessions.value.find(s => String(s.id) === sid)?.id ??
      chatSessions.value.find(s => s.type !== 4)?.id ?? null
    if (currentSessionId.value) await handleSessionSwitch(currentSessionId.value)
  }
})
</script>

<style scoped>
.web-container {display:flex;inset:0;position:fixed;height:100dvh;overflow:hidden;color:#3c2d25;background:radial-gradient(ellipse at 45% 30%,#fffcf5,#faf5eb 65%,#f6eee1);--el-color-primary:var(--cinnabar)}
.web-container :deep(*) {box-sizing:border-box}
.web-container.is-resizing,.web-container.is-resizing :deep(*) {cursor:col-resize!important;user-select:none!important}
.web-container :deep(.mode-title) {display:flex;align-items:center;flex:none;height:72px;margin:0;padding:0 32px;font:600 20px/1.5 var(--song);letter-spacing:2px;border-bottom:1px solid #ddcaae}
.web-container :deep(.mode-title.collapsed) {padding-left:70px}
.web-container :deep(.mode-title span) {color:#85694c;padding-left:15px;margin-left:14px;border-left:1px solid #d3b991;font:14px/1.3 var(--song);letter-spacing:1px}
.restore-sidebar-btn {position:fixed;top:17px;left:18px;display:grid;place-items:center;width:38px;height:38px;border:1px solid #d6bd97;border-radius:5px;cursor:pointer;color:var(--cinnabar);background:#fffaf0;z-index:9}
.restore-sidebar-btn:hover {background:#f3e6d3}
.veil {display:none}
@media(max-width:768px){.veil {display:block;position:fixed;inset:0;border:0;background:transparent;z-index:999}.web-container :deep(.mode-title) {font-size:18px;padding-right:8px}}
</style>
