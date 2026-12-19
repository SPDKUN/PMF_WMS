<template>
  <div class="ai-chat-page">
    <!-- 顶部工具栏：问答模式 + 知识库选择 -->
    <div class="chat-toolbar">
      <div class="toolbar-group">
        <span class="toolbar-label">模式</span>
        <select v-model="mode" class="toolbar-select" :disabled="loading">
          <option value="agent">Agent 任务</option>
          <option value="rag">RAG 知识库</option>
          <option value="graph">GraphRAG</option>
        </select>
      </div>

      <div class="toolbar-group" v-if="mode !== 'normal' && mode !== 'agent'">
        <span class="toolbar-label">知识库</span>
        <select v-model="selectedKbId" class="toolbar-select kb-select" :disabled="loading || kbLoading">
          <option v-if="kbList.length === 0" :value="null" disabled>
            {{ kbLoading ? '加载中...' : '暂无知识库' }}
          </option>
          <option v-for="kb in kbList" :key="kb.id" :value="kb.id">
            {{ kb.name }}（{{ kb.docCount }} 个文档）
          </option>
        </select>
        <button class="toolbar-link" @click="goKnowledge">管理知识库</button>
      </div>

      <div class="toolbar-spacer"></div>
      <span v-if="mode === 'agent'" class="toolbar-tip">
        Agent 任务：先查库存/批次，再布置任务 · 一键执行
      </span>
      <span v-else-if="mode !== 'normal'" class="toolbar-tip">
        {{ mode === 'graph' ? 'SSE 流式：检索 → 图谱扩展 → 生成回答' : 'SSE 流式：检索知识库 → 生成回答' }}
      </span>
    </div>

    <div v-if="mode !== 'agent'" class="chat-body">
      <!-- 对话区域 -->
      <div class="chat-messages" ref="chatContainer">
        <div v-if="messages.length === 0" class="chat-welcome">
          <div class="welcome-icon"><img src="/ai_image.webp" alt="AI" class="ai-avatar-img" style = "width:150px; height:auto;" /></div>
          <div class="welcome-text">
            {{ mode === 'normal' ? '您好！我是AI助手，有什么仓储管理问题可以帮您？' : '您好！我是知识库助手，可以基于知识库资料回答您的问题' }}
          </div>
          <div class="welcome-hint">
            {{ mode === 'normal' ? '您可以询问出入库、盘点、质检、批次管理等相关问题' : 'RAG 模式基于文档检索回答；GraphRAG 模式额外结合实体关系图谱' }}
          </div>
          <div v-if="mode !== 'normal'" class="welcome-feature">
            流式回答 · 步骤时间线 · 引用溯源 · {{ mode === 'graph' ? '图谱高亮 · ' : '' }}语音播报
          </div>
        </div>

        <div v-for="(msg, idx) in messages" :key="msg._id || idx" class="message-row" :class="msg.role === 'user' ? 'msg-right' : 'msg-left'">
          <!-- AI消息（左侧） -->
          <template v-if="msg.role === 'assistant'">
            <div class="avatar avatar-ai"><img src="/ai_image.webp" alt="AI" class="ai-avatar-img" /></div>
            <div class="msg-body">
              <div class="msg-nickname">
                AI助手
                <span v-if="msg.modeLabel" class="nickname-mode">{{ msg.modeLabel }}</span>
                <span v-if="msg.streaming" class="streaming-tag">生成中</span>
              </div>

              <!-- 步骤时间线：检索 →（图谱扩展）→ 生成 -->
              <div v-if="msg.steps && msg.steps.length" class="steps">
                <template v-for="(step, si) in msg.steps" :key="step.key">
                  <div class="step" :class="'step-' + step.status">
                    <span class="step-dot">
                      <span v-if="step.status === 'done'" class="step-symbol">✓</span>
                      <span v-else-if="step.status === 'error'" class="step-symbol">!</span>
                    </span>
                    <span class="step-label">{{ step.label }}</span>
                  </div>
                  <span v-if="si < msg.steps.length - 1" class="step-connector"></span>
                </template>
              </div>

              <!-- 回答气泡 -->
              <div class="msg-bubble msg-bubble-ai" :class="{ 'is-streaming': msg.streaming, 'is-error': msg.isError }">
                <span v-if="!msg.content && msg.streaming" class="thinking-dots">
                  正在思考<span></span><span></span><span></span>
                </span>
                <span v-else class="answer-text">{{ msg.content }}</span>
                <span v-if="msg.streaming && msg.content" class="type-cursor">▍</span>
              </div>

              <!-- GraphRAG 迷你图谱 -->
              <div v-if="msg.graphData && msg.graphData.nodes && msg.graphData.nodes.length" class="mini-graph-block">
                <div class="mini-graph-head">
                  <span class="mini-graph-tag">GraphRAG 图谱</span>
                  <span class="mini-graph-meta">{{ msg.graphData.nodes.length }} 实体 / {{ msg.graphData.links.length }} 关系</span>
                  <span v-if="matchedNames(msg).length" class="mini-graph-matched">命中：{{ matchedNames(msg).join('、') }}</span>
                </div>
                <div class="mini-graph" :data-msg-id="msg._id"></div>
                <div v-if="msg.graphData.context" class="mini-graph-context">{{ msg.graphData.context }}</div>
              </div>

              <!-- 旧版/无节点时的图谱命中文本 -->
              <div v-else-if="msg.graphInfo" class="graph-hit">
                <div class="graph-hit-header">
                  <span class="graph-hit-tag">图谱命中</span>
                  <span v-if="msg.graphInfo.nodeCount != null" class="graph-hit-count">
                    {{ msg.graphInfo.nodeCount }} 个实体 / {{ msg.graphInfo.edgeCount }} 条关系
                  </span>
                </div>
                <div v-if="msg.graphInfo.names && msg.graphInfo.names.length" class="graph-hit-names">
                  命中实体：{{ msg.graphInfo.names.join('、') }}
                </div>
                <div v-if="msg.graphInfo.context" class="graph-hit-context">{{ msg.graphInfo.context }}</div>
                <div v-if="msg.graphInfo.text" class="graph-hit-context">{{ msg.graphInfo.text }}</div>
              </div>

              <!-- RAG 引用卡片（点击展开右侧来源面板） -->
              <div v-if="msg.citations && msg.citations.length" class="citation-block">
                <div class="citation-title">
                  引用来源<span class="citation-hint">点击卡片查看原文</span>
                </div>
                <div class="citation-cards">
                  <button
                    v-for="(citation, ci) in msg.citations"
                    :key="ci"
                    type="button"
                    class="citation-card"
                    :class="{ active: sourcesPanel.visible && sourcesPanel.messageId === msg._id && sourcesPanel.activeIndex === ci }"
                    @click="openSources(msg, ci)"
                  >
                    <div class="citation-card-head">
                      <span class="citation-index">[{{ ci + 1 }}]</span>
                      <span class="citation-file" :title="citation.filename">{{ citation.filename }}</span>
                      <span v-if="citation.score != null" class="citation-score">{{ formatScore(citation.score) }}</span>
                    </div>
                    <div v-if="citation.text" class="citation-text">{{ citation.text }}</div>
                  </button>
                </div>
              </div>

              <!-- 回答操作：复制 / 导出 Markdown / 语音播报 -->
              <div v-if="msg.content && !msg.streaming" class="msg-actions">
                <button type="button" class="action-btn" @click="copyAnswer(msg)">复制</button>
                <button type="button" class="action-btn" @click="exportMarkdown(msg)">导出 Markdown</button>
                <button
                  type="button"
                  class="action-btn"
                  :class="{ speaking: speakingMessageId === msg._id }"
                  @click="speakAnswer(msg)"
                >
                  {{ speakingMessageId === msg._id ? '停止播报' : '语音播报' }}
                </button>
                <span v-if="msg.provider" class="msg-provider">provider: {{ msg.provider }}</span>
              </div>
            </div>
          </template>
          <!-- 用户消息（右侧） -->
          <template v-else>
            <div class="avatar avatar-user">{{ username.charAt(0) }}</div>
            <div class="msg-body msg-body-user">
              <div class="msg-nickname msg-nickname-right">{{ username }}</div>
              <div class="msg-bubble msg-bubble-user">{{ msg.content }}</div>
            </div>
          </template>
        </div>

        <!-- 普通问答加载中 -->
        <div v-if="loading && !streamingMessageId" class="message-row msg-left">
          <div class="avatar avatar-ai"><img src="/ai_image.webp" alt="AI" class="ai-avatar-img" /></div>
          <div class="msg-body">
            <div class="msg-nickname">AI助手</div>
            <div class="msg-bubble msg-bubble-ai typing-dots">
              <span></span><span></span><span></span>
            </div>
          </div>
        </div>
      </div>

      <!-- 右侧来源面板 -->
      <transition name="slide-fade">
        <aside v-if="sourcesPanel.visible" class="sources-panel">
          <div class="sources-panel-header">
            <div class="sources-panel-title">
              来源面板
              <span class="sources-panel-sub">{{ sourcesPanel.title }}</span>
            </div>
            <button type="button" class="panel-close" @click="closeSources">&times;</button>
          </div>
          <div class="sources-panel-body">
            <div
              v-for="(citation, ci) in sourcesPanel.citations"
              :key="ci"
              class="source-item"
              :class="{ active: sourcesPanel.activeIndex === ci }"
              @click="sourcesPanel.activeIndex = ci"
            >
              <div class="source-item-head">
                <span class="citation-index">[{{ ci + 1 }}]</span>
                <span class="source-item-file" :title="citation.filename">{{ citation.filename }}</span>
                <span v-if="citation.score != null" class="citation-score">{{ formatScore(citation.score) }}</span>
              </div>
              <div class="source-item-text">{{ citation.text || '（无片段内容）' }}</div>
              <div class="source-item-meta">
                <span v-if="citation.chunkId">chunk：{{ citation.chunkId }}</span>
              </div>
            </div>
            <div v-if="!sourcesPanel.citations.length" class="source-empty">暂无来源</div>
          </div>
        </aside>
      </transition>
    </div>

    <!-- Agent 任务模式 -->
    <div v-if="mode === 'agent'" class="agent-host">
      <AgentPanel embedded></AgentPanel>
    </div>

    <!-- 底部输入区 -->
    <div v-if="mode !== 'agent'" class="chat-input-bar">
      <div class="input-wrapper">
        <button
          type="button"
          class="voice-btn"
          :class="{ recording: voiceInputActive }"
          :disabled="!voiceInputSupported || loading"
          :title="voiceInputTip"
          @click="toggleVoiceInput"
        >
          <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="9" y="2" width="6" height="12" rx="3"></rect>
            <path d="M5 10v1a7 7 0 0 0 14 0v-1"></path>
            <line x1="12" y1="18" x2="12" y2="22"></line>
          </svg>
        </button>
        <input
          v-model="inputText"
          type="text"
          class="chat-input"
          :placeholder="inputPlaceholder"
          @keyup.enter="sendMessage"
        />
        <button v-if="loading && streamingMessageId" type="button" class="send-btn stop-btn" @click="stopStreaming">
          停止
        </button>
        <button v-else class="send-btn" @click="sendMessage" :disabled="loading || !inputText.trim()">
          发送
        </button>
      </div>
      <div v-if="voiceInputActive || voiceInputError" class="input-hint" :class="{ 'hint-recording': voiceInputActive }">
        {{ voiceInputActive ? '正在聆听，请说话……' : voiceInputError }}
      </div>
    </div>
  </div>
</template>

<script>
import { ElMessage } from 'element-plus'
import AgentPanel from '@/pages/agent/index.vue'
import request from '@/utils/request.js'
import {
  extractList, normalizeKb, normalizeCitations, normalizeGraph, normalizeGraphInfo, getErrorMessage
} from '@/utils/kb.js'

const CHAT_STORAGE_PREFIX = 'ai_chat_msg_'
const MAX_MINI_GRAPH_NODES = 120
const MAX_MINI_GRAPH_LINKS = 240

export default {
  name: 'AiChatPage',
  components: { AgentPanel },
  data() {
    return {
      messages: [],
      inputText: '',
      loading: false,
      username: '',
      sessionId: '',
      storageKey: '',
      // 问答模式：agent（默认，含普通问答）/ rag（RAG 知识库）/ graph（GraphRAG）
      mode: 'agent',
      // 知识库
      kbList: [],
      kbLoading: false,
      selectedKbId: null,
      // 流式状态
      streamingMessageId: null,
      // 右侧来源面板
      sourcesPanel: {
        visible: false,
        messageId: null,
        title: '',
        citations: [],
        activeIndex: 0
      },
      // 语音输入 / 播报
      voiceInputSupported: false,
      voiceInputActive: false,
      voiceInputError: '',
      speechSupported: false,
      speakingMessageId: null
    }
  },
  computed: {
    currentKbName() {
      const kb = this.kbList.find((item) => item.id === this.selectedKbId)
      return kb ? kb.name : ''
    },
    inputPlaceholder() {
      if (this.mode === 'normal') return '向AI助手提问，例如：查询今日入库单···'
      if (this.currentKbName) return '向「' + this.currentKbName + '」提问，例如：入库流程是怎样的？'
      return '请先在顶部选择知识库，再输入问题'
    },
    voiceInputTip() {
      if (!this.voiceInputSupported) return '当前浏览器不支持语音输入（建议使用 Chrome / Edge）'
      if (this.voiceInputActive) return '点击停止语音输入'
      return '语音输入'
    }
  },
  watch: {
    '$route.query.mode'(val) {
      if (val === 'normal') this.mode = 'agent'
      else if (['rag', 'graph', 'agent'].includes(val)) this.mode = val
    },
    mode(newMode) {
      // 切换到知识库模式时，默认选中第一个知识库
      if ((newMode === 'rag' || newMode === 'graph') && this.selectedKbId == null && this.kbList.length) {
        this.selectedKbId = this.kbList[0].id
      }
      this.$nextTick(() => this.scrollToBottom())
    }
  },
  created() {
    // 非响应式实例字段
    this.miniCharts = {}
    this.lastScrollTime = 0
    this.streamAbortController = null
    this.recognition = null
    this.speechTimer = null
    this.speechSupported = typeof window !== 'undefined' && 'speechSynthesis' in window
    this.initRecognition()
  },
  mounted() {
    this.loadUsername()
    this.sessionId = localStorage.getItem('ai_session_id') || '0'
    this.storageKey = CHAT_STORAGE_PREFIX + this.username + '_' + this.sessionId
    this.loadMessages()
    this.loadKbList()
    this.initFromRoute()
    window.addEventListener('resize', this.handleResize)
  },
  beforeUnmount() {
    window.removeEventListener('resize', this.handleResize)
    // 停止流式请求
    if (this.streamAbortController) {
      try { this.streamAbortController.abort() } catch (e) { /* ignore */ }
      this.streamAbortController = null
    }
    // 停止语音输入
    if (this.recognition) {
      try { this.recognition.onend = null; this.recognition.abort() } catch (e) { /* ignore */ }
      this.recognition = null
    }
    // 停止播报
    if (this.speechSupported) {
      try { window.speechSynthesis.cancel() } catch (e) { /* ignore */ }
    }
    if (this.speechTimer) {
      clearTimeout(this.speechTimer)
      this.speechTimer = null
    }
    // 销毁迷你图谱
    Object.keys(this.miniCharts).forEach((key) => {
      try { this.miniCharts[key].dispose() } catch (e) { /* ignore */ }
      delete this.miniCharts[key]
    })
  },
  methods: {
    // ==================== 基础 ====================
    newMessageId() {
      return Date.now().toString(36) + Math.random().toString(36).slice(2, 7)
    },

    loadUsername() {
      const stored = localStorage.getItem('userInfo')
      if (stored) {
        try {
          const user = JSON.parse(stored)
          this.username = user.username || '用户'
        } catch (e) {
          this.username = '用户'
        }
      } else {
        this.username = '用户'
      }
    },

    loadMessages() {
      try {
        const saved = localStorage.getItem(this.storageKey)
        if (saved) {
          const list = JSON.parse(saved)
          if (Array.isArray(list)) {
            list.forEach((msg) => {
              if (!msg || (msg.role !== 'assistant' && msg.role !== 'user')) return
              if (!msg._id) msg._id = this.newMessageId()
              // 上次异常关闭时残留的 streaming 状态复位，避免一直显示"生成中"
              if (msg.streaming) {
                msg.streaming = false
                if (Array.isArray(msg.steps)) {
                  msg.steps.forEach((step) => { if (step.status === 'running') step.status = 'done' })
                }
              }
            })
            this.messages = list
          }
          this.$nextTick(() => {
            this.scrollToBottom()
            this.messages.forEach((msg) => {
              if (msg.role === 'assistant' && msg.graphData && msg.graphData.nodes && msg.graphData.nodes.length) {
                this.renderMiniGraph(msg)
              }
            })
          })
        }
      } catch (e) { /* ignore */ }
    },

    saveMessages() {
      try {
        localStorage.setItem(this.storageKey, JSON.stringify(this.messages))
      } catch (e) { /* ignore */ }
    },

    scrollToBottom() {
      const el = this.$refs.chatContainer
      if (el) {
        el.scrollTop = el.scrollHeight
      }
    },

    touchScroll() {
      const now = Date.now()
      if (now - this.lastScrollTime > 120) {
        this.lastScrollTime = now
        this.scrollToBottom()
      }
    },

    getCssVar(name, fallback) {
      const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
      return value || fallback
    },

    formatScore(score) {
      const num = Number(score)
      if (Number.isNaN(num)) return ''
      return '相关度 ' + num.toFixed(2)
    },

    // 读取从知识库页 / 主页带过来的路由参数（kbId、mode、q）
    async initFromRoute() {
      const query = this.$route.query || {}
      const kbId = query.kbId
      const mode = query.mode
      const initialQ = query.q

      if (mode === 'normal') this.mode = 'agent'
      else if (mode === 'rag' || mode === 'graph' || mode === 'agent') this.mode = mode
      if (kbId !== undefined && kbId !== null && kbId !== '') {
        const parsed = Number(kbId)
        if (!Number.isNaN(parsed)) this.selectedKbId = parsed
      }
      if (initialQ || mode || (kbId !== undefined && kbId !== '')) {
        // 清除 URL 参数，防止刷新重复发送/重复预选
        this.$router.replace({ query: {} })
      }
      if (initialQ) {
        this.inputText = initialQ
        await this.$nextTick()
        this.sendMessage()
      }
    },

    async loadKbList() {
      this.kbLoading = true
      try {
        const res = await request.get('/kb/list')
        if (res && res.code === 200) {
          this.kbList = extractList(res.data).map(normalizeKb)
          if (this.kbList.length) {
            const exists = this.kbList.some((kb) => kb.id === this.selectedKbId)
            if (!exists) this.selectedKbId = this.kbList[0].id
          } else {
            this.selectedKbId = null
          }
        } else {
          console.warn('获取知识库列表失败:', res && res.msg)
        }
      } catch (error) {
        // 普通问答不依赖知识库，这里不打断用户
        console.warn('获取知识库列表失败:', error)
      } finally {
        this.kbLoading = false
      }
    },

    goKnowledge() {
      this.$router.push({ name: 'Knowledge' })
    },

    // ==================== 步骤时间线 ====================
    buildSteps(mode) {
      const steps = [{ key: 'retrieval', label: '检索知识库', status: 'running' }]
      if (mode === 'graph') steps.push({ key: 'graph', label: '图谱扩展', status: 'waiting' })
      steps.push({ key: 'generate', label: '生成回答', status: 'waiting' })
      return steps
    },

    stepByKey(msg, key) {
      if (!msg || !Array.isArray(msg.steps)) return null
      return msg.steps.find((step) => step.key === key) || null
    },

    markStepRunning(msg, key) {
      if (!msg || !Array.isArray(msg.steps)) return
      const index = msg.steps.findIndex((step) => step.key === key)
      if (index < 0) return
      msg.steps.forEach((step, i) => {
        if (i < index && step.status !== 'done' && step.status !== 'error') step.status = 'done'
      })
      if (msg.steps[index].status !== 'done' && msg.steps[index].status !== 'error') {
        msg.steps[index].status = 'running'
      }
    },

    markStepDone(msg, key) {
      if (!msg || !Array.isArray(msg.steps)) return
      const index = msg.steps.findIndex((step) => step.key === key)
      if (index < 0) return
      msg.steps.forEach((step, i) => {
        if (i <= index && step.status !== 'error') step.status = 'done'
      })
    },

    finishAllSteps(msg) {
      if (!msg || !Array.isArray(msg.steps)) return
      msg.steps.forEach((step) => {
        if (step.status !== 'error') step.status = 'done'
      })
    },

    failRunningSteps(msg) {
      if (!msg || !Array.isArray(msg.steps)) return
      msg.steps.forEach((step) => {
        if (step.status === 'running') step.status = 'error'
      })
    },

    updateStepFromStage(msg, stage, status, label) {
      const keyMap = {
        retrieval: 'retrieval', retrieve: 'retrieval', search: 'retrieval',
        graph: 'graph', expand: 'graph', graph_expand: 'graph',
        generate: 'generate', generation: 'generate', answer: 'generate'
      }
      const key = keyMap[String(stage || '').toLowerCase()]
      if (!key) return
      const step = this.stepByKey(msg, key)
      if (!step) return
      if (label) step.label = String(label)
      if (status === 'done') {
        this.markStepDone(msg, key)
      } else if (status === 'error') {
        step.status = 'error'
      } else {
        this.markStepRunning(msg, key)
      }
    },

    // ==================== 发送消息 ====================
    async sendMessage() {
      const text = this.inputText.trim()
      if (!text || this.loading) return

      const useKb = this.mode !== 'normal'
      if (useKb && this.selectedKbId == null) {
        ElMessage.warning('请先在顶部选择知识库')
        return
      }

      // 添加用户消息
      this.messages.push({ role: 'user', content: text, _id: this.newMessageId() })
      this.inputText = ''
      this.saveMessages()
      this.$nextTick(() => this.scrollToBottom())

      // 构建历史对话（不含刚添加的这条）
      const history = this.messages.slice(0, -1).map((m) => ({
        role: m.role,
        content: m.content
      }))

      this.loading = true

      // 普通问答：保留原 /ai/chat 逻辑
      if (!useKb) {
        try {
          await this.sendNormalMessage(text, history)
        } catch (e) {
          this.messages.push({
            role: 'assistant',
            content: await getErrorMessage(e, '网络异常，请检查连接后重试'),
            _id: this.newMessageId()
          })
        }
        this.loading = false
        this.saveMessages()
        this.$nextTick(() => this.scrollToBottom())
        return
      }

      // RAG / GraphRAG：创建流式助手消息，先渲染时间线
      const assistantMsg = {
        _id: this.newMessageId(),
        role: 'assistant',
        content: '',
        streaming: true,
        isError: false,
        modeLabel: this.mode === 'graph' ? 'GraphRAG' : 'RAG',
        kbName: this.currentKbName,
        provider: '',
        citations: [],
        steps: this.buildSteps(this.mode)
      }
      this.messages.push(assistantMsg)
      // 关键：拿到数组中的响应式代理，后续对 content / steps 的流式修改才能触发视图更新
      const msgRef = this.messages[this.messages.length - 1]
      this.streamingMessageId = msgRef._id
      this.saveMessages()
      this.$nextTick(() => this.scrollToBottom())

      try {
        await this.streamKbMessage(text, history, msgRef)
      } catch (e) {
        console.error('流式问答失败:', e)
        if (!msgRef.content && !msgRef.done) {
          // 流式不可用（fetch 网络错误 / SSE 不兼容）→ 非流式回退
          await this.sendKbMessageFallback(text, history, msgRef)
        } else {
          this.appendStreamError(msgRef, await getErrorMessage(e, '连接中断，回答可能不完整'))
        }
      } finally {
        msgRef.streaming = false
        this.streamingMessageId = null
        this.loading = false
        this.saveMessages()
        this.$nextTick(() => this.scrollToBottom())
      }
    },

    // 普通问答（原逻辑）
    async sendNormalMessage(text, history) {
      const res = await request.post('/ai/chat', {
        question: text,
        history: history
      })
      if (res.code === 200) {
        this.messages.push({ role: 'assistant', content: res.data, _id: this.newMessageId() })
      } else {
        this.messages.push({ role: 'assistant', content: res.msg || 'AI回复失败，请重试', _id: this.newMessageId() })
      }
    },

    // RAG / GraphRAG 流式问答：fetch + SSE
    async streamKbMessage(question, history, assistantMsg) {
      if (typeof fetch !== 'function') {
        await this.sendKbMessageFallback(question, history, assistantMsg)
        return
      }
      const token = localStorage.getItem('token') || ''
      const modeParam = this.mode === 'graph' ? 'graph' : 'rag'
      const url = '/api/kb/' + this.selectedKbId + '/chat/stream?question=' + encodeURIComponent(question) + '&mode=' + modeParam
      const controller = typeof AbortController !== 'undefined' ? new AbortController() : null
      this.streamAbortController = controller

      let response
      try {
        response = await fetch(url, {
          method: 'GET',
          headers: {
            'Accept': 'text/event-stream',
            'Authorization': token ? 'Bearer ' + token : ''
          },
          signal: controller ? controller.signal : undefined,
          cache: 'no-store',
          credentials: 'same-origin'
        })
      } catch (e) {
        if (e && e.name === 'AbortError') {
          assistantMsg.streaming = false
          return
        }
        throw e
      }

      const contentType = (response.headers.get('content-type') || '').toLowerCase()
      if (!response.ok) {
        let serverMsg = ''
        try {
          const txt = await response.text()
          const json = JSON.parse(txt)
          serverMsg = json.msg || json.message || ''
        } catch (e) { /* ignore */ }
        // 404 / 5xx：SSE 接口尚未就绪或异常，尝试非流式回退
        if (response.status === 404 || response.status >= 500) {
          await this.sendKbMessageFallback(question, history, assistantMsg)
          return
        }
        this.finalizeStreamError(assistantMsg, serverMsg || ('知识库问答服务异常（HTTP ' + response.status + '）'))
        return
      }
      // 后端未实现 SSE（返回 JSON / HTML），自动非流式回退
      if (contentType.indexOf('text/event-stream') < 0) {
        await this.sendKbMessageFallback(question, history, assistantMsg)
        return
      }
      try {
        await this.consumeSse(response, assistantMsg)
      } catch (e) {
        if (e && e.name === 'AbortError') {
          assistantMsg.content += assistantMsg.content ? '\n\n（已停止生成）' : '（已停止生成）'
          assistantMsg.streaming = false
          this.failRunningSteps(assistantMsg)
          return
        }
        throw e
      }
    },

    // 解析 text/event-stream
    async consumeSse(response, assistantMsg) {
      if (!response.body || typeof response.body.getReader !== 'function') {
        // 环境不支持流式 body：一次性读完再解析
        const text = await response.text()
        const normalized = text.replace(/\r\n/g, '\n')
        const blocks = normalized.split('\n\n')
        blocks.forEach((block) => {
          if (block.trim()) this.parseSseBlock(block, assistantMsg)
        })
        this.finalizeAfterStream(assistantMsg)
        return
      }
      const reader = response.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let buffer = ''
      let eventCount = 0
      try {
        while (true) {
          const chunk = await reader.read()
          if (chunk.done) break
          buffer = (buffer + decoder.decode(chunk.value, { stream: true })).replace(/\r\n/g, '\n')
          let sep = buffer.indexOf('\n\n')
          while (sep >= 0) {
            const block = buffer.slice(0, sep)
            buffer = buffer.slice(sep + 2)
            if (block.trim()) {
              this.parseSseBlock(block, assistantMsg)
              eventCount += 1
            }
            if (assistantMsg._streamError) break
            sep = buffer.indexOf('\n\n')
          }
          if (assistantMsg._streamError) break
        }
        if (buffer.trim()) {
          this.parseSseBlock(buffer, assistantMsg)
          eventCount += 1
        }
      } finally {
        try { if (reader.releaseLock) reader.releaseLock() } catch (e) { /* ignore */ }
      }
      if (!eventCount && !assistantMsg.done && !assistantMsg._streamError) {
        // 空流：交给上层回退到非流式
        throw new Error('empty-stream')
      }
      this.finalizeAfterStream(assistantMsg)
    },

    parseSseBlock(block, assistantMsg) {
      const lines = String(block).split(/\r?\n/)
      let eventName = 'message'
      const dataLines = []
      lines.forEach((line) => {
        if (!line || line.startsWith(':')) return
        const colon = line.indexOf(':')
        const field = colon >= 0 ? line.slice(0, colon) : line
        let value = colon >= 0 ? line.slice(colon + 1) : ''
        if (value.startsWith(' ')) value = value.slice(1)
        if (field === 'event') eventName = value
        else if (field === 'data') dataLines.push(value)
      })
      if (!dataLines.length) return
      const dataText = dataLines.join('\n')
      let data = dataText
      try { data = JSON.parse(dataText) } catch (e) { data = dataText }
      this.applySseEvent(eventName, data, assistantMsg)
    },

    applySseEvent(eventName, data, msg) {
      const payload = data && typeof data === 'object' ? data : {}
      switch (eventName) {
        case 'stage': {
          this.updateStepFromStage(msg, payload.stage || payload.name, payload.status || 'running', payload.label)
          this.touchScroll()
          break
        }
        case 'retrieval': {
          const results = Array.isArray(payload.results) ? payload.results : (Array.isArray(data) ? data : [])
          if (results.length) {
            msg.retrievalResults = normalizeCitations(results)
            if (!msg.citations || !msg.citations.length) msg.citations = msg.retrievalResults
          }
          this.markStepDone(msg, 'retrieval')
          this.touchScroll()
          break
        }
        case 'graph': {
          const raw = data && typeof data === 'object' ? data : {}
          const normalized = normalizeGraph(raw)
          if (normalized.nodes.length) {
            msg.graphData = {
              nodes: normalized.nodes.slice(0, MAX_MINI_GRAPH_NODES),
              links: normalized.links.slice(0, MAX_MINI_GRAPH_LINKS),
              matched: Array.isArray(raw.matched) ? raw.matched : [],
              context: typeof raw.context === 'string' ? raw.context : ''
            }
            this.markStepDone(msg, 'graph')
            this.$nextTick(() => this.renderMiniGraph(msg))
          }
          const info = normalizeGraphInfo(raw)
          if (info) msg.graphInfo = info
          this.touchScroll()
          break
        }
        case 'token': {
          const text = typeof data === 'string' ? data : (payload.text != null ? String(payload.text) : '')
          if (text) {
            this.markStepRunning(msg, 'generate')
            msg.content += text
            this.touchScroll()
          }
          break
        }
        case 'done': {
          msg.done = true
          if (payload.answer != null && String(payload.answer).length) {
            msg.content = String(payload.answer)
          }
          if (payload.provider) msg.provider = payload.provider
          if (Array.isArray(payload.citations) && payload.citations.length) {
            msg.citations = normalizeCitations(payload.citations)
            // 若右侧来源面板正打开该消息，同步最终引用
            if (this.sourcesPanel.visible && this.sourcesPanel.messageId === msg._id) {
              this.sourcesPanel.citations = msg.citations
              this.sourcesPanel.activeIndex = Math.min(this.sourcesPanel.activeIndex, msg.citations.length - 1)
            }
          }
          if (payload.mode) msg.serverMode = payload.mode
          if (payload.sessionId) msg.serverSessionId = payload.sessionId
          this.finishAllSteps(msg)
          msg.streaming = false
          this.saveMessages()
          this.$nextTick(() => {
            this.renderMiniGraph(msg)
            this.scrollToBottom()
          })
          break
        }
        case 'error': {
          const errMsg = payload.msg || payload.message || (typeof data === 'string' ? data : '') || '知识库问答失败'
          msg.isError = true
          msg._streamError = true
          msg.content = msg.content ? msg.content + '\n\n⚠ ' + errMsg : '⚠ ' + errMsg
          msg.streaming = false
          this.failRunningSteps(msg)
          this.saveMessages()
          break
        }
        default: {
          // 兼容没有 event 行、data 直接是文本片段的服务端
          if (typeof data === 'string' && data) {
            this.markStepRunning(msg, 'generate')
            msg.content += data
            this.touchScroll()
          }
          break
        }
      }
    },

    finalizeAfterStream(msg) {
      if (msg._streamError) {
        msg.isError = true
        this.failRunningSteps(msg)
      } else if (msg.done || msg.content) {
        this.finishAllSteps(msg)
      } else {
        msg.isError = true
        if (!msg.content) msg.content = '知识库问答未返回内容，请稍后重试'
        this.failRunningSteps(msg)
      }
      msg.streaming = false
      delete msg._streamError
    },

    appendStreamError(msg, message) {
      msg.isError = true
      msg.content = msg.content ? msg.content + '\n\n⚠ ' + message : '⚠ ' + message
      msg.streaming = false
      this.failRunningSteps(msg)
    },

    finalizeStreamError(msg, message) {
      msg.isError = true
      msg.content = message
      msg.streaming = false
      this.failRunningSteps(msg)
    },

    // 非流式回退：POST /kb/{kbId}/chat
    async sendKbMessageFallback(question, history, assistantMsg) {
      const modeLabel = this.mode === 'graph' ? 'GraphRAG' : 'RAG'
      try {
        const res = await request.post(
          '/kb/' + this.selectedKbId + '/chat',
          {
            question: question,
            mode: this.mode === 'graph' ? 'graph' : 'rag',
            history: history
          },
          { timeout: 120000 }
        )
        if (!res || res.code !== 200) {
          this.finalizeStreamError(assistantMsg, (res && res.msg) || '知识库问答失败，请重试')
          return
        }
        const data = res.data || {}
        assistantMsg.content = data.answer || data.content || data.reply || '（未返回回答内容）'
        assistantMsg.provider = data.provider || ''
        assistantMsg.modeLabel = modeLabel
        assistantMsg.citations = normalizeCitations(data.citations)
        if (this.sourcesPanel.visible && this.sourcesPanel.messageId === assistantMsg._id) {
          this.sourcesPanel.citations = assistantMsg.citations
          this.sourcesPanel.activeIndex = Math.min(this.sourcesPanel.activeIndex, Math.max(0, assistantMsg.citations.length - 1))
        }
        const rawGraph = data.graph
        if (rawGraph && typeof rawGraph === 'object') {
          const normalized = normalizeGraph(rawGraph)
          if (normalized.nodes.length) {
            assistantMsg.graphData = {
              nodes: normalized.nodes.slice(0, MAX_MINI_GRAPH_NODES),
              links: normalized.links.slice(0, MAX_MINI_GRAPH_LINKS),
              matched: Array.isArray(rawGraph.matched) ? rawGraph.matched : [],
              context: typeof rawGraph.context === 'string' ? rawGraph.context : ''
            }
          }
          const info = normalizeGraphInfo(rawGraph)
          if (info) assistantMsg.graphInfo = info
        }
        assistantMsg.done = true
        this.finishAllSteps(assistantMsg)
        this.$nextTick(() => this.renderMiniGraph(assistantMsg))
      } catch (e) {
        this.finalizeStreamError(assistantMsg, await getErrorMessage(e, '知识库服务暂不可用，请稍后重试'))
      } finally {
        assistantMsg.streaming = false
      }
    },

    stopStreaming() {
      if (this.streamAbortController) {
        try { this.streamAbortController.abort() } catch (e) { /* ignore */ }
        this.streamAbortController = null
      }
    },

    // ==================== 迷你图谱 ====================
    matchedNames(msg) {
      if (!msg || !msg.graphData || !Array.isArray(msg.graphData.matched)) return []
      const names = []
      msg.graphData.matched.forEach((item) => {
        if (item == null) return
        const name = typeof item === 'string' ? item : (item.name || item.label || '')
        if (name && names.indexOf(String(name)) < 0 && names.length < 8) names.push(String(name))
      })
      return names
    },

    async renderMiniGraph(msg) {
      if (!msg || !msg.graphData || !Array.isArray(msg.graphData.nodes) || !msg.graphData.nodes.length) return
      await this.$nextTick()
      const selector = '.mini-graph[data-msg-id="' + msg._id + '"]'
      const el = document.querySelector(selector)
      if (!el) return
      try {
        const echarts = await import('echarts')
        if (this.miniCharts[msg._id]) {
          try { this.miniCharts[msg._id].dispose() } catch (e) { /* ignore */ }
          delete this.miniCharts[msg._id]
        }
        const chart = echarts.init(el)
        this.miniCharts[msg._id] = chart

        const nodes = msg.graphData.nodes
        const links = msg.graphData.links || []
        const matchedSet = new Set()
        ;(msg.graphData.matched || []).forEach((item) => {
          if (item == null) return
          if (typeof item === 'string') { matchedSet.add(item); return }
          if (item.name) matchedSet.add(String(item.name))
          if (item.id != null) matchedSet.add(String(item.id))
        })
        const categories = []
        nodes.forEach((node) => {
          if (categories.indexOf(node.category) < 0) categories.push(node.category)
        })
        const palette = ['#10b981', '#5b8ff9', '#b6a2de', '#f59e0b', '#ef4444', '#14b8a6', '#8b5cf6', '#f97316']
        const categoryIndex = new Map(categories.map((name, index) => [name, index]))
        const textColor = this.getCssVar('--foreground-regular', '#666')
        const hasMatched = matchedSet.size > 0

        const chartNodes = nodes.map((node) => {
          const idx = categoryIndex.get(node.category) || 0
          const matched = matchedSet.has(String(node.name)) || matchedSet.has(String(node.id))
          return {
            id: String(node.id),
            name: node.name,
            category: idx,
            value: node.value,
            symbolSize: matched ? 22 : 14,
            itemStyle: {
              color: matched ? '#f59e0b' : palette[idx % palette.length],
              borderColor: matched ? '#b45309' : 'transparent',
              borderWidth: matched ? 2 : 0,
              opacity: hasMatched && !matched ? 0.5 : 1
            }
          }
        })
        const chartLinks = links.map((link) => ({
          source: link.source,
          target: link.target,
          value: link.value
        }))

        chart.setOption({
          animationDuration: 500,
          tooltip: {
            backgroundColor: 'rgba(255,255,255,0.95)',
            borderColor: '#d1d5db',
            textStyle: { color: '#333', fontSize: 12 },
            formatter: (params) => {
              if (params.dataType === 'edge') return '关系权重：' + params.data.value
              const node = params.data
              const category = categories[node.category] || '实体'
              return node.name + '<br/>类型：' + category + (node.value != null ? '<br/>权重：' + node.value : '')
            }
          },
          series: [{
            type: 'graph',
            layout: 'force',
            roam: false,
            draggable: false,
            force: { repulsion: 90, edgeLength: [30, 70], gravity: 0.15 },
            edgeSymbol: ['none', 'arrow'],
            edgeSymbolSize: 4,
            lineStyle: { color: 'source', opacity: 0.4, width: 1 },
            label: { show: true, position: 'right', fontSize: 10, color: textColor, formatter: '{b}' },
            categories: categories.map((name, index) => ({
              name: name,
              itemStyle: { color: palette[index % palette.length] }
            })),
            data: chartNodes,
            links: chartLinks,
            emphasis: { focus: 'adjacency', lineStyle: { width: 2, opacity: 0.9 } }
          }]
        })
      } catch (e) {
        console.warn('迷你图谱渲染失败:', e)
      }
    },

    handleResize() {
      Object.keys(this.miniCharts).forEach((key) => {
        const chart = this.miniCharts[key]
        if (chart) {
          try { chart.resize() } catch (e) { /* ignore */ }
        }
      })
    },

    // ==================== 引用来源面板 ====================
    openSources(msg, index) {
      this.sourcesPanel = {
        visible: true,
        messageId: msg._id,
        title: msg.modeLabel || 'AI 回答',
        citations: msg.citations || [],
        activeIndex: index || 0
      }
    },

    closeSources() {
      this.sourcesPanel.visible = false
    },

    // ==================== 复制 / 导出 / 语音 ====================
    buildAnswerMarkdown(msg) {
      let index = -1
      this.messages.forEach((item, i) => {
        if (item._id === msg._id) index = i
      })
      let question = ''
      for (let i = index - 1; i >= 0; i -= 1) {
        if (this.messages[i].role === 'user') {
          question = this.messages[i].content
          break
        }
      }
      const lines = []
      lines.push('## ' + (question || 'AI 回答'))
      lines.push('')
      lines.push('- 模式：' + (msg.modeLabel || '普通问答'))
      if (msg.kbName) lines.push('- 知识库：' + msg.kbName)
      if (msg.provider) lines.push('- 生成方式：' + msg.provider)
      lines.push('')
      lines.push(msg.content || '')
      if (msg.graphData && msg.graphData.nodes && msg.graphData.nodes.length) {
        lines.push('')
        lines.push('**图谱命中**：' + (this.matchedNames(msg).join('、') || (msg.graphData.nodes.length + ' 个实体 / ' + (msg.graphData.links || []).length + ' 条关系')))
        if (msg.graphData.context) lines.push('> ' + msg.graphData.context)
      }
      if (msg.citations && msg.citations.length) {
        lines.push('')
        lines.push('**引用来源**：')
        msg.citations.forEach((citation, i) => {
          lines.push((i + 1) + '. ' + (citation.filename || '未命名文档') + (citation.score != null ? '（相关度 ' + Number(citation.score).toFixed(2) + '）' : ''))
          if (citation.text) lines.push('   > ' + String(citation.text).replace(/\n/g, ' '))
        })
      }
      lines.push('')
      lines.push('> 导出时间：' + new Date().toLocaleString('zh-CN'))
      return lines.join('\n')
    },

    async copyAnswer(msg) {
      const text = this.buildAnswerMarkdown(msg)
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text)
          ElMessage.success('已复制到剪贴板')
          return
        }
        throw new Error('clipboard unavailable')
      } catch (e) {
        // 兼容非安全上下文 / 无剪贴板权限
        try {
          const textarea = document.createElement('textarea')
          textarea.value = text
          textarea.style.position = 'fixed'
          textarea.style.opacity = '0'
          document.body.appendChild(textarea)
          textarea.select()
          const ok = document.execCommand('copy')
          document.body.removeChild(textarea)
          if (ok) ElMessage.success('已复制到剪贴板')
          else ElMessage.warning('复制失败，请手动选择文本')
        } catch (e2) {
          ElMessage.warning('复制失败，请手动选择文本')
        }
      }
    },

    exportMarkdown(msg) {
      const text = this.buildAnswerMarkdown(msg)
      const now = new Date()
      const pad = (num) => (num < 10 ? '0' + num : '' + num)
      const name = 'ai-answer-' + now.getFullYear() + pad(now.getMonth() + 1) + pad(now.getDate()) + '-' + pad(now.getHours()) + pad(now.getMinutes()) + pad(now.getSeconds()) + '.md'
      try {
        const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' })
        const url = URL.createObjectURL(blob)
        const link = document.createElement('a')
        link.href = url
        link.download = name
        document.body.appendChild(link)
        link.click()
        document.body.removeChild(link)
        setTimeout(() => URL.revokeObjectURL(url), 1000)
        ElMessage.success('已导出 Markdown')
      } catch (e) {
        ElMessage.warning('导出失败，请稍后重试')
      }
    },

    initRecognition() {
      const SpeechRecognition = typeof window !== 'undefined'
        ? (window.SpeechRecognition || window.webkitSpeechRecognition)
        : null
      this.voiceInputSupported = !!SpeechRecognition
      if (!SpeechRecognition) return
      try {
        const recognition = new SpeechRecognition()
        recognition.lang = 'zh-CN'
        recognition.continuous = false
        recognition.interimResults = true
        recognition.maxAlternatives = 1
        recognition.onresult = (event) => {
          let transcript = ''
          for (let i = event.resultIndex; i < event.results.length; i += 1) {
            transcript += event.results[i][0].transcript
          }
          if (transcript.trim()) this.inputText = transcript.trim()
        }
        recognition.onerror = (event) => {
          const code = event && event.error
          if (code === 'no-speech') {
            this.voiceInputError = '没有听到声音，请重试'
          } else if (code === 'not-allowed' || code === 'service-not-allowed') {
            this.voiceInputError = '麦克风权限被拒绝，请在浏览器设置中允许'
          } else if (code === 'aborted') {
            this.voiceInputError = ''
          } else {
            this.voiceInputError = '语音识别失败（' + (code || 'unknown') + '）'
          }
          this.voiceInputActive = false
        }
        recognition.onend = () => {
          this.voiceInputActive = false
        }
        this.recognition = recognition
      } catch (e) {
        this.voiceInputSupported = false
      }
    },

    toggleVoiceInput() {
      if (!this.voiceInputSupported || !this.recognition) {
        ElMessage.info('当前浏览器不支持语音输入（建议使用 Chrome / Edge）')
        return
      }
      if (this.voiceInputActive) {
        try { this.recognition.stop() } catch (e) { /* ignore */ }
        this.voiceInputActive = false
        return
      }
      this.voiceInputError = ''
      try {
        this.recognition.start()
        this.voiceInputActive = true
      } catch (e) {
        this.voiceInputActive = false
        // 可能已经在识别中（InvalidStateError），尝试停止后重试一次
        if (e && e.name === 'InvalidStateError') {
          try { this.recognition.stop() } catch (e2) { /* ignore */ }
          ElMessage.warning('语音识别正在启动，请稍后再试')
        } else {
          ElMessage.warning('语音输入启动失败：' + (e && e.message ? e.message : '未知错误'))
        }
      }
    },

    speakAnswer(msg) {
      if (!this.speechSupported) {
        ElMessage.info('当前浏览器不支持语音播报')
        return
      }
      // 再次点击同一条：停止播报
      if (this.speakingMessageId === msg._id) {
        try { window.speechSynthesis.cancel() } catch (e) { /* ignore */ }
        this.speakingMessageId = null
        if (this.speechTimer) { clearTimeout(this.speechTimer); this.speechTimer = null }
        return
      }
      try {
        window.speechSynthesis.cancel()
        const text = (msg.content || '').replace(/⚠/g, '')
        if (!text.trim()) {
          ElMessage.info('该回答没有可播报的内容')
          return
        }
        const utterance = new SpeechSynthesisUtterance(text)
        utterance.lang = 'zh-CN'
        utterance.rate = 1
        utterance.onend = () => {
          if (this.speakingMessageId === msg._id) this.speakingMessageId = null
          if (this.speechTimer) { clearTimeout(this.speechTimer); this.speechTimer = null }
        }
        utterance.onerror = () => {
          if (this.speakingMessageId === msg._id) this.speakingMessageId = null
          if (this.speechTimer) { clearTimeout(this.speechTimer); this.speechTimer = null }
        }
        this.speakingMessageId = msg._id
        window.speechSynthesis.speak(utterance)
        // 兜底：部分环境 onend 不触发
        if (this.speechTimer) clearTimeout(this.speechTimer)
        this.speechTimer = setTimeout(() => { this.speakingMessageId = null }, 60000)
      } catch (e) {
        this.speakingMessageId = null
        ElMessage.warning('语音播报失败，请稍后重试')
      }
    }
  }
}
</script>
<style scoped>
.welcome-card .greeting{color:var(--foreground);letter-spacing:-.3px;margin-bottom:6px;font-size:26px;font-weight:700}
.welcome-card .sub-greeting{color:var(--foreground-muted);margin-bottom:18px;font-size:14px}
.welcome-card .status-row{flex-wrap:wrap;gap:32px;margin-bottom:18px;display:flex}
.welcome-card .status-item{color:var(--foreground-regular);align-items:center;gap:8px;font-size:14px;display:flex}
.welcome-card .status-item .el-icon{color:var(--primary);font-size:18px}
.welcome-card .status-item .num{color:var(--foreground);font-size:18px;font-weight:700}
.welcome-card .ai-input-area{border:1px solid var(--input-border);border-radius:var(--radius-lg);background:var(--background-deep);align-items:center;padding:4px 6px 4px 16px;transition:all .2s;display:flex}
.welcome-card .ai-input-area:focus-within{border-color:var(--primary);box-shadow:0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 20%);background:var(--card)}
.welcome-card .ai-input-area input{color:var(--foreground);background:0 0;border:none;outline:none;flex:1;min-width:0;padding:8px 0;font-size:14px}
.welcome-card .ai-input-area input::placeholder{color:var(--foreground-placeholder)}
.welcome-card .ai-input-area .ai-icon{color:var(--primary);margin-right:8px;font-size:18px}
.welcome-card .ai-input-area .send-btn{background:var(--primary);border-radius:var(--radius-md);color:var(--text-on-primary);cursor:pointer;border:none;align-items:center;gap:6px;padding:8px 20px;font-size:13px;font-weight:600;transition:all .2s;display:flex}
.welcome-card .ai-input-area .send-btn:hover:not(:disabled){background:var(--primary-hover);box-shadow:var(--shadow-sm)}
.welcome-card .ai-input-area .send-btn:disabled{background:hsl(var(--primary-h), 50%, 70%);cursor:not-allowed}
.welcome-card .quick-actions{flex-wrap:wrap;gap:10px;margin-top:16px;display:flex}
@media (width<=768px){.welcome-card .greeting{font-size:20px}
.welcome-card .status-row{gap:16px}
.welcome-card .ai-input-area{border:1px solid var(--input-border);border-radius:var(--radius-lg);flex-wrap:wrap;padding:6px}
.welcome-card .ai-input-area input{width:100%;margin-bottom:6px;padding:8px 0}
.welcome-card .ai-input-area .send-btn{justify-content:center;width:100%}
.welcome-card .ai-input-area .ai-icon{display:none}}
.ai-chat-page{background:var(--card);border-radius:var(--radius-xl);border:1px solid var(--border-light);height:calc(100vh - 150px);box-shadow:var(--shadow-sm);flex-direction:column;display:flex;overflow:hidden}
.chat-toolbar{background:var(--background-deep);border-bottom:1px solid var(--border-light);flex-wrap:wrap;flex-shrink:0;align-items:center;gap:14px;padding:10px 20px;display:flex}
.toolbar-group{align-items:center;gap:6px;display:flex}
.toolbar-label{color:var(--foreground-muted);white-space:nowrap;font-size:12px}
.toolbar-select{border:1px solid var(--input-border);border-radius:var(--radius-md);background:var(--card);height:30px;color:var(--foreground);cursor:pointer;outline:none;max-width:200px;padding:0 24px 0 10px;font-size:13px;transition:all .2s}
.toolbar-select:focus{border-color:var(--primary);box-shadow:0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 20%)}
.toolbar-select:disabled{cursor:not-allowed;opacity:.7}
.toolbar-link{color:var(--primary);cursor:pointer;border-radius:var(--radius-sm);white-space:nowrap;background:0 0;border:none;padding:4px 6px;font-size:12px}
.toolbar-link:hover{background:var(--primary-bg)}
.toolbar-spacer{flex:1}
.toolbar-tip{color:var(--foreground-muted);white-space:nowrap;font-size:12px}
.chat-messages{flex-direction:column;flex:1;gap:18px;min-width:0;padding:24px;display:flex;overflow-y:auto}
.chat-welcome{text-align:center;padding:60px 20px}
.welcome-text{color:var(--foreground);margin-bottom:8px;font-size:18px;font-weight:500}
.welcome-hint{color:var(--foreground-muted);font-size:13px}
.welcome-feature{color:var(--primary);margin-top:10px;font-size:12px}
.msg-left{flex-direction:row}
.msg-right{flex-direction:row-reverse}
.msg-body{flex-direction:column;gap:4px;min-width:0;max-width:65%;display:flex}
.msg-body-user{align-items:flex-end}
.msg-nickname{color:var(--foreground-muted);flex-wrap:wrap;align-items:center;gap:6px;padding:0 4px;font-size:12px;display:flex}
.msg-nickname-right{text-align:right}
.nickname-mode{background:var(--primary-bg);color:var(--primary);border-radius:10px;padding:1px 7px;font-size:11px;font-weight:500;display:inline-block}
.streaming-tag{background:var(--primary-bg);color:var(--primary);border-radius:10px;padding:1px 8px;font-size:11px;animation:1.4s ease-in-out infinite stream-pulse-9d087627;display:inline-block}
.steps{flex-wrap:wrap;align-items:center;gap:4px;margin:2px 0;display:flex}
.step{border:1px solid var(--border-light);background:var(--background-deep);color:var(--foreground-muted);white-space:nowrap;border-radius:20px;align-items:center;gap:6px;padding:3px 10px;font-size:12px;transition:all .2s;display:inline-flex}
.step-dot{background:var(--border);width:14px;height:14px;color:var(--card);border-radius:50%;flex-shrink:0;justify-content:center;align-items:center;font-size:9px;font-weight:700;display:inline-flex}
.step-symbol{line-height:1}
.step-connector{background:var(--border);flex-shrink:0;width:14px;height:1px}
.step-running{border-color:hsl(var(--primary-h), var(--primary-s), 60% / 45%);background:var(--primary-bg);color:var(--primary)}
.step-running .step-dot{background:var(--primary);animation:1.2s ease-in-out infinite step-pulse-9d087627}
@keyframes step-pulse-9d087627{0%,to{box-shadow:0 0 0 0 hsl(var(--primary-h), var(--primary-s), 60% / 45%)}50%{box-shadow:0 0 0 4px hsl(var(--primary-h), var(--primary-s), 60% / 10%)}}
.step-done{color:var(--success);border-color:var(--success-bg)}
.step-done .step-dot{background:var(--success);color:#fff}
.step-error{color:var(--danger);background:var(--danger-bg);border-color:var(--danger-bg)}
.step-error .step-dot{background:var(--danger);color:#fff}
.msg-bubble-ai{white-space:pre-wrap;word-break:break-word}
.msg-bubble-ai.is-streaming{border-color:hsl(var(--primary-h), var(--primary-s), 60% / 35%)}
.msg-bubble-ai.is-error{border-color:var(--danger-bg);background:var(--danger-bg);color:var(--danger)}
.answer-text{white-space:pre-wrap}
.type-cursor{color:var(--primary);margin-left:2px;animation:1s step-end infinite cursor-blink-9d087627;display:inline-block}
.thinking-dots{color:var(--foreground-muted);align-items:center;gap:4px;display:inline-flex}
.thinking-dots span{background:var(--foreground-placeholder);border-radius:50%;width:6px;height:6px;animation:1.4s ease-in-out infinite both typing-9d087627}
.thinking-dots span:nth-child(2){animation-delay:.2s}
.thinking-dots span:nth-child(3){animation-delay:.4s}
.mini-graph-block{border:1px solid var(--border-light);border-radius:var(--radius-lg);background:var(--background-deep);margin-top:6px;padding:8px 10px 6px}
.mini-graph-head{flex-wrap:wrap;align-items:center;gap:8px;font-size:12px;display:flex}
.mini-graph-tag{background:var(--primary);color:var(--text-on-primary);border-radius:10px;padding:1px 8px;font-size:11px;font-weight:500;display:inline-block}
.mini-graph-meta{color:var(--foreground-muted);font-size:11px}
.mini-graph-matched{color:var(--warning);font-size:11px}
.mini-graph{width:100%;height:200px;margin-top:4px}
.mini-graph-context{color:var(--foreground-muted);-webkit-line-clamp:2;word-break:break-word;-webkit-box-orient:vertical;font-size:11px;line-height:1.6;display:-webkit-box;overflow:hidden}
.graph-hit{border-radius:var(--radius-lg);background:var(--primary-bg);border:1px solid hsl(var(--primary-h), var(--primary-s), 60% / 25%);flex-direction:column;gap:4px;margin-top:6px;padding:10px 12px;display:flex}
.graph-hit-header{flex-wrap:wrap;align-items:center;gap:8px;display:flex}
.graph-hit-tag{background:var(--primary);color:var(--text-on-primary);border-radius:10px;padding:1px 8px;font-size:11px;font-weight:500;display:inline-block}
.graph-hit-count{color:var(--foreground-regular);font-size:12px}
.graph-hit-names{color:var(--foreground);word-break:break-word;font-size:12px;line-height:1.6}
.graph-hit-context{color:var(--foreground-muted);word-break:break-word;-webkit-line-clamp:3;-webkit-box-orient:vertical;font-size:12px;line-height:1.6;display:-webkit-box;overflow:hidden}
.citation-block{background:var(--background-deep);border:1px solid var(--border-light);border-radius:var(--radius-lg);flex-direction:column;gap:8px;margin-top:6px;padding:10px 12px;display:flex}
.citation-title{color:var(--foreground-regular);font-size:12px;font-weight:600}
.citation-hint{color:var(--foreground-placeholder);margin-left:8px;font-size:11px;font-weight:400}
.citation-cards{flex-direction:column;gap:6px;display:flex}
.citation-card{text-align:left;border:1px solid var(--border-light);border-radius:var(--radius-md);background:var(--card);cursor:pointer;outline:none;flex-direction:column;gap:2px;width:100%;padding:6px 10px;transition:all .2s;display:flex}
.citation-card:hover{border-color:var(--primary);box-shadow:var(--shadow-xs)}
.citation-card.active{border-color:var(--primary);background:var(--primary-bg)}
.citation-card-head{align-items:center;gap:6px;min-width:0;display:flex}
.citation-index{color:var(--primary);flex-shrink:0;font-size:12px;font-weight:600}
.citation-file{color:var(--foreground);text-overflow:ellipsis;white-space:nowrap;flex:1;font-size:12px;font-weight:500;overflow:hidden}
.citation-score{color:var(--foreground-muted);flex-shrink:0;font-size:11px}
.citation-text{color:var(--foreground-muted);-webkit-line-clamp:2;word-break:break-word;-webkit-box-orient:vertical;font-size:12px;line-height:1.6;display:-webkit-box;overflow:hidden}
.msg-actions{flex-wrap:wrap;align-items:center;gap:6px;margin-top:2px;display:flex}
.action-btn.speaking{border-color:var(--primary);background:var(--primary-bg);color:var(--primary)}
.msg-provider{color:var(--foreground-placeholder);padding:0 2px;font-size:11px}
.sources-panel{background:var(--card);border-left:1px solid var(--border);width:360px;max-width:92%;box-shadow:var(--shadow-xl);z-index:20;flex-direction:column;display:flex;position:absolute;top:0;bottom:0;right:0}
.sources-panel-header{border-bottom:1px solid var(--border-light);background:var(--background-deep);flex-shrink:0;justify-content:space-between;align-items:flex-start;gap:10px;padding:12px 14px;display:flex}
.sources-panel-title{color:var(--foreground);flex-direction:column;gap:2px;min-width:0;font-size:13px;font-weight:600;display:flex}
.sources-panel-sub{color:var(--foreground-muted);font-size:11px;font-weight:400}
.sources-panel-body{flex-direction:column;flex:1;gap:10px;padding:12px;display:flex;overflow-y:auto}
.source-item{border:1px solid var(--border-light);border-radius:var(--radius-lg);background:var(--card);cursor:pointer;flex-direction:column;gap:6px;padding:10px 12px;transition:all .2s;display:flex}
.source-item:hover{border-color:hsl(var(--primary-h), var(--primary-s), 60% / 45%)}
.source-item.active{border-color:var(--primary);background:var(--primary-bg)}
.source-item-head{align-items:center;gap:6px;min-width:0;display:flex}
.source-item-file{color:var(--foreground);text-overflow:ellipsis;white-space:nowrap;flex:1;font-size:13px;font-weight:500;overflow:hidden}
.source-item-text{color:var(--foreground-regular);word-break:break-word;white-space:pre-wrap;font-size:12px;line-height:1.7}
.source-item-meta{color:var(--foreground-placeholder);word-break:break-all;font-size:11px}
.chat-input-bar{background:var(--background-deep);border-top:1px solid var(--border-light);flex-shrink:0;padding:14px 24px 16px}
.input-wrapper{align-items:center;gap:10px;display:flex}
.voice-btn{border:1px solid var(--input-border);border-radius:var(--radius-lg);background:var(--card);width:44px;height:44px;color:var(--foreground-regular);cursor:pointer;outline:none;flex-shrink:0;justify-content:center;align-items:center;transition:all .2s;display:inline-flex}
.voice-btn:hover:not(:disabled){border-color:var(--primary);color:var(--primary)}
.voice-btn:disabled{cursor:not-allowed;opacity:.5}
.voice-btn.recording{border-color:var(--danger);background:var(--danger-bg);color:var(--danger);animation:1.2s ease-in-out infinite voice-pulse-9d087627}
.chat-input{border:1px solid var(--input-border);border-radius:var(--radius-lg);height:44px;color:var(--foreground);background:var(--card);outline:none;flex:1;padding:0 16px;font-size:14px;transition:all .2s}
.chat-input:focus{border-color:var(--primary);box-shadow:0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 20%)}
.chat-input::placeholder{color:var(--foreground-placeholder)}
.stop-btn{background:var(--danger)}
.stop-btn:hover{background:#f2200d}
.input-hint{color:var(--foreground-muted);margin-top:8px;font-size:12px}
.input-hint.hint-recording{color:var(--danger)}
@media (width<=768px){.chat-messages{padding:12px}
.msg-body{max-width:84%}
.chat-toolbar{gap:8px;padding:8px 12px}
.toolbar-tip{display:none}
.toolbar-select{max-width:150px}
.sources-panel{width:100%;max-width:100%}
.mini-graph{height:170px}
.chat-input-bar{padding:10px 12px 12px}}
.msg-bubble{border-radius:var(--radius-lg);word-break:break-word;white-space:pre-wrap;padding:10px 14px;font-size:14px;line-height:1.7}
.msg-bubble-ai{background:var(--card);border:1px solid var(--border-light);color:var(--foreground)}
.msg-bubble-user{background:var(--primary);color:var(--primary-foreground)}
.el-input-tag__input-wrapper{flex:1}
.el-select__input-wrapper{flex:1}
.el-select__input-wrapper.is-hidden{opacity:0;z-index:-1;position:absolute}

/* ==== Recovered AI page layout helpers ==== */
.chat-body { flex: 1; min-height: 0; display: flex; position: relative; }
.message-row { display: flex; gap: 10px; align-items: flex-start; }
.msg-left { flex-direction: row; }
.msg-right { flex-direction: row-reverse; }
.avatar {
  width: 40px; height: 40px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 18px; flex-shrink: 0; overflow: hidden;
  box-shadow: var(--shadow-sm, 0 2px 8px rgba(0,0,0,.08));
}
.avatar-ai { background: var(--primary-bg, #e8f7f1); }
.avatar-user { background: var(--primary, #0f9d76); color: #fff; font-weight: 700; }
.ai-avatar-img { width: 100%; height: 100%; object-fit: cover; display: block; }
.msg-nickname { font-size: 12px; color: var(--foreground-muted, #8b98a5); margin-bottom: 2px; display: flex; align-items: center; gap: 6px; }
.msg-nickname-right { justify-content: flex-end; }
.msg-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.action-btn { border: 1px solid var(--border-light, #e5ece9); background: var(--card, #fff); color: var(--foreground-regular, #5b6963); border-radius: 8px; padding: 3px 10px; font-size: 11px; cursor: pointer; }
.action-btn:hover { border-color: var(--primary, #0f9d76); color: var(--primary, #0f9d76); }
.msg-provider { font-size: 10px; color: var(--foreground-placeholder, #a1adb8); margin-left: 4px; }
.agent-host { flex: 1; min-height: 0; overflow-y: auto; background: var(--background-deep, #fbfdfc); }
.agent-host .agent-page { margin: 0; min-height: 100%; }
@media (max-width: 768px) {
  .msg-body { max-width: 84%; }
  .chat-body { flex-direction: column; }
}

</style>
