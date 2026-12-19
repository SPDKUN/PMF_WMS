<template>
  <div class="login-page">
    <!-- 左侧：装饰图 -->
    <div class="login-image-side">
      <span class="brand-tag">WMS预制菜仓储管理系统</span>
      <img src="/login_image.webp" alt="warehouse" />
    </div>

    <!-- 左右交界渐变过渡 -->
    <div class="gradient-divider"></div>

    <!-- 右侧：登录表单区域 -->
    <div class="login-form-side">
      <div class="login-card">
        <div class="card-header">
          <h1 class="title">预制菜 WMS</h1>
          <p class="subtitle">智能仓储管理系统</p>
        </div>

        <!-- 登录方式切换：密码 / 人脸 -->
        <div class="login-tabs">
          <button
            type="button"
            class="tab-item"
            :class="{ active: loginMode === 'password' }"
            @click="switchLoginMode('password')"
          >
            密码登录
          </button>
          <button
            type="button"
            class="tab-item"
            :class="{ active: loginMode === 'face' }"
            @click="switchLoginMode('face')"
          >
            人脸登录
          </button>
        </div>

        <!-- 密码登录 -->
        <form v-if="loginMode === 'password'" @submit.prevent="handleLogin">
          <div class="form-group">
            <label>用户名</label>
            <!-- 表单双向绑定 -->
            <input
              v-model="username" 
              type="text"
              placeholder="请输入用户名"
              required
            />
          </div>

          <div class="form-group">
            <label>密码</label>
            <!-- 表单双向绑定 -->
            <input
              v-model="password"
              type="password"
              placeholder="请输入密码"
              required
            />
          </div>

          <!-- 点击登录改为登录中...，增加反馈 -->
          <button type="submit" class="login-btn" :disabled="loading">
            <span v-if="!loading">登 录</span>
            <span v-else>登录中...</span>
          </button>
        </form>

        <!-- 人脸登录 -->
        <div v-else class="face-login-panel">
          <FaceCapture
            title=""
            hint="点击开始后，请按提示缓慢左右转头；登录页只使用实时摄像头，不提供照片上传"
            :allow-upload="false"
            :liveness="true"
            :liveness-frame-count="6"
            :disabled="faceLoading"
            @frames-captured="handleLivenessFrames"
            @cleared="handleLivenessCleared"
          />
          <p class="liveness-tip">活体检测：需要采集 6 帧转头画面，防止静态照片直接登录。</p>
          <button
            type="button"
            class="login-btn face-login-btn"
            :disabled="!faceFrames.length || faceLoading || loading"
            @click="handleFaceLogin"
          >
            <span v-if="!faceLoading">开始人脸登录</span>
            <span v-else>活体检测与识别中...</span>
          </button>
        </div>

        <p v-if="errorMsg" class="error-msg">{{ errorMsg }}</p>
      </div>
    </div>
  </div>
</template>

<script>
import request from '@/utils/request.js'
import { encrypt } from '@/utils/crypto.js'
import FaceCapture from '@/components/FaceCapture.vue'

export default {
  name: 'LoginView',
  components: { FaceCapture },
  data() {
    return {
      username: '',
      password: '',
      errorMsg: '',
      loading: false,
      // 登录方式：password | face
      loginMode: 'password',
      // 活体检测采集到的多帧 File
      faceFrames: [],
      faceLoading: false
    }
  },
  methods: {
    // 登录成功后的公共处理：停用校验、写入本地存储、跳转首页
    completeLogin(token, userData) {
      if (userData && userData.status === 0) {
        this.errorMsg = '该账号已被停用，请联系管理员'
        return false
      }
      localStorage.setItem('token', token)
      if (userData) {
        localStorage.setItem('userInfo', JSON.stringify(userData))
      }
      const sessionId = Date.now().toString()
      localStorage.setItem('ai_session_id', sessionId)
      this.$router.push({ name: 'Home' })
      return true
    },

    switchLoginMode(mode) {
      if (this.loading || this.faceLoading || this.loginMode === mode) return
      this.loginMode = mode
      this.errorMsg = ''
    },

    handleLivenessFrames(frames) {
      this.faceFrames = Array.isArray(frames) ? frames : []
      this.errorMsg = ''
    },

    handleLivenessCleared() {
      this.faceFrames = []
    },

    async handleLogin() {
      this.errorMsg = ''
      this.loading = true
      try {
        // AES 加密密码后通过 POST 发送
        const encryptedPwd = await encrypt(this.password)
        const response = await request.post('/auth/login', {
          username: this.username,
          password: encryptedPwd
        })

        const token = response.token
        if (token) {
          this.completeLogin(token, response.data)
        } else {
          this.errorMsg = '用户名密码错误'
        }
      } catch (error) {
        console.error('登录失败:', error)
        const msg = error?.response?.data?.msg || error?.message || '网络问题，请检查网络'
        this.errorMsg = msg
      } finally {
        this.loading = false
      }
    },

    async handleFaceLogin() {
      if (this.faceLoading) return
      if (!this.faceFrames.length) {
        this.errorMsg = '请先完成活体检测采集'
        return
      }
      this.errorMsg = ''
      this.faceLoading = true
      try {
        const formData = new FormData()
        this.faceFrames.forEach((frame, index) => {
          formData.append('frames', frame, 'liveness-' + (index + 1) + '.jpg')
        })
        // 注意：本项目的 request 实例默认 Content-Type 为 application/json，
        // axios 1.x 会把 FormData 序列化成 JSON，因此必须显式声明 multipart/form-data；
        // boundary 由浏览器/axios 自动补全，不要手动拼接。
        const response = await request.post('/face/login/liveness', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          // 活体检测 + 人脸比对，放宽超时时间
          timeout: 60000
        })

        if (response && response.code === 200 && response.token) {
          this.completeLogin(response.token, response.data)
        } else if (response && response.code === 200) {
          this.errorMsg = '人脸登录失败，请重试'
        } else {
          // 后端业务错误（HTTP 200）：如“未匹配到人脸”“人脸服务暂不可用”
          this.errorMsg = (response && response.msg) || '人脸登录失败，请重试'
        }
      } catch (error) {
        console.error('人脸登录失败:', error)
        const backendMsg = error?.response?.data?.msg
        if (backendMsg) {
          this.errorMsg = backendMsg
        } else if (
          error?.message &&
          !/network error/i.test(error.message) &&
          !/timeout/i.test(error.message)
        ) {
          this.errorMsg = error.message
        } else {
          this.errorMsg = '人脸服务暂不可用，请稍后重试'
        }
      } finally {
        this.faceLoading = false
      }
    }
  }
}
</script>

<style scoped>
.login-page {
  display: flex;
  height: 100vh;
  overflow: hidden;
  position: relative;
}

/* ========== 左侧：装饰区 ========== */
.login-image-side {
  flex: 9;
  overflow: hidden;
  position: relative;
}
.login-image-side img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.brand-tag {
  position: absolute;
  top: 28px;
  left: 36px;
  font-size: 20px;
  color: var(--primary);
  font-weight: 700;
  letter-spacing: 1px;
  user-select: none;
  z-index: 3;
}

/* ========== 右侧：表单区域 ========== */
.login-form-side {
  flex: 7;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--primary-bg);
  min-width: 0;
}

.login-card {
  width: 100%;
  max-width: 400px;
  max-height: calc(100vh - 40px);
  overflow-y: auto;
  padding: 48px 44px;
  background: var(--card);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-float);
}

.card-header {
  text-align: center;
  margin-bottom: 36px;
}
.card-header .title {
  font-size: 26px;
  font-weight: 700;
  color: var(--foreground);
  margin: 0 0 8px 0;
  letter-spacing: -0.3px;
}
.card-header .subtitle {
  font-size: 14px;
  color: var(--foreground-muted);
  margin: 0;
}

form .form-group {
  margin-bottom: 20px;
}
form .form-group label {
  display: block;
  font-size: 13px;
  font-weight: 500;
  color: var(--foreground-regular);
  margin-bottom: 6px;
}
form .form-group input {
  width: 100%;
  padding: 11px 14px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md);
  font-size: 14px;
  color: var(--foreground);
  outline: none;
  box-sizing: border-box;
  transition: all 0.2s ease;
  background: var(--card);
}
form .form-group input:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 20%);
}
form .form-group input::placeholder { color: var(--foreground-placeholder); }

.login-btn {
  width: 100%;
  padding: 12px;
  background: var(--primary);
  color: var(--text-on-primary);
  border: none;
  border-radius: var(--radius-md);
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
  letter-spacing: 4px;
  margin-top: 8px;
}
.login-btn:hover:not(:disabled) {
  background: var(--primary-hover);
  box-shadow: var(--shadow-md);
  transform: translateY(-1px);
}
.login-btn:disabled {
  background: var(--primary-disabled);
  cursor: not-allowed;
  transform: none;
}

/* ========== 登录方式页签 ========== */
.login-tabs {
  display: flex;
  gap: 6px;
  padding: 4px;
  margin-bottom: 26px;
  background: var(--background-deep);
  border-radius: var(--radius-md);
}
.login-tabs .tab-item {
  flex: 1;
  padding: 9px 0;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--foreground-muted);
  font-size: 14px;
  font-weight: 500;
  letter-spacing: 1px;
  cursor: pointer;
  transition: all 0.2s ease;
}
.login-tabs .tab-item:hover { color: var(--primary); }
.login-tabs .tab-item.active {
  background: var(--card);
  color: var(--primary);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}

/* ========== 人脸登录面板 ========== */
.liveness-tip {
  margin: 8px 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--foreground-muted);
  text-align: center;
}

.face-login-panel {
  margin-top: 4px;
}
.face-login-panel .face-login-btn {
  margin-top: 18px;
}

.error-msg {
  margin-top: 16px;
  padding: 10px 14px;
  background: var(--danger-bg);
  border: 1px solid var(--danger-bg);
  border-radius: var(--radius-md);
  color: var(--danger);
  font-size: 13px;
  text-align: center;
}

/* 交界渐变 */
.gradient-divider {
  position: absolute;
  top: 0;
  left: calc(56.25% - 80px);
  width: 80px;
  height: 100%;
  background: linear-gradient(to left, var(--primary-bg) 0%, transparent 100%);
  z-index: 2;
  pointer-events: none;
}

@media (max-width: 768px) {
  .login-image-side, .gradient-divider { display: none; }
  .login-form-side { flex: 1; padding: 0 24px; }
  .login-card { padding: 36px 28px; box-shadow: none; }
}
</style>
