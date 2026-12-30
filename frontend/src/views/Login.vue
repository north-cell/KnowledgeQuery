<template>
  <el-form ref="loginFormRef" :model="loginForm" :rules="rules" label-position="top" hide-required-asterisk
           @submit.prevent="handleLogin">
    <h1>账号登录</h1>
    <el-form-item prop="phone_number" label="手机号">
      <el-input v-model="loginForm.phone_number" aria-label="手机号" autocomplete="tel"
                placeholder="请输入手机号" prefix-icon="Iphone" inputmode="tel" maxlength="11" />
    </el-form-item>
    <el-form-item prop="password" label="密码">
      <el-input v-model="loginForm.password" aria-label="密码" autocomplete="current-password"
                placeholder="请输入密码" prefix-icon="Lock" type="password" show-password />
    </el-form-item>
    <div class="options"><el-checkbox v-model="rememberMe">记住手机号</el-checkbox></div>
    <el-button native-type="submit" type="primary" :loading="loading" class="action">登录</el-button>
    <router-link class="guest-entry" to="/chat">暂不登录，先以游客身份体验</router-link>
    <p class="switch">还没有账号？<router-link :to="{path:'/register', query:$route.query}">立即注册</router-link></p>
  </el-form>
</template>

<script setup>
import { accountError } from '../services/accountError'
import { ref, reactive } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { setAccount, readStorage, saveStorage } from '../stores/auth'
import { accountApi } from '../services/api'

const router = useRouter()
const loginFormRef = ref(null)
const loading = ref(false)
const savedPhone = readStorage('rememberedPhone') || ''
const rememberMe = ref(Boolean(savedPhone))

const loginForm = reactive({
  phone_number: savedPhone,
  password: ''
})

const rules = reactive({
  phone_number: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '请输入有效的11位手机号码', trigger: 'blur' }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { validator: (_, value, done) => done(new TextEncoder().encode(value).length > 72
      ? new Error('密码的 UTF-8 编码不能超过 72 字节') : undefined), trigger:'blur' }
  ]
})

const handleLogin = async () => {
  if (loading.value || !loginFormRef.value) return
  
  await loginFormRef.value.validate(async (valid) => {
    if (valid) {
      loading.value = true
      try {
        const response = await accountApi.login(loginForm)
        
        if (response.data.code === 200) {
          saveStorage('rememberedPhone', rememberMe.value ? loginForm.phone_number : null)
          setAccount(response.data.data)
          const {redirect} = router.currentRoute.value.query
          const safe = typeof redirect === 'string' && /^\/(?![\\/])/.test(redirect)
          const enter = () => router.push(safe ? redirect : '/chat')
          if (document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
            await document.startViewTransition(enter).updateCallbackDone
          } else {
            await enter()
          }
        } else {
          ElMessage.error(accountError(response.data, '登录失败'))
        }
      } catch (error) {
        ElMessage.error(accountError(error.response?.data, '登录出错，请稍后再试'))
      } finally {
        loading.value = false
      }
    }
  })
}

</script>
