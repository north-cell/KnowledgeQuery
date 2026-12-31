<template>
  <div :inert="sidebarCollapsed" class="sidebar" :class="{ 'sidebar-collapsed': sidebarCollapsed }"
    @touchstart.passive="swipe.start" @touchend.passive="swipe.end" @touchcancel.passive="swipe.cancel">
    <div class="sidebar-header">
      <PalaceMark class="mark" />
      <h1>宫阙问知</h1>
      <button class="sidebar-toggle" aria-label="折叠侧栏" @click="toggleSidebar">
        <el-icon :size="18"><Fold /></el-icon>
      </button>
    </div>
    <div class="sidebar-content">
      <nav class="main-menu" aria-label="新建会话">
        <button class="chat-button primary" @click="createNewSession(5)">
          <el-icon><MagicStick/></el-icon> 新建问知对话
          <el-icon class="add"><Plus/></el-icon>
        </button>
        <button class="chat-button knowledge-link" @click="isGuest ? inviteLogin(router) : router.push('/knowledgebase')">
          <el-icon><Reading/></el-icon> 知识库管理
        </button>
      </nav>
      <div class="history-title">历史会话</div>
        <div class="submenu">
          <div
            v-for="session in chatSessions"
            :key="session.id"
            :class="['submenu-item', currentSessionId === session.id ? 'active' : '']"
            @click="switchSession(session.id)"
          >
            <el-icon :title="labels[session.type]"><component :is="icons[session.type]"/></el-icon>
            <button class="session-title" :title="labels[session.type] + ' · ' + session.title">{{ session.title }}</button>
            <div class="session-actions">
              <el-dropdown trigger="click" @click.stop>
                <button type="button" class="session-more" :aria-label="session.title + ' 的更多操作'">
                  <el-icon><MoreFilled /></el-icon>
                </button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item @click.stop="renameSession(session)">
                      <el-icon><Edit /></el-icon> 重命名
                    </el-dropdown-item>
                    <el-dropdown-item @click.stop="deleteSession(session.id)">
                      <el-icon><Delete /></el-icon> 删除
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </div>
          <div v-if="chatSessions.length === 0" class="no-sessions">
            暂无会话历史
          </div>
        </div>
    </div>
    <div class="sidebar-footer">
      <template v-if="isGuest">
        <div class="user-panel visitor">
          <span class="portrait">客</span>
          <div class="user-info">游客体验中
            <div class="user-status">今日剩余 {{guestQuota.remaining ?? '…'}}/{{guestQuota.limit}} 次（仅存本机）</div>
          </div>
        </div>
        <button class="sign-in" @click="router.push('/login')">登录 / 注册</button>
      </template>
      <div v-else class="user-panel" @click="toggleUserMenu">
        <span class="portrait">{{ user?.name?.slice(0,1) || "客" }}</span>
        <div class="user-info">
          <div class="username">{{ user?.name || '未登录' }}</div>
          <div class="user-status">
            <span class="status-dot"></span> 在线
          </div>
        </div>
        <el-icon class="add"><ArrowUp /></el-icon>
        <div class="user-menu" v-if="showUserMenu">
          <div class="user-menu-item" @click="handleLogout">
            <el-icon><SwitchButton /></el-icon>
            <span>退出登录</span>
          </div>
        </div>
      </div>
    </div>
    
    <!-- 会话重命名对话框 -->
    <el-dialog
      v-model="renameDialogVisible"
      title="重命名会话"
      width="min(90vw,400px)" append-to-body
      :close-on-click-modal="false"
    >
      <el-input v-model="newSessionTitle" placeholder="请输入新的会话名称" />
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="renameDialogVisible = false">取消</el-button>
          <el-button type="primary" @click="confirmRenameSession">确认</el-button>
        </span>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { isGuest, guestQuota, user, inviteLogin } from '../../stores/auth'
import { newGuestSession, SESSION_TYPE_TITLES } from '../../stores/guestSessions'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useSingleFingerSwipe } from '../../composables/useSingleFingerSwipe'

import { chatApi } from '../../services/api'
import PalaceMark from '../PalaceMark.vue'
import { MagicStick, ChatLineRound, Reading, Connection, Document, Edit, Delete, Plus, MoreFilled, SwitchButton, Fold, ArrowUp } from '@element-plus/icons-vue'
const icons = {1:ChatLineRound, 2:Reading, 3:Connection, 4:Document, 5:MagicStick}
const labels = {1:'博物馆问答',2:'知识库问答',3:'知识图谱问答',4:'文档问答（归档）',5:'智能问知'}

const props = defineProps({
  currentSessionId: {
    type: [String, Number],
    default: null
  },
  chatSessions: {
    type: Array,
    default: () => []
  },
  sidebarCollapsed: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits([
  'update:sidebarCollapsed', 
  'update:currentSessionId', 
  'session-switched', 
  'session-created', 
  'session-deleted', 
  'session-renamed',
  'session-changing',
  'logout'
])


const renameDialogVisible = ref(false)
const newSessionTitle = ref('')
const sessionToRename = ref(null)
const showUserMenu = ref(false)

const router = useRouter()
const swipe = useSingleFingerSwipe((x, y) => {
  if (matchMedia('(max-width:768px)').matches && x <= -60 && -x > Math.abs(y)) {
    emit('update:sidebarCollapsed', true)
  }
})

// 切换会话
const switchSession = (sessionId) => {
  if (props.currentSessionId === sessionId) return
  emit('update:currentSessionId', sessionId)
  emit('session-switched', sessionId)
}

// 创建新会话
const createNewSession = async (sessionType = 5) => {
  emit('session-changing')
  try {
    const title = SESSION_TYPE_TITLES[sessionType] || '新对话'
    
    if (isGuest.value) return emit('session-created', newGuestSession(title, sessionType))
    const response = await chatApi.createSession(title, sessionType)
    if (response.data && response.data.data) {
      const newSession = response.data.data
      emit('session-created', newSession)
      ElMessage.success('创建会话成功')
    }
  } catch (error) {
    if (error.response?.status === 401) return
    ElMessage.error('创建会话失败')
  }
}

// 删除会话
const deleteSession = (sessionId) => {
  ElMessageBox.confirm('确定要删除这个会话吗？', '提示', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning'
  }).then(async () => {
    emit('session-changing')
    try {
      if (!isGuest.value) await chatApi.deleteSession(sessionId)
      emit('session-deleted', sessionId)
      ElMessage.success('删除会话成功')
    } catch (error) {
      if (error.response?.status === 401) return
      ElMessage.error('删除会话失败')
    }
  }).catch(() => {})
}

// 打开重命名对话框
const renameSession = (session) => {
  sessionToRename.value = session
  newSessionTitle.value = session.title
  renameDialogVisible.value = true
}

// 确认重命名会话
const confirmRenameSession = async () => {
  if (!newSessionTitle.value.trim()) {
    ElMessage.warning('会话名称不能为空')
    return
  }
  
  try {
    if (!isGuest.value) await chatApi.updateSession(sessionToRename.value.id, newSessionTitle.value)
    emit('session-renamed', { id: sessionToRename.value.id, title: newSessionTitle.value })
    renameDialogVisible.value = false
    ElMessage.success('重命名成功')
  } catch (error) {
    if (error.response?.status === 401) return
    ElMessage.error('重命名会话失败')
  }
}

// 显示/隐藏用户菜单
const toggleUserMenu = (event) => {
  event.stopPropagation()
  showUserMenu.value = !showUserMenu.value
  
  // 点击外部区域关闭菜单
  if (showUserMenu.value) {
    setTimeout(() => {
      const closeMenu = () => {
        showUserMenu.value = false
        document.removeEventListener('click', closeMenu)
      }
      document.addEventListener('click', closeMenu)
    }, 0)
  }
}

// 切换侧边栏显示/隐藏
const toggleSidebar = () => {
  emit('update:sidebarCollapsed', !props.sidebarCollapsed)
}

// 退出登录
const handleLogout = () => {
  ElMessageBox.confirm('确定要退出登录吗？', '提示', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning',
    customClass: 'custom-message-box',
    confirmButtonClass: 'custom-confirm-button',
    cancelButtonClass: 'custom-cancel-button'
  }).then(() => {
    emit('logout')
  }).catch(() => {})
}
</script>

<style scoped>
.sidebar {
  display:flex; flex-direction:column; flex:none; width:var(--chat-sidebar-width,254px); position:relative; z-index:1000;
  background:linear-gradient(160deg,#822b25,#6a211f 55%,#551917); color:#fff5e1;
  transition:margin-left .3s ease; padding:0 18px; box-sizing:border-box;
}
.sidebar-collapsed {margin-left:calc(-1 * var(--chat-sidebar-width,254px)); pointer-events:none}
.sidebar-header,.user-panel,.chat-button,.submenu-item,.user-menu-item,.history-title {display:flex;align-items:center;gap:12px}
.sidebar-header {padding:calc(30px + env(safe-area-inset-top)) 3px 36px}
.mark {width:36px;height:36px;flex:none;border:1px solid #efcf99;border-radius:5px}
h1 {margin:0;font:600 23px/1.4 var(--song);letter-spacing:3px;white-space:nowrap}
button {border:0;padding:0;font:inherit;color:inherit;cursor:pointer;background:transparent;text-align:left}
button:focus-visible,.submenu-item:focus-within {outline:2px solid #f1d9a5;outline-offset:2px}
.sidebar-toggle,.add {margin-left:auto}
.sidebar-toggle,.session-more {display:grid;place-items:center;width:44px;height:44px;flex:none;color:#edd1ac}
.sidebar-content {min-height:0;flex:1;overflow:auto;scrollbar-width:thin;scrollbar-color:#f3deb640 transparent}
.main-menu {display:grid;gap:5px}
.chat-button,.submenu-item {border-radius:5px;padding:0 14px;min-height:44px;transition:background .2s ease;font-size:15px}
.chat-button {letter-spacing:1px}
.knowledge-link {color:inherit;text-decoration:none}
.el-icon {font-size:18px;flex:none}
.add {font-size:14px;opacity:.75}
.chat-button:hover,.submenu-item:hover,.submenu-item.active,.submenu-item:focus-within {background:#ffedc821}
.primary {background:#942e25;color:#fff8e9;border:1px solid #d5aa72;margin-bottom:7px;font-weight:600;height:47px}
.primary:hover {background:#a93b30}
.history-title {margin:27px 12px 12px;color:#e4b996;font-size:12px;letter-spacing:2px}
.history-title:after {content:"";height:1px;background:#efd4ae47;flex:1}
.submenu-item {font-size:14px;cursor:pointer;margin:3px 0;color:#f8e4cc;min-height:40px}
.submenu-item .el-icon {font-size:16px;color:#e6bd94}
.session-title,.username {white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1}
.session-actions {display:flex;align-items:center}
.no-sessions {padding:10px 12px;font-size:13px;color:#e2bfa5}
.sidebar-footer {border-top:1px solid #edce9844;padding:20px 6px max(20px,env(safe-area-inset-bottom))}
.visitor {gap:8px;cursor:default}
.visitor .portrait {flex:none;width:32px;height:32px}
.visitor .user-status {font-size:11px}
.sign-in {width:100%;margin-top:12px;color:#942e25;background:#f6e1bf;text-align:center;padding:7px;border-radius:5px;font-weight:600}
.user-panel {position:relative;cursor:pointer}
.portrait {display:grid;place-items:center;width:38px;height:38px;border-radius:50%;background:#eed5ae;color:#762520;font:600 18px var(--song)}
.user-info {min-width:0;font-size:15px}
.user-status {font-size:12px;color:#e2c4a4;margin-top:3px}
.status-dot {display:inline-block;border-radius:50%;width:6px;height:6px;background:#a8c9a7;margin-right:3px}
.user-menu {position:absolute;bottom:calc(100% + 12px);padding:15px;background:#fff9ec;color:#782921;box-shadow:0 8px 28px #44171338;width:100%;border-radius:6px;font-size:14px}
@media(max-width:768px) {
  .sidebar {position:absolute;inset:0 auto 0 0;touch-action:pan-y}
  .sidebar:not(.sidebar-collapsed) {box-shadow:0 0 0 100vw #27130955}
  .sidebar-header {padding-top:calc(12px + env(safe-area-inset-top));padding-bottom:16px}
}
</style>
