<template>
  <el-form ref="registerFormRef" :model="registerForm" :rules="rules" label-position="top"
           @submit.prevent="handleRegister">
    <h1>账号注册</h1>
    <el-form-item prop="name">
      <el-input v-model="registerForm.name" aria-label="姓名" autocomplete="name"
                placeholder="请输入姓名" prefix-icon="User" />
    </el-form-item>
    <el-form-item prop="phone_number">
      <el-input v-model="registerForm.phone_number" aria-label="手机号" autocomplete="tel"
                placeholder="请输入手机号" prefix-icon="Iphone" inputmode="tel" maxlength="11" />
    </el-form-item>
    <el-form-item prop="id_number">
      <el-input v-model="registerForm.id_number" aria-label="身份证号" autocomplete="off"
                placeholder="请输入身份证号" prefix-icon="Postcard" />
    </el-form-item>
    <el-form-item prop="password">
      <el-input v-model="registerForm.password" aria-label="密码" autocomplete="new-password"
                placeholder="请输入密码（至少 6 位）" prefix-icon="Lock" type="password" show-password />
    </el-form-item>
    <el-form-item prop="confirmPassword">
      <el-input v-model="registerForm.confirmPassword" aria-label="确认密码" autocomplete="new-password"
                placeholder="请再次输入密码" prefix-icon="Key" type="password" show-password />
    </el-form-item>
    <div class="options">
      <el-checkbox v-model="agreement">我已阅读并同意</el-checkbox>
      <router-link to="/user-agreement" target="_blank">《用户协议》</router-link>和
      <router-link to="/privacy-policy" target="_blank">《隐私政策》</router-link>
    </div>
    <el-button native-type="submit" type="primary" :loading="loading" class="action">注册</el-button>
    <p class="switch">已有账号？<router-link to="/login">返回登录</router-link></p>
  </el-form>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { accountApi } from '../services/api'

const router = useRouter()
const registerFormRef = ref(null)
const loading = ref(false)
const agreement = ref(false)

const registerForm = reactive({
  name: '',
  phone_number: '',
  id_number: '',
  password: '',
  confirmPassword: ''
})

// 校验密码是否一致的方法
const validatePass = (rule, value, callback) => {
  if (value !== registerForm.password) {
    callback(new Error('两次输入的密码不一致'))
  } else {
    callback()
  }
}

const rules = reactive({
  name: [
    { required: true, message: '请输入姓名', trigger: 'blur' },
    { min: 2, max: 20, message: '姓名长度在2到20个字符之间', trigger: 'blur' }
  ],
  phone_number: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '请输入有效的11位手机号码', trigger: 'blur' }
  ],
  id_number: [
    { required: true, message: '请输入身份证号', trigger: 'blur' },
    { pattern: /(^\d{15}$)|(^\d{18}$)|(^\d{17}(\d|X|x)$)/, message: '请输入有效的身份证号', trigger: 'blur' }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, message: '密码长度不能少于6位', trigger: 'blur' }
  ],
  confirmPassword: [
    { required: true, message: '请确认密码', trigger: 'blur' },
    { validator: validatePass, trigger: 'blur' }
  ]
})

const handleRegister = async () => {
  if (loading.value || !registerFormRef.value) return
  
  await registerFormRef.value.validate(async (valid) => {
    if (valid) {
      if (!agreement.value) {
        ElMessage.warning('请阅读并同意用户协议和隐私政策')
        return
      }
      
      loading.value = true
      
      // 创建提交对象，不包含确认密码
      const submitData = {
        name: registerForm.name,
        phone_number: registerForm.phone_number,
        id_number: registerForm.id_number,
        password: registerForm.password
      }
      
      try {
        const response = await accountApi.register(submitData)
        
        if (response.data.code === 200) {
          ElMessage.success('注册成功，请登录')
          router.push('/login')
        } else {
          ElMessage.error(response.data.message || '注册失败')
        }
      } catch (error) {
        ElMessage.error(error.response?.data?.message || '注册出错，请稍后再试')
      } finally {
        loading.value = false
      }
    }
  })
}
</script>
