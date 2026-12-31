import axios from 'axios'
import { guestId, token, handleUnauthorized } from '../stores/auth'

const API_BASE_URL = import.meta.env.VITE_APP_BASE_URL || 'http://127.0.0.1:9988/v1/api'

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 60000,
  headers: {
    'Content-Type': 'application/json'
  }
});

api.interceptors.request.use(config => {
  if (token.value && !config.headers['X-Guest-Id']) config.headers.Authorization = `Bearer ${token.value}`
  return config
})

api.interceptors.response.use(response => response, async error => {
  if (error.response?.status === 401) await handleUnauthorized(error.config?.headers?.Authorization)
  throw error
})

async function streamRequest(path, signal, body, guest = false) {
  const headers = {Accept:'text/event-stream'}
  if (guest) headers['X-Guest-Id'] = guestId.value
  else if (token.value) headers.Authorization = `Bearer ${token.value}`
  const multipart = body instanceof FormData
  if (body && !multipart) headers['Content-Type'] = 'application/json'
  const response = await fetch(API_BASE_URL + path, {
    method:body ? 'POST' : 'GET', headers, signal, cache:'no-store', body:multipart ? body : JSON.stringify(body),
  })
  if (response.status === 401) await handleUnauthorized(headers.Authorization)
  return response
}

function audioForm(blob, filename) {
  const data = new FormData()
  data.append('audio', blob, filename)
  return data
}

export function readAsrQuota(response) {
  const limit = response?.headers?.['x-guest-asr-limit']
  const remaining = response?.headers?.['x-guest-asr-remaining']
  return limit != null && remaining != null
    ? {asr_limit: Number(limit), asr_remaining: Number(remaining)} : {}
}

export const guestApi = {
  quota: () => api.get('/chat/guest/quota', {headers:{'X-Guest-Id':guestId.value}}),
  stream: (body, signal) => streamRequest('/chat/guest/stream', signal, body, true),
  async transcribeAudio(blob, filename, signal) {
    try {
      const response = await api.post('/chat/guest/audio/transcribe', audioForm(blob, filename), {
        signal, headers: {'X-Guest-Id': guestId.value, 'Content-Type': undefined},
      })
      return {...response.data, ...readAsrQuota(response)}
    } catch (error) {
      error.asrQuota = readAsrQuota(error.response)
      throw error
    }
  },
}

// 账号相关API
export const accountApi = {
  // 用户注册
  register: (userData) => {
    return api.post('/account/register', userData);
  },
  
  // 用户登录
  login: (loginData) => {
    return api.post('/account/login', loginData);
  },
  
  // 获取当前用户信息
  getCurrentUser: () => {
    return api.get('/account/me');
  },
  
};

// 聊天相关API
export const chatApi = {
  transcribeAudio: async (blob, filename, signal) =>
    (await api.post('/chat/audio/transcribe', audioForm(blob, filename), {
      signal, headers: {'Content-Type': undefined},
    })).data,
  fetchImageBlob: async id => (await api.get('/chat/images/' + encodeURIComponent(id), {responseType:'blob'})).data,
  // 发送问题（旧方法，保留兼容性）
  sendQuestion: (question) => {
    return api.post('/chat/', { question });
  },
  
  // 创建新聊天会话
  createSession: (title = "新对话", type = 5) => {
    return api.post('/chat/sessions', { title, type });
  },
  
  // 获取用户的所有聊天会话
  getSessions: () => {
    return api.get('/chat/sessions');
  },
  
  // 获取单个聊天会话及其消息
  getSession: (sessionId) => {
    return api.get(`/chat/sessions/${sessionId}`);
  },

  // 发送消息并获取AI回复
  sendMessage: (sessionId, content) => {
    return api.post(`/chat/sessions/${sessionId}/messages`, { content });
  },
  
  // 发送消息并获取AI流式回复
  sendStreamMessage: (sid, body, signal) =>
    streamRequest(`/chat/sessions/${sid}/stream?trace=true`, signal, body),

  // 根据会话类型创建会话的简便方法
  createNormalSession: (title = "新对话") => {
    return api.post('/chat/sessions', { title, type: 1 });
  },
  
  createKnowledgeBaseSession: (title = "新知识库问答") => {
    return api.post('/chat/sessions', { title, type: 2 });
  },
  
  createKnowledgeGraphSession: (title = "新知识图谱问答") => {
    return api.post('/chat/sessions', { title, type: 3 });
  },
    
  // 删除聊天会话
  deleteSession: (sessionId) => {
    return api.delete(`/chat/sessions/${sessionId}`);
  },
  
  // 更新聊天会话标题
  updateSession: (sessionId, title) => {
    return api.put(`/chat/sessions/${sessionId}`, { title });
  },
};

export default api;

export const knowledgeApi = {
  list: () => api.get('/knowledgebase/'),
  create: name => api.post('/knowledgebase/', {name}),
  removeBase: id => api.delete(`/knowledgebase/${id}`, {timeout: 300000}),
  documents: id => api.get(`/knowledgebase/${id}/documents`),
  upload: (id, file) => {
    const body = new FormData()
    body.append('file', file)
    return api.post(`/knowledgebase/${id}/documents`, body, {
      headers: {'Content-Type': 'multipart/form-data'}, timeout: 300000
    })
  },
  preview: (id, doc) => api.get(`/knowledgebase/${id}/documents/${doc}/chunks`),
  remove: (id, doc) => api.delete(`/knowledgebase/${id}/documents/${doc}`)
}

export const agentApi = {
  detail: id => api.get(`/agent/runs/${id}`),
  cancel: id => api.post(`/agent/runs/${id}/cancel`),
  events: (id, after, signal) => streamRequest(`/agent/runs/${id}/events?after=${after}`, signal)
}
