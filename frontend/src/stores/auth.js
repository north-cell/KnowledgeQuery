import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

export function readStorage(key) {
  try { return localStorage.getItem(key) } catch { return null }
}

export function saveStorage(key, value) {
  try {
    if (value == null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch { /* Keep the reactive state when storage is disabled. */ }
}

function readUser() {
  try {
    const user = JSON.parse(readStorage('user'))
    if (typeof user?.name === 'string') return user
  } catch { /* Discard malformed data below. */ }
  saveStorage('user', null)
  return null
}

function deviceId() {
  const saved = readStorage('guest_id')
  if (/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(saved)) return saved
  const id = newLocalId()
  saveStorage('guest_id', id)
  return id
}

export function newLocalId() {
  if (crypto.randomUUID) return crypto.randomUUID()
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-')
}
const storedToken = readStorage('token')
export const token = ref(['null', 'undefined'].includes(storedToken) ? null : storedToken)
export const user = ref(token.value ? readUser() : null)
if (!token.value) saveStorage('user', null)
export const isGuest = computed(() => !token.value)
export const guestId = ref(deviceId())
export const guestQuota = ref({limit:10, remaining:null, resetAt:null, vision_limit:3, vision_remaining:null,
  asr_limit:10, asr_remaining:null, asr_enabled:false})

export function updateQuota({limit, remaining, reset_at, vision_limit, vision_remaining, vision_enabled,
  asr_limit, asr_remaining, asr_enabled}) {
  if (remaining == null || !limit) return
  const previous = guestQuota.value
  guestQuota.value = {limit:Number(limit), remaining:Number(remaining), resetAt:reset_at,
    vision_limit:Number(vision_limit ?? previous.vision_limit),
    vision_remaining:vision_remaining == null ? previous.vision_remaining : Number(vision_remaining),
    vision_enabled:vision_enabled ?? previous.vision_enabled,
    asr_limit:asr_limit ?? previous.asr_limit,
    asr_remaining:asr_remaining ?? previous.asr_remaining,
    asr_enabled:asr_enabled ?? previous.asr_enabled}
}

export function updateAsrQuota({asr_limit, asr_remaining, asr_enabled} = {}) {
  guestQuota.value = {...guestQuota.value,
    asr_limit:asr_limit ?? guestQuota.value.asr_limit,
    asr_remaining:asr_remaining ?? guestQuota.value.asr_remaining,
    asr_enabled:asr_enabled ?? guestQuota.value.asr_enabled}
}

let expiryNotice
export function setAccount(data) {
  expiryNotice?.close()
  user.value = data ? {userId:data.user_id, name:data.name, phone:data.phone_number} : null
  token.value = data?.access_token || null
  saveStorage('user', user.value && JSON.stringify(user.value))
  saveStorage('token', token.value)
}

let redirecting = false
export async function handleUnauthorized(authorization) {
  if (redirecting || isGuest.value || authorization !== `Bearer ${token.value}`) return
  redirecting = true
  try {
    const {default:router} = await import('../router')
    if (authorization !== `Bearer ${token.value}`) return
    const redirect = router.currentRoute.value.fullPath
    setAccount(null)
    expiryNotice = ElMessage.warning('登录凭证已过期，请重新登录')
    await router.replace({path:'/login', query:{redirect}})
  } finally {
    redirecting = false
  }
}

export function inviteLogin(router, exhausted = false) {
  const copy = exhausted ? '今日免费体验次数已用完，请登录后继续使用。' :
    '登录后即可管理个人知识库，上传资料，在馆藏之外探索自己的收藏。'
  ElMessageBox.confirm(copy, exhausted ? '今日体验已满' : '开启个人知识库', {
    customClass:'palace-invite', confirmButtonText:'前往登录', cancelButtonText:'稍后再说',
  }).then(() => router.push({path:'/login', query:{redirect:exhausted ? '/chat' : '/knowledgebase'}}))
    .catch(() => {})
}
