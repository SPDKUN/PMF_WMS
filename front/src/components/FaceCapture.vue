<template>
  <div class="face-capture">
    <div v-if="title" class="fc-title">{{ title }}</div>
    <p v-if="hint" class="fc-hint">{{ hint }}</p>

    <!-- 画面区：摄像头预览 / 已拍摄缩略图 / 摄像头不可用提示 -->
    <div class="fc-stage">
      <video
        v-show="!previewUrl"
        ref="video"
        class="fc-video"
        autoplay
        playsinline
        muted
      ></video>

      <div v-if="previewUrl" class="fc-preview">
        <img :src="previewUrl" alt="人脸照片预览" />
      </div>

      <div
        v-if="!previewUrl && cameraState !== 'ready'"
        class="fc-placeholder"
        :class="{ 'is-starting': cameraState === 'starting' }"
      >
        <svg
          v-if="cameraState !== 'starting'"
          class="fc-placeholder-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.6"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
          <circle cx="12" cy="13" r="4" />
        </svg>
        <p class="fc-placeholder-text">{{ cameraMessage }}</p>
        <p v-if="allowUpload && (cameraState === 'error' || cameraState === 'unsupported')" class="fc-placeholder-tip">
          也可点击下方“上传照片”完成采集
        </p>
      </div>
      <div v-if="liveness && livenessBusy" class="fc-liveness-overlay">
        <div class="fc-liveness-badge">活体检测中</div>
        <p>{{ livenessProgress }}</p>
      </div>
    </div>

    <!-- 操作区 -->
    <div class="fc-actions">
      <template v-if="liveness">
        <button
          v-if="!livenessFrameFiles.length"
          type="button"
          class="fc-btn fc-btn-primary"
          :disabled="disabled || livenessBusy || cameraState !== 'ready'"
          @click="startLiveness"
        >
          {{ livenessBusy ? '采集中...' : '开始活体检测' }}
        </button>
        <button
          v-else
          type="button"
          class="fc-btn"
          :disabled="disabled || livenessBusy"
          @click="resetLiveness"
        >
          重新检测
        </button>
        <span class="fc-liveness-tip">按提示缓慢左右转头，共 {{ livenessFrameCount }} 帧</span>
      </template>
      <template v-else-if="!previewUrl">
        <button
          type="button"
          class="fc-btn fc-btn-primary"
          :disabled="disabled || cameraState !== 'ready'"
          @click="capture"
        >
          拍照
        </button>
        <button v-if="allowUpload" type="button" class="fc-btn" :disabled="disabled" @click="triggerUpload">
          上传照片
        </button>
      </template>
      <template v-else>
        <button type="button" class="fc-btn fc-btn-primary" :disabled="disabled" @click="retake">
          重拍
        </button>
        <button v-if="allowUpload" type="button" class="fc-btn" :disabled="disabled" @click="triggerUpload">
          重新上传
        </button>
      </template>
    </div>

    <div v-if="liveness && livenessThumbUrls.length" class="fc-liveness-strip">
      <img v-for="(url, index) in livenessThumbUrls" :key="index" :src="url" :alt="'活体帧 ' + (index + 1)" />
      <span>{{ livenessFrameFiles.length }} 帧已采集</span>
    </div>

    <p v-if="uploadTip" class="fc-tip-error">{{ uploadTip }}</p>
    <!-- 上传照片兜底（隐藏的文件选择框）；登录场景通过 allowUpload=false 移除 -->
    <input
      v-if="allowUpload"
      ref="fileInput"
      class="fc-file-input"
      type="file"
      accept="image/*"
      :disabled="disabled"
      @change="onFileChange"
    />
  </div>
</template>

<script>
// 人脸采集组件：优先使用摄像头拍照，摄像头不可用时允许上传照片兜底。
// 不依赖任何后端接口，可单独渲染；采集完成通过 captured 事件抛出 File。
export default {
  name: 'FaceCapture',
  props: {
    // 组件标题
    title: {
      type: String,
      default: '人脸采集'
    },
    // 可选提示文案
    hint: {
      type: String,
      default: ''
    },
    // 禁用全部操作（例如提交中）
    disabled: {
      type: Boolean,
      default: false
    },
    // 是否允许上传本地照片；登录场景必须为 false，防止用别人照片登录
    allowUpload: {
      type: Boolean,
      default: true
    },
    // 是否启用多帧动作活体检测（登录场景使用）
    liveness: {
      type: Boolean,
      default: false
    },
    livenessFrameCount: {
      type: Number,
      default: 6
    }
  },
  emits: ['captured', 'cleared', 'frames-captured'],
  data() {
    return {
      // idle | starting | ready | error | unsupported
      cameraState: 'idle',
      cameraMessage: '',
      previewUrl: '',
      uploadTip: '',
      stream: null,
      isDestroyed: false,
      livenessBusy: false,
      livenessProgress: '',
      livenessFrameFiles: [],
      livenessThumbUrls: []
    }
  },
  mounted() {
    this.startCamera()
  },
  beforeUnmount() {
    this.isDestroyed = true
    // 组件卸载/关闭时停止所有 video track，释放摄像头
    this.stopCamera()
    this.revokePreview()
    this.revokeLivenessPreviews()
  },
  methods: {
    isCameraSupported() {
      if (typeof navigator === 'undefined' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        return false
      }
      // https / localhost 之外的页面无法访问摄像头
      if (typeof window !== 'undefined' && window.isSecureContext === false) {
        return false
      }
      return true
    },

    mapCameraError(error) {
      const name = error && error.name
      const suffix = this.allowUpload
        ? '，或上传照片完成采集'
        : '，或改用密码登录'
      if (name === 'NotAllowedError' || name === 'SecurityError') {
        return '摄像头权限被拒绝，请在浏览器设置中允许访问摄像头' + suffix
      }
      if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
        return '未检测到可用摄像头，请连接摄像头后重试' + suffix
      }
      if (name === 'NotReadableError' || name === 'TrackStartError') {
        return '摄像头被其他程序占用，请关闭占用程序后重试' + suffix
      }
      if (name === 'OverconstrainedError' || name === 'ConstraintNotSatisfiedError') {
        return '摄像头不支持所需分辨率' + suffix
      }
      return '摄像头打开失败，请检查设备与权限' + suffix
    },

    async startCamera() {
      this.uploadTip = ''
      if (!this.isCameraSupported()) {
        this.cameraState = 'unsupported'
        this.cameraMessage = this.allowUpload
          ? '当前页面无法访问摄像头（需 https 或 localhost 环境），请上传照片完成采集'
          : '当前页面无法访问摄像头（需 https 或 localhost 环境），请改用密码登录'
        return
      }
      this.cameraState = 'starting'
      this.cameraMessage = '正在打开摄像头...'
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            width: { ideal: 640 },
            height: { ideal: 480 },
            facingMode: 'user'
          },
          audio: false
        })
        // 打开过程中组件已被卸载：立即释放
        if (this.isDestroyed) {
          stream.getTracks().forEach((track) => track.stop())
          return
        }
        this.stream = stream
        await this.$nextTick()
        const video = this.$refs.video
        if (video) {
          video.srcObject = stream
          try {
            await video.play()
          } catch (e) {
            // autoplay + muted 一般可自动播放，个别浏览器需静默忽略
          }
        }
        this.cameraState = 'ready'
        this.cameraMessage = ''
      } catch (error) {
        if (this.isDestroyed) return
        this.cameraState = 'error'
        this.cameraMessage = this.mapCameraError(error)
      }
    },

    stopCamera() {
      if (this.stream && typeof this.stream.getTracks === 'function') {
        this.stream.getTracks().forEach((track) => {
          try {
            track.stop()
          } catch (e) {
            // ignore
          }
        })
      }
      this.stream = null
      const video = this.$refs.video
      if (video) {
        try {
          video.srcObject = null
        } catch (e) {
          // ignore
        }
      }
    },

    revokePreview() {
      if (this.previewUrl) {
        try {
          URL.revokeObjectURL(this.previewUrl)
        } catch (e) {
          // ignore
        }
        this.previewUrl = ''
      }
    },

    // 采集完成：保存缩略图并抛出 File
    setCapturedFile(file) {
      this.revokePreview()
      this.previewUrl = URL.createObjectURL(file)
      this.uploadTip = ''
      this.$emit('captured', file)
    },

    async grabFrame(filename) {
      const video = this.$refs.video
      if (!video || !video.videoWidth || !video.videoHeight) {
        throw new Error('画面尚未就绪，请稍后再试')
      }
      const canvas = document.createElement('canvas')
      canvas.width = video.videoWidth || 640
      canvas.height = video.videoHeight || 480
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        throw new Error(this.allowUpload ? '当前浏览器不支持画面截取，请上传照片' : '当前浏览器不支持画面截取，请重试')
      }
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
      let blob = null
      try {
        blob = await new Promise((resolve) => {
          canvas.toBlob((b) => resolve(b), 'image/jpeg', 0.85)
        })
      } catch (e) {
        blob = null
      }
      if (!blob) {
        throw new Error(this.allowUpload ? '拍照失败，请重试或上传照片' : '拍照失败，请重试')
      }
      return new File([blob], filename, {
        type: 'image/jpeg',
        lastModified: Date.now()
      })
    },

    async capture() {
      if (this.disabled || this.cameraState !== 'ready') return
      try {
        const file = await this.grabFrame('face-' + Date.now() + '.jpg')
        // 拍照后释放摄像头，避免一直占用
        this.stopCamera()
        this.setCapturedFile(file)
      } catch (error) {
        this.uploadTip = error.message || '拍照失败，请重试'
      }
    },

    sleep(ms) {
      return new Promise((resolve) => setTimeout(resolve, ms))
    },

    revokeLivenessPreviews() {
      for (const url of this.livenessThumbUrls) {
        try {
          URL.revokeObjectURL(url)
        } catch (e) {
          // ignore
        }
      }
      this.livenessThumbUrls = []
      this.livenessFrameFiles = []
    },

    async startLiveness() {
      if (this.disabled || this.livenessBusy) return
      if (this.cameraState !== 'ready') {
        this.uploadTip = '摄像头尚未就绪，请稍后再试'
        return
      }
      const total = Math.max(4, Math.min(8, Number(this.livenessFrameCount) || 6))
      this.livenessBusy = true
      this.livenessProgress = '准备采集...'
      this.uploadTip = ''
      this.revokePreview()
      this.revokeLivenessPreviews()
      this.livenessFrameFiles = []
      try {
        for (let i = 0; i < total; i += 1) {
          this.livenessProgress = '第 ' + (i + 1) + ' / ' + total + ' 帧：请缓慢左右转头'
          await this.sleep(i === 0 ? 250 : 320)
          if (this.isDestroyed) return
          const file = await this.grabFrame('liveness-' + Date.now() + '-' + i + '.jpg')
          this.livenessFrameFiles.push(file)
          this.livenessThumbUrls.push(URL.createObjectURL(file))
        }
        this.livenessProgress = ''
        this.stopCamera()
        this.previewUrl = this.livenessThumbUrls[0] || ''
        this.$emit('captured', this.livenessFrameFiles[0])
        this.$emit('frames-captured', this.livenessFrameFiles.slice())
      } catch (error) {
        this.uploadTip = error.message || '活体采集失败，请重试'
        this.livenessProgress = ''
      } finally {
        this.livenessBusy = false
      }
    },

    resetLiveness() {
      if (this.disabled || this.livenessBusy) return
      this.revokePreview()
      this.revokeLivenessPreviews()
      this.uploadTip = ''
      this.$emit('cleared')
      this.startCamera()
    },

    retake() {
      if (this.disabled) return
      if (this.liveness) {
        this.resetLiveness()
        return
      }
      this.revokePreview()
      this.$emit('cleared')
      this.startCamera()
    },

    triggerUpload() {
      if (this.disabled || !this.allowUpload) return
      const input = this.$refs.fileInput
      if (input) {
        // 重置 value，保证重复选择同一张照片也能触发 change
        input.value = ''
        input.click()
      }
    },

    validateFile(file) {
      if (!file) return '未选择照片'
      if (file.type && !file.type.startsWith('image/')) {
        return '请选择图片文件（jpg / png 等）'
      }
      if (file.size > 10 * 1024 * 1024) {
        return '图片大小不能超过 10MB'
      }
      return ''
    },

    onFileChange(event) {
      if (!this.allowUpload) return
      const input = event && event.target
      const file = input && input.files && input.files[0]
      if (!file) {
        if (input) input.value = ''
        return
      }
      const error = this.validateFile(file)
      if (error) {
        this.uploadTip = error
        input.value = ''
        return
      }
      // 上传照片时同样释放摄像头
      this.stopCamera()
      this.cameraState = 'idle'
      this.setCapturedFile(file)
      input.value = ''
    }
  }
}
</script>

<style scoped>
.face-capture {
  width: 100%;
  box-sizing: border-box;
}

.fc-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--foreground);
  margin-bottom: 8px;
}

.fc-hint {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--foreground-muted);
}

.fc-stage {
  position: relative;
  width: 100%;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border-radius: var(--radius-lg);
  background: hsl(var(--primary-h), 18%, 13%);
  border: 1px solid var(--border-light);
}

.fc-video {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  transform: scaleX(-1);
}

.fc-preview {
  position: absolute;
  inset: 0;
}

.fc-preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.fc-placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 20px 24px;
  text-align: center;
  background: hsl(var(--primary-h), 18%, 13%);
}

.fc-placeholder-icon {
  width: 40px;
  height: 40px;
  color: hsl(var(--primary-h), 40%, 62%);
  opacity: 0.9;
}

.fc-placeholder-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: hsl(0, 0%, 82%);
}

.fc-placeholder-tip {
  margin: 0;
  font-size: 12px;
  color: hsl(0, 0%, 62%);
}

.fc-liveness-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  text-align: center;
  background: rgba(8, 40, 34, 0.48);
  color: #fff;
  z-index: 2;
}
.fc-liveness-badge {
  padding: 4px 12px;
  border-radius: 999px;
  background: rgba(15, 157, 118, 0.92);
  font-size: 12px;
  font-weight: 600;
}
.fc-liveness-overlay p {
  margin: 0;
  padding: 0 20px;
  font-size: 13px;
  line-height: 1.6;
}
.fc-liveness-tip {
  align-self: center;
  font-size: 11px;
  color: var(--foreground-muted);
}
.fc-liveness-strip {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  overflow-x: auto;
}
.fc-liveness-strip img {
  width: 44px;
  height: 44px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid var(--border-light);
  transform: scaleX(-1);
}
.fc-liveness-strip span {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--foreground-muted);
}

.fc-actions {
  display: flex;
  gap: 10px;
  margin-top: 12px;
}

.fc-btn {
  flex: 1;
  padding: 9px 14px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md);
  background: var(--card);
  color: var(--foreground-regular);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  outline: none;
  white-space: nowrap;
}

.fc-btn:hover:not(:disabled) {
  border-color: var(--primary);
  color: var(--primary);
}

.fc-btn:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.fc-btn-primary {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--text-on-primary);
}

.fc-btn-primary:hover:not(:disabled) {
  background: var(--primary-hover);
  border-color: var(--primary-hover);
  color: var(--text-on-primary);
}

.fc-tip-error {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--danger);
}

.fc-file-input {
  display: none;
}
</style>
