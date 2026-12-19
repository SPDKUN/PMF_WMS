/**
 * 大屏数据接口与实时推送封装（课程第 7 周：实时数据大屏）
 *
 * 设计要点：
 * 1. 快照接口：GET /api/dashboard/screen，使用原生 fetch，不携带 JWT（后端已放行，公开只读）；
 * 2. 实时推送：WebSocket 经 Nginx 同源转发 /ws/dashboard；Vite 开发端口 8080 未代理 /ws，自动直连后端 8088；
 * 3. 单例连接：整个页面共享同一个 ScreenRealtimeClient 实例，重复挂载/切换不会产生多条连接；
 * 4. 断线降级：WS 断开后立即切到 5 秒轮询，并按 1s → 2s → 4s → 8s（封顶）指数退避重连；
 *    WS 恢复后停止轮询、切回实时推送；页面销毁时调用 stop() 清理连接与全部定时器。
 */

/** 大屏快照接口（Vite 代理与 Nginx 都会去掉 /api 前缀后转发给后端） */
export const SCREEN_API = '/api/dashboard/screen'

/** WebSocket 路径（Nginx 保持 /ws/dashboard 原路径转发到后端） */
export const SCREEN_WS_PATH = '/ws/dashboard'

/** WS 断线后的轮询间隔（毫秒）：需求约定 5 秒 */
export const SCREEN_POLL_INTERVAL = 5000

/** WS 指数退避重连间隔（毫秒）：1s → 2s → 4s → 8s，到达最后一档后保持 8s */
export const SCREEN_RECONNECT_DELAYS = [1000, 2000, 4000, 8000]

/** WS 建连超时（毫秒）：避免浏览器长时间停留在 CONNECTING 状态 */
const WS_CONNECT_TIMEOUT = 8000

/** WS 静默超时（毫秒）：服务端每 3 秒推送一帧，超过该时长未收到帧视为连接假死，主动降级并重连 */
const WS_STALE_TIMEOUT = 15000

/** 快照接口超时（毫秒） */
const FETCH_TIMEOUT = 8000

/** 连接状态枚举：connecting=首次建连；ws=实时推送可用；polling=轮询降级；closed=已关闭 */
export const SCREEN_STATUS = Object.freeze({
  CONNECTING: 'connecting',
  WS: 'ws',
  POLLING: 'polling',
  CLOSED: 'closed',
})

/**
 * 解析 WebSocket 地址：
 * - 开发环境（Vite 端口 8080）：开发代理只转发 /api，未代理 /ws，因此直连本地后端 8088；
 * - 生产/联调（经 Nginx，如 18080）：连接当前 host 的 /ws/dashboard，协议跟随页面 http/https；
 * - 支持 VITE_SCREEN_WS_URL 覆盖（便于特殊部署环境显式指定地址）。
 *
 * @param {Location} [loc] 默认取 window.location，便于单测传入
 * @returns {string} ws:// 或 wss:// 地址
 */
export function resolveScreenWsUrl(loc = typeof window !== 'undefined' ? window.location : null) {
  const override = import.meta.env && import.meta.env.VITE_SCREEN_WS_URL
  if (override) return override
  if (!loc) return `ws://localhost:8088${SCREEN_WS_PATH}`
  const protocol = loc.protocol === 'https:' ? 'wss:' : 'ws:'
  // 开发端口 8080：Vite 只代理 /api，不走 /ws；直连本地后端（通常即 ws://localhost:8088/ws/dashboard）
  if (loc.port === '8080') {
    return `${protocol}//${loc.hostname || 'localhost'}:8088${SCREEN_WS_PATH}`
  }
  // 经 Nginx 访问：同源升级 WebSocket
  return `${protocol}//${loc.host}${SCREEN_WS_PATH}`
}

/**
 * 拉取大屏快照数据（公开接口，无需 JWT）。
 * 后端统一返回 ResultData：{ code, msg, data }，仅 code === 200 时返回 data。
 *
 * @returns {Promise<object>} 大屏 data 结构
 */
export async function fetchScreenData() {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT)
  try {
    const response = await fetch(SCREEN_API, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      cache: 'no-store',
      signal: controller.signal,
    })
    if (!response.ok) {
      throw new Error(`大屏接口请求失败（HTTP ${response.status}）`)
    }
    let body
    try {
      body = await response.json()
    } catch (e) {
      throw new Error('大屏接口返回的不是合法 JSON')
    }
    if (!body || body.code !== 200) {
      throw new Error((body && body.msg) || '大屏接口返回异常')
    }
    return body.data || {}
  } catch (error) {
    if (error && error.name === 'AbortError') {
      throw new Error('大屏接口请求超时')
    }
    throw error
  } finally {
    clearTimeout(timer)
  }
}

/**
 * 大屏实时通道客户端（模块级单例，见文件底部 screenRealtime）。
 *
 * 状态流转：
 *   connecting --(WS onopen)--> ws --(onclose/假死)--> polling --(退避重连成功)--> ws
 *                                                  └--(建连失败)--> polling（继续退避 + 5s 轮询）
 * 说明：轮询期间 WS 仍在后台重连；一旦 WS 打开立即停止轮询。页面销毁调用 stop() 后不再重连。
 */
class ScreenRealtimeClient {
  constructor() {
    this.ws = null
    this.wsUrl = ''
    this.currentStatus = SCREEN_STATUS.CLOSED
    this.started = false
    this.manuallyClosed = false
    this.reconnectAttempt = 0
    this.pollInFlight = false
    this.lastMessageAt = 0
    this.reconnectTimer = null
    this.pollTimer = null
    this.connectTimer = null
    this.watchdogTimer = null
    this.onData = null
    this.onStatus = null
  }

  /**
   * 启动实时通道（幂等）：重复调用不会新建连接，仅更新回调并补发一次当前状态。
   * @param {{ onData?: Function, onStatus?: Function }} handlers
   */
  start({ onData, onStatus } = {}) {
    if (typeof onData === 'function') this.onData = onData
    if (typeof onStatus === 'function') this.onStatus = onStatus
    if (this.started) {
      // 单例复用：把当前真实状态同步给新回调，避免 UI 停留在“连接中”
      if (typeof this.onStatus === 'function') {
        this.onStatus(this.currentStatus || SCREEN_STATUS.CONNECTING, this._statusInfo())
      }
      return
    }
    this.started = true
    this.manuallyClosed = false
    this.reconnectAttempt = 0
    this.lastMessageAt = 0
    this._emitStatus(SCREEN_STATUS.CONNECTING)
    this._connect()
  }

  /**
   * 停止实时通道并释放全部资源（页面销毁时调用）。
   * 清理：WS 连接、重连定时器、轮询定时器、建连超时定时器、静默看门狗。
   */
  stop() {
    this.manuallyClosed = true
    this.started = false
    this._clearReconnect()
    this._stopPolling()
    this._closeSocket()
    this.currentStatus = SCREEN_STATUS.CLOSED
    if (typeof this.onStatus === 'function') {
      this.onStatus(SCREEN_STATUS.CLOSED, { attempt: 0, wsUrl: this.wsUrl })
    }
    this.onData = null
    this.onStatus = null
    this.reconnectAttempt = 0
    this.wsUrl = ''
    this.lastMessageAt = 0
  }

  /** 建立 WebSocket 连接（同一时刻只保留一个 socket） */
  _connect() {
    if (this.manuallyClosed || !this.started) return
    this._clearReconnect()
    this._closeSocket()

    const url = resolveScreenWsUrl()
    this.wsUrl = url
    let socket
    try {
      socket = new WebSocket(url)
    } catch (error) {
      // 例如 URL 非法或运行环境不支持 WebSocket：直接进入轮询降级
      this._handleDisconnect()
      return
    }
    this.ws = socket

    // 建连超时保护：超时后丢弃该 socket，触发降级与下一轮退避重连
    this.connectTimer = setTimeout(() => {
      this.connectTimer = null
      if (this.ws !== socket || socket.readyState !== WebSocket.CONNECTING) return
      this._abandonSocket(socket)
      this._handleDisconnect()
    }, WS_CONNECT_TIMEOUT)

    socket.onopen = () => {
      if (this.ws !== socket) return
      this._clearConnectTimer()
      this.reconnectAttempt = 0
      this.lastMessageAt = Date.now()
      this._stopPolling()
      this._startWatchdog()
      // 恢复实时推送：停止轮询并切回 WS
      this._emitStatus(SCREEN_STATUS.WS)
    }

    socket.onmessage = (event) => {
      if (this.ws !== socket) return
      this.lastMessageAt = Date.now()
      this._handleMessage(event.data)
    }

    socket.onerror = () => {
      // 浏览器在出错后通常还会触发 onclose；统一由 onclose 处理降级与重连，避免重复调度
    }

    socket.onclose = () => {
      if (this.ws !== socket) return
      this._clearConnectTimer()
      this.ws = null
      this._stopWatchdog()
      this._handleDisconnect()
    }
  }

  /** 连接断开（或建连失败/假死）后的统一处理：立即轮询降级 + 指数退避重连 */
  _handleDisconnect() {
    if (this.manuallyClosed || !this.started) return
    this._emitStatus(SCREEN_STATUS.POLLING)
    this._startPolling()
    this._scheduleReconnect()
  }

  /** 按 1s → 2s → 4s → 8s（封顶）安排下一次重连 */
  _scheduleReconnect() {
    if (this.manuallyClosed || !this.started) return
    if (this.reconnectTimer) return
    const index = Math.min(this.reconnectAttempt, SCREEN_RECONNECT_DELAYS.length - 1)
    const delay = SCREEN_RECONNECT_DELAYS[index]
    this.reconnectAttempt += 1
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null
      if (this.manuallyClosed || !this.started || this.ws) return
      this._connect()
    }, delay)
  }

  /** 开始 5 秒轮询降级：断开后立即拉一次，之后每 5 秒一次 */
  _startPolling() {
    if (this.pollTimer) return
    this._pollOnce()
    this.pollTimer = setInterval(() => this._pollOnce(), SCREEN_POLL_INTERVAL)
  }

  /** 停止轮询（WS 恢复或页面销毁时调用） */
  _stopPolling() {
    if (this.pollTimer) {
      clearInterval(this.pollTimer)
      this.pollTimer = null
    }
  }

  /** 轮询一次快照接口；同一时刻最多一个请求在途，失败不抛错（下个周期继续重试） */
  async _pollOnce() {
    if (!this.started || this.manuallyClosed) return
    if (this.pollInFlight) return
    if (this.ws && this.ws.readyState === WebSocket.OPEN) return
    this.pollInFlight = true
    try {
      const data = await fetchScreenData()
      if (!this.started || this.manuallyClosed) return
      // 轮询期间 WS 已恢复：丢弃这次 HTTP 数据，避免旧快照覆盖实时推送
      if (this.ws && this.ws.readyState === WebSocket.OPEN) return
      if (data && typeof data === 'object' && Object.keys(data).length > 0) {
        this._emitData(data, 'poll')
      }
    } catch (error) {
      // 轮询失败保持现有数据；下个 5 秒周期继续重试，WS 重连仍在后台进行
    } finally {
      this.pollInFlight = false
    }
  }

  /** 解析 WS 消息：约定 {"type":"screen","ts":...,"data":{...}}；忽略 pong 等其它类型 */
  _handleMessage(raw) {
    if (typeof raw !== 'string') return
    let payload
    try {
      payload = JSON.parse(raw)
    } catch (error) {
      return
    }
    if (!payload || typeof payload !== 'object') return
    if (payload.type === 'pong') return
    let data = null
    if (payload.type === 'screen' && payload.data && typeof payload.data === 'object') {
      data = payload.data
    } else if (!payload.type && payload.data && typeof payload.data === 'object') {
      // 容错：兼容服务端直接下发 data 的格式
      data = payload.data
    }
    if (!data) return
    this._emitData(data, 'ws', payload.ts)
  }

  /** 向页面派发数据；meta.source 标明数据来源：initial / ws / poll */
  _emitData(data, source, ts) {
    if (typeof this.onData !== 'function') return
    this.onData(data, { source, receivedAt: Date.now(), serverTs: ts || null })
  }

  _emitStatus(status, extra = {}) {
    this.currentStatus = status
    if (typeof this.onStatus === 'function') {
      this.onStatus(status, { ...this._statusInfo(), ...extra })
    }
  }

  _statusInfo() {
    return {
      attempt: this.reconnectAttempt,
      wsUrl: this.wsUrl || resolveScreenWsUrl(),
    }
  }

  /** 静默看门狗：WS 保持 OPEN 但超过 15 秒未收到 screen 帧时，视为假死并主动重连 */
  _startWatchdog() {
    this._stopWatchdog()
    this.watchdogTimer = setInterval(() => {
      if (!this.started || this.manuallyClosed) return
      if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return
      if (Date.now() - this.lastMessageAt > WS_STALE_TIMEOUT) {
        const socket = this.ws
        this._stopWatchdog()
        this._abandonSocket(socket)
        this._handleDisconnect()
      }
    }, 3000)
  }

  _stopWatchdog() {
    if (this.watchdogTimer) {
      clearInterval(this.watchdogTimer)
      this.watchdogTimer = null
    }
  }

  _clearConnectTimer() {
    if (this.connectTimer) {
      clearTimeout(this.connectTimer)
      this.connectTimer = null
    }
  }

  _clearReconnect() {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
  }

  /** 静默丢弃一个 socket：先摘掉事件回调再关闭，避免触发 onclose 造成重复调度 */
  _abandonSocket(socket) {
    if (!socket) return
    socket.onopen = null
    socket.onmessage = null
    socket.onerror = null
    socket.onclose = null
    try {
      socket.close()
    } catch (error) {
      // 忽略关闭异常
    }
    if (this.ws === socket) this.ws = null
  }

  _closeSocket() {
    this._clearConnectTimer()
    this._stopWatchdog()
    if (this.ws) this._abandonSocket(this.ws)
    this.ws = null
  }
}

/** 全局单例：大屏页面通过它启动/停止实时通道，确保整个应用只有一条 WS 连接 */
export const screenRealtime = new ScreenRealtimeClient()

export default {
  SCREEN_API,
  SCREEN_WS_PATH,
  SCREEN_POLL_INTERVAL,
  SCREEN_RECONNECT_DELAYS,
  SCREEN_STATUS,
  resolveScreenWsUrl,
  fetchScreenData,
  screenRealtime,
}
