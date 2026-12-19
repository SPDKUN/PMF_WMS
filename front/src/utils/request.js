import axios from 'axios'
import { ElMessage } from 'element-plus'

// ============ 登录失效统一处理（第 3 周 4.11 / 安全整改收尾） ============
// 后端统一返回 { code, msg, data }：HTTP 层 401 或业务码 1002 表示未登录/令牌失效。
// 这里统一清理本地登录态并跳转 #/login，同时保证并发请求只提示、跳转一次，避免循环。
let authHandling = false
let authResetTimer = null

// 当前是否已经在登录页（避免在登录页反复提示/跳转）
function isOnLoginPage() {
  return (window.location.hash || '').startsWith('#/login')
}

function handleAuthExpired() {
  // 清理本地登录态（与 MainLayout 退出登录保持一致）
  localStorage.removeItem('token')
  localStorage.removeItem('userInfo')
  localStorage.removeItem('ai_session_id')
  // 并发请求可能同时返回 401/1002：正在处理或已在登录页时不再重复提示与跳转
  if (authHandling || isOnLoginPage()) return
  authHandling = true
  ElMessage.warning('登录已过期，请重新登录')
  // 使用 hash 跳转，与 router 的 createWebHashHistory 一致，不触发整页刷新
  window.location.hash = '#/login'
  clearTimeout(authResetTimer)
  authResetTimer = setTimeout(() => { authHandling = false }, 1500)
}

// 构造标记为“已处理”的登录失效错误：页面 catch 可据此跳过自己的错误提示，避免重复弹窗
function createAuthError(code, msg) {
  const err = new Error(msg || '登录已过期，请重新登录')
  err.code = code
  err.handled = true
  return err
}

// 网络错误/超时统一提示：1.5 秒内相同提示只弹一次，避免页面并发请求导致弹窗刷屏
let lastToast = { message: '', at: 0 }
function showNetworkError(message) {
  const now = Date.now()
  if (lastToast.message === message && now - lastToast.at < 1500) return
  lastToast = { message, at: now }
  ElMessage.error(message)
}

// 创建axios实例
const service = axios.create({
  baseURL: '/api', // 基础路径（从环境变量获取）
  timeout: 10000, // 请求超时时间（10秒）
  headers: {
    'Content-Type': 'application/json;charset=utf-8'
  }
})

// service：axios对象，通过这个对象可以给后端发送请求

// 请求拦截器，在每次发送请求之前，会先执行这段添加token的代码
service.interceptors.request.use(
  (config) => {
    // 添加token到请求头，从localStorage获取token
    let token = localStorage.getItem('token')

    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
 
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器
service.interceptors.response.use(
  async (response) => {
    // 导出接口：responseType 为 blob；若后端实际返回 JSON（如登录失效），先识别再决定是否透传
    if (response.config.responseType === 'blob') {
      const headers = response.headers || {}
      const contentType = headers['content-type'] || headers['Content-Type'] || ''
      if (contentType.includes('application/json') && response.data && typeof response.data.text === 'function') {
        try {
          const payload = JSON.parse(await response.data.text())
          if (payload && (payload.code === 401 || payload.code === 1002)) {
            handleAuthExpired()
            return Promise.reject(createAuthError(payload.code, payload.msg))
          }
        } catch (e) {
          // 非 JSON 内容，按原文件流返回
        }
      }
      return response
    }

    const res = response.data
    // 仅处理登录失效（401/1002）；其他业务 code（如 500/1003）原样返回，
    // 由各页面按自身语境提示，避免拦截器与页面重复弹窗。
    if (res && (res.code === 401 || res.code === 1002)) {
      handleAuthExpired()
      return Promise.reject(createAuthError(res.code, res.msg))
    }
    return res
  },
  (error) => {
    const response = error && error.response
    const status = response && response.status

    // HTTP 401：未授权/令牌失效，与业务码 1002 走同一套处理
    if (status === 401) {
      handleAuthExpired()
      if (error) error.handled = true
      return Promise.reject(error)
    }

    // 无响应：断网、后端未启动、跨域失败、请求超时等，统一用 ElMessage 提示
    if (!response) {
      const isTimeout = Boolean(error) && (
        error.code === 'ECONNABORTED' ||
        error.code === 'ETIMEDOUT' ||
        /timeout/i.test(error.message || '')
      )
      showNetworkError(isTimeout ? '请求超时，请稍后重试' : '网络异常，请检查网络连接')
      if (error) error.handled = true
      return Promise.reject(error)
    }

    // 服务端 5xx：统一提示；其余 4xx 交给页面自行处理
    if (status >= 500) {
      const backendMsg = response.data && response.data.msg
      showNetworkError(backendMsg || '服务器异常，请稍后重试')
      if (error) error.handled = true
    }
    return Promise.reject(error)
  }
)

// 封装请求方法（简化调用）
const request = {
  get(url, params = {}, config = {}) {
    return service.get(url, { params, ...config })
  },
  post(url, data = {}, config = {}) {
    return service.post(url, data, config)
  },
  put(url, data = {}, config = {}) {
    return service.put(url, data, config)
  },
  delete(url, params = {}, config = {}) {
    return service.delete(url, { params, ...config })
  },
  upload(url, file, params = {}, config = {}) {
    // 文件上传封装
    const formData = new FormData()
    formData.append('file', file)
    // 添加其他参数
    Object.keys(params).forEach(key => {
      formData.append(key, params[key])
    })
    return service.post(url, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      ...config
    })
  },
  async exportExcel(url, fileName = "导出文件.xlsx") {
    try {
      const res = await service.get(url, {
        responseType: "blob", // 关键
      });

      const blob = new Blob([res.data], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });

      const downloadUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = downloadUrl;
      a.download = fileName;
      a.click();
      URL.revokeObjectURL(downloadUrl);
    } catch (err) {
      console.error("导出失败", err);
    }
  }
}

export default request
