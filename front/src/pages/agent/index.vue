<template>
  <div class="agent-page" :class="{ embedded }">
    <section v-if="!embedded" class="agent-hero">
      <div class="hero-left">
        <div class="hero-icon">
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3l1.9 4.6L18.5 9l-4.6 1.9L12 15.5l-1.9-4.6L5.5 9l4.6-1.4L12 3z"></path>
            <path d="M19 14l.9 2.1L22 17l-2.1.9L19 20l-.9-2.1L16 17l2.1-.9L19 14z"></path>
            <path d="M5 14l.7 1.6L7.3 16l-1.6.7L5 18.3l-.7-1.6L2.7 16l1.6-.4L5 14z"></path>
          </svg>
        </div>
        <div>
          <div class="hero-kicker">AI AGENT · TASK AUTOMATION</div>
          <h1>AI 任务助手</h1>
          <p>用自然语言布置任务，AI 自动追问缺失细节，生成任务卡片；确认后一键执行。</p>
        </div>
      </div>
      <div class="hero-right">
        <span class="cap-chip">自然语言</span>
        <span class="cap-chip">自动追问</span>
        <span class="cap-chip">人工确认</span>
        <span class="cap-chip">一键执行</span>
        <button class="ghost-btn" type="button" @click="restart">
          <span>＋</span> 新建任务
        </button>
      </div>
    </section>

    <div class="agent-grid">
      <section class="chat-panel">
        <div class="chat-head">
          <div class="agent-identity">
            <span class="agent-dot"></span>
            <div>
              <strong>任务型 Agent</strong>
              <small>当前支持：批次 / 入库 / 出库 / 质检 / 盘点 / 调整 / 次品 / 温湿度</small>
            </div>
          </div>
          <span class="safe-badge">执行前需人工确认</span>
        </div>

        <div class="chat-body" ref="chatBody">
          <div v-for="(msg, idx) in messages" :key="idx" class="message-row" :class="msg.role">
            <div class="msg-avatar">{{ msg.role === 'assistant' ? 'AI' : '我' }}</div>
            <div class="msg-content">
              <div class="msg-bubble">{{ msg.content }}</div>
              <div v-if="msg.time" class="msg-time">{{ msg.time }}</div>
            </div>
          </div>
          <div v-if="loading" class="message-row assistant">
            <div class="msg-avatar">AI</div>
            <div class="msg-content">
              <div class="msg-bubble typing">
                <span></span><span></span><span></span>
                <em>{{ loadingText }}</em>
              </div>
            </div>
          </div>
        </div>

        <div v-if="messages.length <= 1" class="quick-row">
          <span class="quick-label">试试这样说</span>
          <button
            v-for="q in quickExamples"
            :key="q"
            type="button"
            class="quick-chip"
            @click="useQuick(q)"
          >{{ q }}</button>
        </div>

        <div class="composer">
          <textarea
            v-model="input"
            class="agent-input"
            rows="2"
            :disabled="loading || executing"
            placeholder="例如：帮我新增一个批次，货物是鸡肉，今天生产，2026-12-31 到期，数量 500"
            @keydown.enter.exact.prevent="send"
          ></textarea>
          <div class="composer-bottom">
            <span class="composer-hint">Enter 发送 · Shift+Enter 换行 · AI 不会自动执行，需点击卡片按钮</span>
            <button class="send-btn" type="button" :disabled="loading || executing || !input.trim()" @click="send">
              {{ loading ? '理解中…' : '发送' }}
            </button>
          </div>
        </div>
      </section>

      <aside class="card-panel">
        <div class="card-head">
          <div>
            <div class="card-kicker">TASK CARD</div>
            <h2>任务卡片</h2>
          </div>
          <div class="card-head-actions">
            <span v-if="task" class="status-tag" :class="statusClass">{{ statusLabel }}</span>
            <button v-if="task" class="head-new-btn" type="button" @click="restart">＋ 新建</button>
          </div>
        </div>

        <template v-if="task && task.card">
          <div class="task-title-row">
            <div class="task-icon">📦</div>
            <div>
              <h3>{{ task.card.title || task.title }}</h3>
              <p>任务类型 · 执行前需人工确认</p>
            </div>
          </div>
          <p class="task-summary">{{ task.card.summary }}</p>

          <div class="field-list">
            <div v-for="f in task.card.fields" :key="f.key" class="field-item">
              <span>{{ f.label }}</span>
              <strong>{{ f.value }}</strong>
            </div>
          </div>

          <div v-if="task.card.executed" class="exec-result">
            <div class="exec-result-title">✓ 执行成功</div>
            <p>{{ (task.card.result && task.card.result.summary) || '任务已执行完成' }}</p>
            <p v-if="task.card.result && task.card.result.batchId">批次号：<strong>{{ task.card.result.batchId }}</strong></p>
            <p v-if="task.card.result && task.card.result.orderNo">单据号：<strong>{{ task.card.result.orderNo }}</strong></p>
            <div class="exec-actions">
              <button class="link-btn" type="button" @click="goTaskCenter">去任务中心查看 →</button>
              <button class="new-task-btn" type="button" @click="restart">＋ 新建任务</button>
            </div>
          </div>

          <div v-else class="execute-area">
            <div class="permission-line" :class="{ blocked: !task.permission.allowed }">
              <span class="permission-dot"></span>
              {{ task.permission.message }}
            </div>
            <button
              class="execute-btn"
              type="button"
              :disabled="executing || !task.card.canExecute"
              @click="execute"
            >
              {{ executing ? '执行中…' : (task.card.canExecute ? '⚡ 一键执行' : '仅主管可执行') }}
            </button>
            <button class="cancel-btn" type="button" :disabled="executing" @click="cancel">取消任务</button>
            <p class="execute-tip">点击后系统将按卡片字段写入批次与库存数据，请确认。</p>
          </div>
        </template>

        <template v-else-if="task && task.status === 'cancelled'">
          <div class="collecting-box">
            <h3>任务已取消</h3>
            <p>本次任务不会执行任何操作。你可以新建任务重新开始。</p>
            <button class="execute-btn" type="button" @click="restart">新建任务</button>
          </div>
        </template>

        <template v-else-if="task && task.status === 'chatting'">
          <div class="collecting-box">
            <div class="empty-icon">💬</div>
            <h3>问答模式</h3>
            <p>你可以先查库存、批次、货物；确认数据后直接说“帮我创建…”布置任务。任务卡片会在信息齐全后生成。</p>
            <div class="missing-list">
              <span class="missing-chip">查库存</span>
              <span class="missing-chip">查批次</span>
              <span class="missing-chip">布置任务</span>
            </div>
          </div>
        </template>

        <template v-else-if="task">
          <div class="collecting-box">
            <div class="collecting-orbit">
              <span></span><span></span><span></span>
            </div>
            <h3>正在收集任务要点</h3>
            <p>AI 已理解任务方向，还需补齐以下细节，信息齐全后自动生成可执行卡片。</p>
            <div class="progress-line">
              <div class="progress-fill" :style="{ width: progressPercent + '%' }"></div>
            </div>
            <div class="progress-text">已收集 {{ collectedCount }} / {{ collectedCount + task.missing.length }} 个要点</div>
            <div class="missing-list">
              <span v-for="m in task.missing" :key="m.key" class="missing-chip">{{ m.label }}</span>
            </div>
          </div>
        </template>

        <div v-else class="empty-card">
          <div class="empty-icon">🗂️</div>
          <h3>还没有任务卡片</h3>
          <p>在左侧告诉 AI 你想做什么，例如“新增一个批次”。AI 会追问货物、日期、数量等细节。</p>
          <div class="empty-steps">
            <span>1 描述任务</span>
            <span>2 AI 追问</span>
            <span>3 一键执行</span>
          </div>
        </div>

        <div v-if="task && task.messages && task.messages.length" class="card-foot">
          任务编号 #{{ task.taskId }} · {{ task.status === 'executed' ? '已执行' : '仅本人可见' }}
        </div>
      </aside>
    </div>
  </div>
</template>

<script>
import { ElMessage } from 'element-plus'
import request from '@/utils/request.js'

export default {
  name: 'AgentPage',
  props: {
    embedded: { type: Boolean, default: false }
  },
  data() {
    return {
      messages: [
        {
          role: 'assistant',
          content: '您好，我是 AI 助手。你可以先问我库存、批次、货物信息，也可以直接布置任务：新增批次、入库、出库、质检、盘点、库存调整、次品处理、温湿度上传；信息齐全后生成任务卡片，确认后一键执行。',
          time: ''
        }
      ],
      input: '',
      loading: false,
      loadingText: '正在理解任务…',
      executing: false,
      task: null,
      taskId: null,
      quickExamples: [
        '鸡肉还有多少库存？',
        '仓库B中有哪些货物',
        'ID 1中还有多少空位？',
        '帮我新增一个批次',
        '帮我创建出库任务，鸡肉，数量 10',
        '帮我创建质检任务，批次 B20261127001，来料检'
      ]
    }
  },
  computed: {
    statusLabel() {
      if (!this.task) return ''
      const map = { chatting: '问答中', collecting: '待补充', ready: '可执行', executed: '已执行', cancelled: '已取消' }
      return map[this.task.status] || this.task.status
    },
    statusClass() {
      return this.task ? this.task.status : ''
    },
    collectedCount() {
      return this.task && this.task.fields ? this.task.fields.length : 0
    },
    progressPercent() {
      if (!this.task) return 0
      const total = this.collectedCount + (this.task.missing ? this.task.missing.length : 0)
      if (!total) return 0
      return Math.round((this.collectedCount / total) * 100)
    }
  },
  mounted() {
    const saved = localStorage.getItem('agent_task_id')
    if (saved) {
      this.taskId = Number(saved)
      this.loadTask()
    }
  },
  methods: {
    async loadTask() {
      try {
        const res = await request.get('/agent/task/' + this.taskId)
        if (res.code === 200 && res.data) this.applyTask(res.data)
        else this.resetTaskStorage()
      } catch (e) {
        this.resetTaskStorage()
      }
    },
    applyTask(data) {
      this.task = data
      this.taskId = data.taskId
      localStorage.setItem('agent_task_id', String(data.taskId))
      if (Array.isArray(data.messages) && data.messages.length) {
        this.messages = data.messages
      }
      this.$nextTick(this.scrollBottom)
    },
    errorMessage(res, fallback) {
      return (res && (res.msg || res.message)) || fallback
    },
    async send() {
      const text = this.input.trim()
      if (!text || this.loading || this.executing) return
      // 已执行/已取消后，输入新内容自动开启新任务，不需要先点按钮
      if (this.task && ['executed', 'cancelled'].includes(this.task.status)) {
        this.startNewSession(false)
      }
      this.input = ''
      this.loading = true
      this.loadingText = this.task ? '正在更新任务卡片…' : '正在理解任务…'
      try {
        let res
        if (!this.task) {
          res = await request.post('/agent/task', { message: text })
        } else {
          res = await request.post('/agent/task/' + this.task.taskId + '/message', { message: text })
        }
        if (res.code === 200 && res.data) {
          this.applyTask(res.data)
        } else {
          ElMessage.error(this.errorMessage(res, 'AI 任务助手响应失败'))
        }
      } catch (e) {
        ElMessage.error('AI 任务助手请求失败，请确认后端服务已启动')
      } finally {
        this.loading = false
        this.$nextTick(this.scrollBottom)
      }
    },
    async execute() {
      if (!this.task || !this.task.card || !this.task.card.canExecute || this.executing) return
      this.executing = true
      try {
        const res = await request.post('/agent/task/' + this.task.taskId + '/execute', {})
        if (res.code === 200 && res.data) {
          this.applyTask(res.data)
          if (res.data.status === 'executed') {
            ElMessage.success(res.data.assistantMessage || '任务执行成功')
          } else {
            ElMessage.warning(res.data.assistantMessage || '执行前校验未通过，请补充信息')
          }
        } else {
          ElMessage.error(this.errorMessage(res, '执行失败'))
        }
      } catch (e) {
        ElMessage.error('执行失败：' + (e.message || '请稍后重试'))
      } finally {
        this.executing = false
      }
    },
    async cancel() {
      if (!this.task || this.executing) return
      try {
        const res = await request.post('/agent/task/' + this.task.taskId + '/cancel', {})
        if (res.code === 200 && res.data) this.applyTask(res.data)
      } catch (e) {
        ElMessage.error('取消失败，请稍后重试')
      }
    },
    startNewSession(clearInput = true) {
      this.task = null
      this.taskId = null
      if (clearInput) this.input = ''
      this.executing = false
      this.loading = false
      this.resetTaskStorage()
      this.messages = [
        {
          role: 'assistant',
          content: '新的任务已开始。你可以先问库存/批次，也可以直接描述任务，例如“新增一个批次”；我会帮您把细节补齐。',
          time: ''
        }
      ]
    },
    restart() {
      this.startNewSession(true)
      ElMessage.success('已开始新任务')
    },
    resetTaskStorage() {
      localStorage.removeItem('agent_task_id')
    },
    useQuick(text) {
      this.input = text
      this.$nextTick(() => this.send())
    },
    goTaskCenter() {
      this.$router.push({ name: 'Tasks', query: { tab: 'todo' } })
    },
    scrollBottom() {
      const el = this.$refs.chatBody
      if (el) el.scrollTop = el.scrollHeight
    }
  }
}
</script>

<style scoped>
.agent-page {
  max-width: 1320px;
  margin: 0 auto;
  padding: 22px 26px 30px;
  color: var(--text-main, #1f2937);
}
.agent-page.embedded {
  max-width: none;
  padding: 14px 20px 20px;
}
.agent-page.embedded .agent-grid { margin-top: 0; }
.agent-page.embedded .chat-panel,
.agent-page.embedded .card-panel { height: calc(100vh - 300px); min-height: 560px; }
.agent-page.embedded .chat-body { min-height: 260px; max-height: none; }
.agent-page.embedded .card-panel { overflow-y: auto; }

.agent-hero {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  padding: 24px 26px;
  border-radius: 20px;
  background: linear-gradient(135deg, rgba(15, 157, 118, 0.12), rgba(255, 255, 255, 0.9) 55%);
  border: 1px solid rgba(15, 157, 118, 0.16);
  box-shadow: 0 12px 28px rgba(15, 157, 118, 0.07);
}
.hero-left { display: flex; gap: 16px; align-items: flex-start; }
.hero-icon {
  width: 54px; height: 54px; border-radius: 16px; flex: 0 0 auto;
  display: grid; place-items: center;
  color: #0f9d76; background: #fff;
  border: 1px solid rgba(15, 157, 118, 0.2);
  box-shadow: 0 8px 18px rgba(15, 157, 118, 0.12);
}
.hero-kicker { font-size: 11px; letter-spacing: 1.6px; color: #0f9d76; font-weight: 700; margin-bottom: 5px; }
.agent-hero h1 { margin: 0 0 6px; font-size: 26px; letter-spacing: -0.5px; }
.agent-hero p { margin: 0; color: #667085; font-size: 13px; }
.hero-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
.cap-chip { font-size: 11px; color: #0f7a5c; background: rgba(15, 157, 118, 0.09); border: 1px solid rgba(15, 157, 118, 0.16); padding: 5px 9px; border-radius: 999px; }
.ghost-btn { border: 1px solid rgba(15, 157, 118, 0.25); background: #fff; color: #0f7a5c; padding: 9px 14px; border-radius: 10px; cursor: pointer; font-weight: 600; font-size: 12px; }
.ghost-btn:hover { background: #f0fbf7; }

.agent-grid { display: grid; grid-template-columns: minmax(0, 1fr) 370px; gap: 18px; margin-top: 18px; align-items: start; }
.chat-panel, .card-panel { background: #fff; border: 1px solid #e8eeeb; border-radius: 18px; box-shadow: 0 10px 24px rgba(31, 41, 55, 0.045); }
.chat-panel { display: flex; flex-direction: column; min-height: 620px; overflow: hidden; }
.chat-head { display: flex; justify-content: space-between; align-items: center; padding: 15px 18px; border-bottom: 1px solid #eef3f0; }
.agent-identity { display: flex; gap: 10px; align-items: center; }
.agent-dot { width: 9px; height: 9px; border-radius: 50%; background: #16a34a; box-shadow: 0 0 0 4px rgba(22, 163, 74, 0.1); }
.agent-identity strong { display: block; font-size: 13px; }
.agent-identity small { display: block; color: #8b98a5; font-size: 11px; margin-top: 2px; }
.safe-badge { font-size: 11px; color: #0f7a5c; background: #ecfdf5; border-radius: 999px; padding: 5px 10px; white-space: nowrap; }

.chat-body { flex: 1; overflow-y: auto; padding: 20px; background: linear-gradient(180deg, #fbfdfc 0%, #fff 40%); min-height: 420px; max-height: 520px; }
.message-row { display: flex; gap: 9px; margin-bottom: 16px; align-items: flex-start; }
.message-row.user { flex-direction: row-reverse; }
.msg-avatar { width: 28px; height: 28px; border-radius: 9px; flex: 0 0 auto; display: grid; place-items: center; font-size: 11px; font-weight: 700; color: #0f7a5c; background: #e8f8f1; }
.message-row.user .msg-avatar { color: #fff; background: #0f9d76; }
.msg-content { max-width: 76%; }
.msg-bubble { padding: 11px 13px; border-radius: 4px 12px 12px 12px; background: #f4f8f6; color: #38434b; font-size: 13px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; }
.message-row.user .msg-bubble { background: #0f9d76; color: #fff; border-radius: 12px 4px 12px 12px; }
.msg-time { font-size: 10px; color: #a1adb8; margin-top: 4px; }
.message-row.user .msg-time { text-align: right; }
.typing { display: flex; align-items: center; gap: 5px; color: #7b8a96; }
.typing span { width: 5px; height: 5px; border-radius: 50%; background: #0f9d76; animation: bounce 1.2s infinite; }
.typing span:nth-child(2) { animation-delay: 0.15s; }
.typing span:nth-child(3) { animation-delay: 0.3s; }
.typing em { font-style: normal; font-size: 11px; margin-left: 4px; }
@keyframes bounce { 0%, 60%, 100% { transform: translateY(0); opacity: .4; } 30% { transform: translateY(-4px); opacity: 1; } }

.quick-row { padding: 0 18px 10px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.quick-label { font-size: 11px; color: #98a4af; }
.quick-chip { border: 1px solid #dcebe4; background: #f8fcfa; color: #4b5c56; font-size: 11px; padding: 7px 10px; border-radius: 999px; cursor: pointer; max-width: 100%; text-align: left; }
.quick-chip:hover { border-color: #0f9d76; color: #0f7a5c; background: #f0fbf7; }

.composer { border-top: 1px solid #eef3f0; padding: 12px 14px 10px; background: #fff; }
.agent-input { width: 100%; border: 1px solid #dde9e3; border-radius: 12px; padding: 10px 12px; font-size: 13px; line-height: 1.6; resize: vertical; min-height: 58px; max-height: 130px; outline: none; color: #27332e; background: #fbfdfc; box-sizing: border-box; }
.agent-input:focus { border-color: #0f9d76; background: #fff; box-shadow: 0 0 0 3px rgba(15, 157, 118, 0.08); }
.composer-bottom { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 8px; }
.composer-hint { font-size: 10px; color: #a1adb8; line-height: 1.5; }
.send-btn { border: 0; border-radius: 10px; background: #0f9d76; color: #fff; padding: 9px 20px; font-size: 13px; font-weight: 700; cursor: pointer; white-space: nowrap; }
.send-btn:disabled { background: #cbd9d4; cursor: not-allowed; }

.card-panel { padding: 18px 18px 14px; min-height: 620px; display: flex; flex-direction: column; }
.card-head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.card-kicker { font-size: 10px; letter-spacing: 1.3px; color: #0f9d76; font-weight: 700; }
.card-head h2 { margin: 3px 0 0; font-size: 18px; }
.status-tag { font-size: 11px; padding: 4px 9px; border-radius: 999px; background: #f2f5f4; color: #64736e; }
.status-tag.ready { background: #ecfdf5; color: #0f7a5c; }
.status-tag.collecting { background: #fff7ed; color: #b45309; }
.status-tag.executed { background: #eef6ff; color: #1d4ed8; }
.status-tag.cancelled { background: #f4f4f5; color: #71717a; }

.task-title-row { display: flex; gap: 10px; align-items: center; padding: 12px; border-radius: 12px; background: #f7fbf9; border: 1px solid #e7f2ec; }
.task-icon { width: 36px; height: 36px; display: grid; place-items: center; border-radius: 10px; background: #fff; font-size: 18px; }
.task-title-row h3 { margin: 0; font-size: 15px; }
.task-title-row p { margin: 3px 0 0; font-size: 11px; color: #7b8a96; }
.task-summary { font-size: 12.5px; color: #5b6963; line-height: 1.7; margin: 12px 0; }

.field-list { border: 1px solid #edf2ef; border-radius: 12px; overflow: hidden; }
.field-item { display: flex; justify-content: space-between; gap: 12px; padding: 10px 12px; font-size: 12px; border-bottom: 1px solid #f1f5f3; }
.field-item:last-child { border-bottom: 0; }
.field-item span { color: #8a979f; flex: 0 0 auto; }
.field-item strong { text-align: right; font-weight: 600; color: #2f3b36; word-break: break-all; }

.execute-area { margin-top: 14px; }
.permission-line { display: flex; gap: 6px; align-items: center; font-size: 11px; color: #0f7a5c; margin-bottom: 9px; }
.permission-line.blocked { color: #b45309; }
.permission-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: 0 0 auto; }
.execute-btn { width: 100%; border: 0; border-radius: 11px; padding: 12px 14px; background: #0f9d76; color: #fff; font-size: 14px; font-weight: 700; cursor: pointer; box-shadow: 0 8px 16px rgba(15, 157, 118, 0.2); }
.execute-btn:hover:not(:disabled) { background: #0b8a66; }
.execute-btn:disabled { background: #cbd9d4; cursor: not-allowed; box-shadow: none; }
.cancel-btn { width: 100%; border: 0; background: transparent; color: #8a979f; font-size: 12px; padding: 9px; cursor: pointer; }
.execute-tip { margin: 6px 0 0; font-size: 10px; color: #a1adb8; line-height: 1.5; text-align: center; }

.exec-result { margin-top: 14px; padding: 13px; border-radius: 12px; background: #ecfdf5; border: 1px solid #bbf7d0; }
.exec-result-title { color: #0f7a5c; font-weight: 800; font-size: 13px; margin-bottom: 5px; }
.exec-result p { margin: 3px 0; font-size: 12px; color: #476257; }
.link-btn { border: 0; background: transparent; color: #0f9d76; padding: 4px 0 0; font-size: 12px; cursor: pointer; }

.collecting-box { padding: 22px 10px 10px; text-align: center; }
.collecting-orbit { display: flex; gap: 6px; justify-content: center; margin-bottom: 14px; }
.collecting-orbit span { width: 8px; height: 8px; border-radius: 50%; background: #0f9d76; opacity: .3; animation: orbit 1.2s infinite; }
.collecting-orbit span:nth-child(2) { animation-delay: .2s; }
.collecting-orbit span:nth-child(3) { animation-delay: .4s; }
@keyframes orbit { 0%, 100% { opacity: .25; transform: translateY(0); } 50% { opacity: 1; transform: translateY(-5px); } }
.collecting-box h3 { margin: 0 0 7px; font-size: 15px; }
.collecting-box p { margin: 0 0 16px; color: #7b8a96; font-size: 12px; line-height: 1.7; }
.progress-line { height: 6px; border-radius: 999px; background: #edf3f0; overflow: hidden; }
.progress-fill { height: 100%; background: linear-gradient(90deg, #0f9d76, #34d399); border-radius: inherit; transition: width .3s; }
.progress-text { font-size: 11px; color: #8a979f; margin: 7px 0 12px; }
.missing-list { display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; }
.missing-chip { background: #fff7ed; color: #b45309; border: 1px solid #fed7aa; border-radius: 999px; padding: 5px 9px; font-size: 11px; }

.empty-card { margin: auto; text-align: center; padding: 30px 12px; }
.empty-icon { font-size: 32px; margin-bottom: 8px; }
.empty-card h3 { margin: 0 0 6px; font-size: 15px; }
.empty-card p { margin: 0 auto 18px; color: #8a979f; font-size: 12px; line-height: 1.8; max-width: 260px; }
.empty-steps { display: flex; justify-content: center; gap: 6px; flex-wrap: wrap; }
.empty-steps span { font-size: 10px; color: #0f7a5c; background: #f0fbf7; border-radius: 999px; padding: 5px 8px; }
.card-foot { margin-top: auto; padding-top: 12px; border-top: 1px dashed #eef3f0; font-size: 10px; color: #a1adb8; text-align: center; }

.card-head-actions { display: flex; align-items: center; gap: 8px; }
.head-new-btn {
  border: 1px solid #d6e8df; background: #fff; color: #0f7a5c;
  border-radius: 8px; padding: 5px 9px; font-size: 11px; cursor: pointer; white-space: nowrap;
}
.head-new-btn:hover { background: #f0fbf7; border-color: #0f9d76; }
.exec-actions { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 8px; }
.new-task-btn {
  border: 0; border-radius: 9px; background: #0f9d76; color: #fff;
  padding: 8px 12px; font-size: 12px; font-weight: 700; cursor: pointer;
}
.new-task-btn:hover { background: #0b8a66; }

@media (max-width: 1000px) {
  .agent-grid { grid-template-columns: 1fr; }
  .card-panel { min-height: auto; }
  .chat-panel { min-height: 560px; }
  .agent-hero { flex-direction: column; }
  .hero-right { justify-content: flex-start; }
}
</style>