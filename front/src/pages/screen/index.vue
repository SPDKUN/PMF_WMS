<template>
  <!-- 实时数据大屏：独立全屏页面（不套 MainLayout），按 1920x1080 设计后整体等比缩放居中 -->
  <div class="screen-viewport">
    <div class="screen-stage" :style="stageStyle">
      <!-- ===== 顶部信息条：系统名 + 标题 + 实时状态 + 时钟 ===== -->
      <header class="screen-header">
        <div class="header-left">
          <div class="brand-badge"><span>PMF</span></div>
          <div class="brand-info">
            <div class="brand-name">预制菜智能仓储管理系统</div>
            <div class="brand-sub">PREFAB FOOD · SMART WMS</div>
          </div>
        </div>

        <div class="header-center">
          <span class="header-wing header-wing--left"></span>
          <div class="header-title-box">
            <h1 class="header-title">实时数据大屏</h1>
            <div class="header-subtitle">REAL-TIME WAREHOUSE DATA SCREEN</div>
          </div>
          <span class="header-wing header-wing--right"></span>
        </div>

        <div class="header-right">
          <div class="status-block">
            <div class="live-status" :class="statusMeta.cls" :title="statusTitle">
              <span class="status-dot"></span>
              <span class="status-text">{{ statusMeta.text }}</span>
              <span v-if="connectionStatus === 'polling'" class="status-extra">5s</span>
            </div>
            <div class="update-text">数据更新 {{ lastUpdateText }}</div>
          </div>
          <div class="clock">
            <div class="clock-date">{{ clockDate }}</div>
            <div class="clock-time">{{ clockTime }}</div>
          </div>
        </div>
      </header>

      <!-- ===== 主体：左（趋势 + 库存TOP） / 中（地图 + 任务日志） / 右（温湿度 + 容量） ===== -->
      <main class="screen-main">
        <!-- 左列 -->
        <section class="screen-col">
          <!-- 模块 1：今日出入库趋势 -->
          <article class="panel panel-trend">
            <div class="panel-header">
              <h2 class="panel-title">今日出入库趋势 <span class="panel-title-tag">近 7 日</span></h2>
              <div class="panel-extra">
                <span class="extra-item extra-item--cyan">入库 <b>{{ trendSummary.inbound }}</b></span>
                <span class="extra-item extra-item--orange">出库 <b>{{ trendSummary.outbound }}</b></span>
              </div>
            </div>
            <div class="panel-body panel-body--chart">
              <BaseChart :option="trendOption" height="314px" />
              <div v-if="!hasTrendData" class="chart-empty">{{ emptyText('暂无出入库数据') }}</div>
            </div>
          </article>

          <!-- 模块 2：库存 TOP -->
          <article class="panel panel-goods">
            <div class="panel-header">
              <h2 class="panel-title">库存 TOP <span class="panel-title-tag">TOP {{ goodsTopList.length }}</span></h2>
              <div class="panel-extra">
                <span class="extra-item">库存合计 <b class="is-cyan">{{ goodsTotal }}</b> 件</span>
              </div>
            </div>
            <div class="panel-body panel-body--chart">
              <BaseChart :option="goodsOption" height="488px" />
              <div v-if="!hasGoodsData" class="chart-empty">{{ emptyText('暂无库存数据') }}</div>
            </div>
          </article>
        </section>

        <!-- 中列 -->
        <section class="screen-col screen-col--center">
          <!-- 模块 3：仓库分布地图（geo + 中国地图 + effectScatter；加载失败降级为仓库列表） -->
          <article class="panel panel-map">
            <div class="panel-header">
              <h2 class="panel-title">仓库分布地图 <span class="panel-title-tag">WAREHOUSE MAP</span></h2>
              <div class="panel-extra">
                <span class="extra-item">仓库 <b>{{ geoList.length }}</b> 个</span>
                <span class="extra-divider"></span>
                <span class="extra-item">库存 <b class="is-amber">{{ geoTotalValue }}</b> 件</span>
              </div>
            </div>
            <div class="panel-body panel-body--map">
              <template v-if="mapState === 'ready'">
                <BaseChart :option="mapOption" height="550px" />
                <div class="map-legend">
                  <span class="map-legend-item"><i class="legend-dot legend-dot--amber"></i>仓库节点（气泡越大库存越多）</span>
                  <span class="map-legend-item"><i class="legend-ripple"></i>实时库存分布</span>
                </div>
                <div v-if="geoList.length === 0" class="chart-empty">{{ emptyText('暂无仓库分布数据') }}</div>
              </template>

              <div v-else-if="mapState === 'loading'" class="map-state">
                <span class="map-loading-ring"></span>
                <span class="map-state-text">地图资源加载中…</span>
                <span class="map-state-sub">正在加载 /map/china.json</span>
              </div>

              <!-- 地图加载失败降级：只影响本模块，其它图表照常刷新 -->
              <div v-else class="map-fallback">
                <div class="fallback-head">
                  <span class="fallback-icon">!</span>
                  <div class="fallback-info">
                    <div class="fallback-title">地图资源加载失败，已降级为仓库列表</div>
                    <div class="fallback-desc">{{ mapError || '仅地图模块受影响，其它图表与实时数据不受影响' }}</div>
                  </div>
                  <button type="button" class="fallback-retry" @click="retryLoadMap">重新加载地图</button>
                </div>
                <div v-if="geoList.length" class="geo-list">
                  <div v-for="(item, index) in geoList" :key="item.name" class="geo-row">
                    <span class="geo-rank">{{ String(index + 1).padStart(2, '0') }}</span>
                    <div class="geo-main">
                      <div class="geo-name-line">
                        <span class="geo-name">{{ item.name }}</span>
                        <span class="geo-value"><b>{{ item.value }}</b> 件</span>
                      </div>
                      <div class="geo-bar"><span class="geo-bar-fill" :style="{ width: geoBarWidth(item.value) + '%' }"></span></div>
                    </div>
                    <span class="geo-coord">{{ formatCoord(item.coord) }}</span>
                  </div>
                </div>
                <div v-else class="geo-empty">{{ emptyText('暂无仓库分布数据') }}</div>
                <div class="fallback-foot">地图资源：/map/china.json · 图表仍按实时推送（3 秒）/ 轮询（5 秒）刷新</div>
              </div>
            </div>
          </article>

          <!-- 模块 4：任务统计 + 最新操作日志滚动 -->
          <article class="panel panel-task">
            <div class="panel-header">
              <h2 class="panel-title">任务统计 <span class="panel-title-tag">TASK &amp; LOG</span></h2>
              <div class="panel-extra">
                <span class="extra-item">任务完成率 <b class="is-green">{{ completionRate }}%</b></span>
              </div>
            </div>
            <div class="task-body">
              <div class="task-stats">
                <div class="task-stat-row">
                  <div class="task-stat task-stat--total">
                    <span class="task-stat-label">任务总数</span>
                    <span class="task-stat-value">{{ formatCount(taskStats.total) }}</span>
                    <span class="task-stat-unit">项</span>
                  </div>
                  <div class="task-stat task-stat--done">
                    <span class="task-stat-label">已完成</span>
                    <span class="task-stat-value">{{ formatCount(taskStats.completed) }}</span>
                    <span class="task-stat-unit">项</span>
                  </div>
                  <div class="task-stat task-stat--pending">
                    <span class="task-stat-label">待处理</span>
                    <span class="task-stat-value">{{ formatCount(taskStats.pending) }}</span>
                    <span class="task-stat-unit">项</span>
                  </div>
                </div>
                <div class="task-progress">
                  <div class="task-progress-head">
                    <span>任务完成率</span>
                    <b>{{ completionRate }}%</b>
                  </div>
                  <div class="task-progress-track">
                    <span class="task-progress-fill" :style="{ width: completionRate + '%' }"></span>
                  </div>
                  <div class="task-progress-foot">
                    <span>已完成 {{ taskStats.completed }} / 总计 {{ taskStats.total }}</span>
                    <span class="task-progress-tip">待处理 {{ taskStats.pending }} 项</span>
                  </div>
                </div>
              </div>

              <div class="log-panel">
                <div class="log-head">
                  <span class="log-title">最新操作日志</span>
                  <span class="log-live"><i class="log-live-dot"></i>实时滚动</span>
                </div>
                <div class="log-viewport">
                  <div class="log-track" :class="{ 'is-no-transition': !logTransition }" :style="logTrackStyle">
                    <div v-for="(log, index) in latestLogs" :key="log.operationTime + '-' + index" class="log-row">
                      <span class="log-index">{{ String(index + 1).padStart(2, '0') }}</span>
                      <span class="log-time">{{ formatLogTime(log.operationTime) }}</span>
                      <span class="log-tag" :class="getLogTypeClass(log.operationType)">{{ log.operationType || '操作' }}</span>
                      <span class="log-content" :title="log.operationContent">{{ log.operationContent || '—' }}</span>
                    </div>
                    <div v-if="latestLogs.length === 0" class="log-empty">{{ emptyText('暂无最新操作日志') }}</div>
                  </div>
                </div>
                <div class="log-foot">
                  <span>按操作时间倒序</span>
                  <span>新日志自动置顶</span>
                </div>
              </div>
            </div>
          </article>
        </section>

        <!-- 右列 -->
        <section class="screen-col">
          <!-- 模块 5：仓库温湿度 -->
          <article class="panel panel-temp">
            <div class="panel-header">
              <h2 class="panel-title">仓库温湿度 <span class="panel-title-tag">TEMP / HUMIDITY</span></h2>
              <div class="panel-extra">
                <span class="extra-item extra-item--orange">温度(°C)</span>
                <span class="extra-item extra-item--cyan">湿度(%)</span>
              </div>
            </div>
            <div class="panel-body panel-body--chart">
              <BaseChart :option="tempOption" height="314px" />
              <div v-if="!hasTempData" class="chart-empty">{{ emptyText('暂无温湿度数据') }}</div>
            </div>
          </article>

          <!-- 模块 6：仓库容量饱和度 -->
          <article class="panel panel-capacity">
            <div class="panel-header">
              <h2 class="panel-title">仓库容量饱和度 <span class="panel-title-tag">CAPACITY</span></h2>
              <div class="panel-extra">
                <span class="extra-item">整体饱和度 <b class="is-amber">{{ capacitySummary.rate }}%</b></span>
              </div>
            </div>
            <div class="panel-body panel-body--capacity">
              <div class="capacity-summary">
                <div class="cap-tile">
                  <span class="cap-tile-label">总库位</span>
                  <span class="cap-tile-value">{{ capacitySummary.totalSlots }}</span>
                </div>
                <div class="cap-tile cap-tile--used">
                  <span class="cap-tile-label">已用库位</span>
                  <span class="cap-tile-value">{{ capacitySummary.usedSlots }}</span>
                </div>
                <div class="cap-tile cap-tile--free">
                  <span class="cap-tile-label">可用库位</span>
                  <span class="cap-tile-value">{{ capacitySummary.availableSlots }}</span>
                </div>
              </div>
              <div class="capacity-chart">
                <BaseChart :option="capacityOption" height="400px" />
                <div v-if="!hasCapacityData" class="chart-empty">{{ emptyText('暂无仓库容量数据') }}</div>
              </div>
              <div class="capacity-legend">
                <span><i class="legend-dot legend-dot--cyan"></i>充足 &lt; 50%</span>
                <span><i class="legend-dot legend-dot--amber"></i>正常 50% ~ 80%</span>
                <span><i class="legend-dot legend-dot--red"></i>饱和 ≥ 80%</span>
              </div>
            </div>
          </article>
        </section>
      </main>
    </div>
  </div>
</template>

<script setup>
/**
 * 实时数据大屏（课程第 7 周：WebSocket + Vue + ECharts 实时数据大屏）
 *
 * 数据链路：
 * 1. 首屏：fetch GET /api/dashboard/screen 拉取快照（公开接口，无需 JWT）；
 * 2. 实时：WebSocket 连接 /ws/dashboard，服务端每 3 秒推送 {"type":"screen","ts":...,"data":{...}}；
 * 3. 降级：WS 断开立即切到 5 秒轮询，并按 1s→2s→4s→8s 指数退避重连；恢复后自动切回 WS；
 *    连接管理由 @/api/screen.js 中的单例完成，本页只负责订阅与渲染，销毁时调用 stop() 关闭连接/定时器。
 * 4. 地图：动态加载 /map/china.json 并 echarts.registerMap('china', geoJson)，失败时仅地图模块降级为仓库列表。
 * 5. 适配：1920x1080 设计稿，transform: scale(min(width/1920, height/1080)) 等比缩放并居中。
 */
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import * as echarts from 'echarts'
import BaseChart from '@/components/BaseChart.vue'
import { fetchScreenData, screenRealtime, resolveScreenWsUrl } from '@/api/screen.js'

/* ===================== 常量与工具 ===================== */
const DESIGN_WIDTH = 1920
const DESIGN_HEIGHT = 1080
const MAP_URL = '/map/china.json'
const GOODS_TOP_LIMIT = 8
const LOG_ROW_HEIGHT = 48
const LOG_VISIBLE_ROWS = 4
const LOG_SCROLL_INTERVAL = 2400

// 中国地图经纬度范围：用于空数据时的默认视野与视野边界裁剪
const CHINA_BOUNDS = { minLng: 73, maxLng: 136, minLat: 17, maxLat: 54 }

// 大屏深色科技风配色：霓虹青 / 蓝为主，橙 / 绿 / 红作强调
const PALETTE = {
  cyan: '#22e1ff',
  blue: '#2f8fff',
  orange: '#ffb347',
  amber: '#ffd166',
  green: '#2fe6a8',
  red: '#ff5c7a',
  purple: '#a78bfa',
  text: '#e8f8ff',
  subText: '#8fb8db',
  axisLine: 'rgba(88, 165, 235, 0.32)',
  splitLine: 'rgba(88, 165, 235, 0.13)',
}

// ECharts tooltip 统一的深色浮层样式
const TOOLTIP_STYLE = {
  backgroundColor: 'rgba(5, 17, 36, 0.95)',
  borderColor: 'rgba(56, 170, 255, 0.6)',
  borderWidth: 1,
  padding: [8, 12],
  textStyle: { color: '#e2f4ff', fontSize: 12 },
  extraCssText: 'box-shadow: 0 0 18px rgba(34, 225, 255, 0.28); border-radius: 4px;',
}

const WEEK_LABELS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const HTML_ESCAPE_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

function pad2(value) {
  return String(value).padStart(2, '0')
}

function formatTime(date) {
  return pad2(date.getHours()) + ':' + pad2(date.getMinutes()) + ':' + pad2(date.getSeconds())
}

function escapeHtml(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch])
}

function formatShortDate(value) {
  const text = String(value == null ? '' : value)
  const matched = text.match(/^\d{4}-(\d{2})-(\d{2})/)
  if (matched) return matched[1] + '-' + matched[2]
  return text.length > 5 ? text.slice(-5) : text
}

function truncateText(value, maxLength) {
  const text = String(value == null ? '' : value)
  return text.length > maxLength ? text.slice(0, maxLength) + '…' : text
}

function formatCount(value) {
  const num = Number(value) || 0
  return num >= 10000 ? (num / 10000).toFixed(1) + '万' : String(num)
}

function formatLogTime(value) {
  const text = String(value == null ? '' : value)
  const matched = text.match(/\d{2}:\d{2}(?::\d{2})?/)
  if (matched) return matched[0].length === 5 ? matched[0] + ':00' : matched[0]
  const date = new Date(text)
  if (!Number.isNaN(date.getTime())) return formatTime(date)
  return text || '--:--:--'
}

// 按操作类型给日志标签着色（操作类型来自 operation_log 表：入库/出库/质检/库存调整等）
function getLogTypeClass(type) {
  const text = String(type == null ? '' : type)
  if (text.indexOf('入库') >= 0) return 'log-tag--in'
  if (text.indexOf('出库') >= 0) return 'log-tag--out'
  if (text.indexOf('质检') >= 0) return 'log-tag--qc'
  if (text.indexOf('盘点') >= 0) return 'log-tag--check'
  if (text.indexOf('调整') >= 0 || text.indexOf('调拨') >= 0) return 'log-tag--adjust'
  return 'log-tag--default'
}

function formatCoord(coord) {
  const lng = Number(coord && coord[0])
  const lat = Number(coord && coord[1])
  if (!Number.isFinite(lng) || !Number.isFinite(lat)) return '--'
  return lng.toFixed(2) + '°E, ' + lat.toFixed(2) + '°N'
}

function verticalGradient(topColor, bottomColor) {
  return new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: topColor },
    { offset: 1, color: bottomColor },
  ])
}

function horizontalGradient(leftColor, rightColor) {
  return new echarts.graphic.LinearGradient(0, 0, 1, 0, [
    { offset: 0, color: leftColor },
    { offset: 1, color: rightColor },
  ])
}

// 容量条颜色：<50% 青蓝（充足）、50~80% 橙（正常）、≥80% 红（饱和）
function capacityGradient(saturation) {
  const value = Number(saturation) || 0
  if (value >= 80) return horizontalGradient('#ff4d6d', '#ff9a6b')
  if (value >= 50) return horizontalGradient('#ff9f43', '#ffd166')
  return horizontalGradient('#1f8fff', '#22e1ff')
}

// 库存 TOP 颜色：前三名橙色强调，其余青蓝
function goodsGradient(index) {
  return index < 3 ? horizontalGradient('#ff9f43', '#ffd166') : horizontalGradient('#1f8fff', '#22e1ff')
}

/* ===================== 数据规范化（空值/字段缺失兜底） ===================== */
function toNumber(value) {
  const num = Number(value)
  return Number.isFinite(num) ? num : 0
}

function emptyData() {
  return {
    serverTime: '',
    weeklyInboundOutbound: { dates: [], inbound: [], outbound: [] },
    goodsTop: [],
    tempHumidity: { names: [], temperatures: [], humidities: [] },
    warehouseCapacity: { warehouses: [] },
    taskStats: { total: 0, completed: 0, pending: 0 },
    latestLogs: [],
    warehouseGeo: [],
  }
}

function normalizeScreenData(raw) {
  const source = raw && typeof raw === 'object' ? raw : {}
  const trend = source.weeklyInboundOutbound || {}
  const tempHumidity = source.tempHumidity || {}
  const capacity = source.warehouseCapacity || {}
  const taskStats = source.taskStats || {}

  const total = toNumber(taskStats.total)
  const completed = toNumber(taskStats.completed)
  const pending = taskStats.pending === undefined || taskStats.pending === null
    ? Math.max(total - completed, 0)
    : toNumber(taskStats.pending)

  return {
    serverTime: source.serverTime || '',
    weeklyInboundOutbound: {
      dates: Array.isArray(trend.dates) ? trend.dates.map((item) => String(item)) : [],
      inbound: Array.isArray(trend.inbound) ? trend.inbound.map(toNumber) : [],
      outbound: Array.isArray(trend.outbound) ? trend.outbound.map(toNumber) : [],
    },
    goodsTop: (Array.isArray(source.goodsTop) ? source.goodsTop : []).map((item) => ({
      name: String(item && item.name != null ? item.name : '未知货物'),
      quantity: toNumber(item && item.quantity),
    })),
    tempHumidity: {
      names: Array.isArray(tempHumidity.names) ? tempHumidity.names.map((item) => String(item)) : [],
      temperatures: Array.isArray(tempHumidity.temperatures) ? tempHumidity.temperatures.map(toNumber) : [],
      humidities: Array.isArray(tempHumidity.humidities) ? tempHumidity.humidities.map(toNumber) : [],
    },
    warehouseCapacity: {
      warehouses: (Array.isArray(capacity.warehouses) ? capacity.warehouses : []).map((item) => ({
        warehouseName: String(item && item.warehouseName != null ? item.warehouseName : '未知仓库'),
        totalSlots: toNumber(item && item.totalSlots),
        usedSlots: toNumber(item && item.usedSlots),
        availableSlots: toNumber(item && item.availableSlots),
        saturation: Math.max(0, Math.min(100, toNumber(item && item.saturation))),
      })),
    },
    taskStats: { total, completed, pending },
    latestLogs: (Array.isArray(source.latestLogs) ? source.latestLogs : []).map((item) => ({
      operationType: String(item && item.operationType != null ? item.operationType : '操作'),
      operationContent: String(item && item.operationContent != null ? item.operationContent : ''),
      operationTime: String(item && item.operationTime != null ? item.operationTime : ''),
    })),
    // 地图点位：过滤坐标非法项，避免 ECharts geo 坐标异常
    warehouseGeo: (Array.isArray(source.warehouseGeo) ? source.warehouseGeo : []).map((item) => {
      const coord = Array.isArray(item && item.coord) ? item.coord : []
      return {
        name: String(item && item.name != null ? item.name : '未知仓库'),
        value: toNumber(item && item.value),
        coord: [Number(coord[0]), Number(coord[1])],
      }
    }).filter((item) => Number.isFinite(item.coord[0]) && Number.isFinite(item.coord[1])),
  }
}

/* ===================== 时钟与缩放 ===================== */
const now = ref(new Date())
let clockTimer = null

const clockDate = computed(() => {
  const date = now.value
  return date.getFullYear() + '-' + pad2(date.getMonth() + 1) + '-' + pad2(date.getDate()) + ' ' + WEEK_LABELS[date.getDay()]
})
const clockTime = computed(() => formatTime(now.value))

function computeScale() {
  const width = window.innerWidth || document.documentElement.clientWidth || DESIGN_WIDTH
  const height = window.innerHeight || document.documentElement.clientHeight || DESIGN_HEIGHT
  return Math.min(width / DESIGN_WIDTH, height / DESIGN_HEIGHT)
}

const stageScale = ref(typeof window !== 'undefined' ? computeScale() : 1)
const stageStyle = computed(() => ({
  transform: 'translate(-50%, -50%) scale(' + stageScale.value + ')',
}))
let scaleFrame = 0

function updateScale() {
  stageScale.value = computeScale()
}

function handleWindowResize() {
  if (scaleFrame) return
  scaleFrame = requestAnimationFrame(() => {
    scaleFrame = 0
    updateScale()
  })
}

/* ===================== 实时连接状态 ===================== */
const connectionStatus = ref('connecting')
const wsUrl = ref('')

const statusMeta = computed(() => {
  switch (connectionStatus.value) {
    case 'ws':
      return { text: '已连接实时推送', cls: 'is-ws', hint: 'WebSocket 实时推送中，服务端每 3 秒推送一次数据' }
    case 'polling':
      return { text: '轮询降级', cls: 'is-polling', hint: '实时推送不可用，已降级为 5 秒轮询，并在后台自动重连' }
    case 'connecting':
      return { text: '正在连接实时推送', cls: 'is-connecting', hint: '正在建立 WebSocket 连接，首屏已加载快照数据' }
    default:
      return { text: '连接已关闭', cls: 'is-closed', hint: '实时通道已关闭' }
  }
})

const statusTitle = computed(() => statusMeta.value.hint + '（' + (wsUrl.value || resolveScreenWsUrl()) + '）')

/* ===================== 数据状态与订阅 ===================== */
const screenData = ref(emptyData())
const hasData = ref(false)
const initialLoading = ref(true)
const initialError = ref('')
const dataSource = ref('')
const lastUpdateAt = ref(0)

const lastUpdateText = computed(() => {
  if (lastUpdateAt.value) return formatTime(new Date(lastUpdateAt.value))
  if (initialError.value) return '加载失败 · 重试中'
  return '--:--:--'
})

function emptyText(specificText) {
  if (!hasData.value) {
    if (initialLoading.value) return '数据加载中…'
    if (initialError.value) return '数据加载失败，正在自动重试…'
    return '等待数据推送…'
  }
  return specificText
}

// 实时推送每 3 秒一帧：业务数据未变化时跳过图表重绘，只刷新“数据更新”时间，避免图表闪烁
let lastDataSignature = ''
let lastLogsSignature = ''

function applyData(raw, meta = {}) {
  const normalized = normalizeScreenData(raw)
  const signature = JSON.stringify({
    weeklyInboundOutbound: normalized.weeklyInboundOutbound,
    goodsTop: normalized.goodsTop,
    tempHumidity: normalized.tempHumidity,
    warehouseCapacity: normalized.warehouseCapacity,
    taskStats: normalized.taskStats,
    latestLogs: normalized.latestLogs,
    warehouseGeo: normalized.warehouseGeo,
  })
  if (signature !== lastDataSignature) {
    lastDataSignature = signature
    screenData.value = normalized
    const logsSignature = JSON.stringify(normalized.latestLogs)
    if (logsSignature !== lastLogsSignature) {
      lastLogsSignature = logsSignature
      resetLogScroll()
    }
  }
  hasData.value = true
  initialError.value = ''
  lastUpdateAt.value = meta.receivedAt || Date.now()
  if (meta.source) dataSource.value = meta.source
  // 收到 WS 数据即视为实时通道生效（避免 onopen 与首帧之间的状态空窗）
  if (meta.source === 'ws' && connectionStatus.value !== 'ws') connectionStatus.value = 'ws'
}

async function loadInitialData() {
  initialLoading.value = true
  initialError.value = ''
  try {
    const data = await fetchScreenData()
    // 实时推送/轮询若已先拿到数据，则不用较慢的初始快照覆盖
    if (dataSource.value === 'ws' || dataSource.value === 'poll') return
    applyData(data, { source: 'initial', receivedAt: Date.now() })
  } catch (error) {
    if (!hasData.value) initialError.value = (error && error.message) || '大屏数据加载失败'
  } finally {
    initialLoading.value = false
  }
}

function handleRealtimeStatus(status, info = {}) {
  if (info.wsUrl) wsUrl.value = info.wsUrl
  if (status === 'closed') return
  connectionStatus.value = status
}

/* ===================== 操作日志自动滚动 ===================== */
const logsOffset = ref(0)
const logTransition = ref(true)
let logTimer = null
let logResetTimer = null

const latestLogs = computed(() => screenData.value.latestLogs)
const maxLogOffset = computed(() => Math.max(0, (latestLogs.value.length - LOG_VISIBLE_ROWS) * LOG_ROW_HEIGHT))
const logTrackStyle = computed(() => ({ transform: 'translateY(-' + logsOffset.value + 'px)' }))

function resetLogScroll() {
  logsOffset.value = 0
  logTransition.value = false
  if (logResetTimer) clearTimeout(logResetTimer)
  logResetTimer = setTimeout(() => {
    logTransition.value = true
    logResetTimer = null
  }, 60)
}

function tickLogScroll() {
  const maxOffset = maxLogOffset.value
  if (maxOffset <= 0) {
    if (logsOffset.value !== 0) logsOffset.value = 0
    return
  }
  const next = logsOffset.value + LOG_ROW_HEIGHT
  if (next > maxOffset) {
    // 滚到底后无动画回到顶部，等待下一轮
    logsOffset.value = 0
    logTransition.value = false
    if (logResetTimer) clearTimeout(logResetTimer)
    logResetTimer = setTimeout(() => {
      logTransition.value = true
      logResetTimer = null
    }, 60)
  } else {
    logTransition.value = true
    logsOffset.value = next
  }
}

/* ===================== 中国地图加载（失败仅降级地图模块） ===================== */
const mapState = ref('loading')
const mapError = ref('')
let chinaMapPromise = null

function loadChinaMap() {
  // 已注册过（如热更新/二次进入大屏）直接复用，避免重复请求约 0.6MB 的地图 JSON
  if (typeof echarts.getMap === 'function' && echarts.getMap('china')) {
    return Promise.resolve(true)
  }
  if (!chinaMapPromise) {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 10000)
    chinaMapPromise = fetch(MAP_URL, { cache: 'force-cache', signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('地图资源请求失败（HTTP ' + response.status + '）')
        return response.json()
      })
      .then((geoJson) => {
        if (!geoJson || !Array.isArray(geoJson.features) || geoJson.features.length === 0) {
          throw new Error('地图数据格式异常')
        }
        echarts.registerMap('china', geoJson)
        return true
      })
      .catch((error) => {
        chinaMapPromise = null // 失败后允许点击“重新加载地图”重试
        if (error && error.name === 'AbortError') throw new Error('地图资源加载超时')
        throw error
      })
      .finally(() => clearTimeout(timer))
  }
  return chinaMapPromise
}

async function loadMap() {
  if (mapState.value === 'ready') return
  mapState.value = 'loading'
  mapError.value = ''
  try {
    await loadChinaMap()
    if (unmounted) return
    mapState.value = 'ready'
  } catch (error) {
    if (unmounted) return
    mapState.value = 'error'
    mapError.value = (error && error.message) || '地图资源加载失败'
  }
}

function retryLoadMap() {
  if (mapState.value === 'loading') return
  mapState.value = 'loading'
  mapError.value = ''
  loadMap()
}

/* ===================== 各模块派生数据 ===================== */
// ---- 出入库趋势 ----
const hasTrendData = computed(() => screenData.value.weeklyInboundOutbound.dates.length > 0)
const trendSummary = computed(() => {
  const { inbound, outbound } = screenData.value.weeklyInboundOutbound
  const sum = (list) => list.reduce((total, item) => total + (Number(item) || 0), 0)
  return { inbound: sum(inbound), outbound: sum(outbound) }
})

const trendOption = computed(() => {
  const { dates, inbound, outbound } = screenData.value.weeklyInboundOutbound
  return {
    color: [PALETTE.cyan, PALETTE.orange],
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: 'rgba(34, 225, 255, 0.45)', width: 1 } },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        if (!list.length) return ''
        const head = '<div style="font-weight:600;color:#eaf8ff;margin-bottom:5px">' + escapeHtml(list[0].axisValueLabel || list[0].axisValue || '') + '</div>'
        const rows = list.map((item) => '<div style="display:flex;justify-content:space-between;gap:22px;line-height:1.7"><span>' + item.marker + escapeHtml(item.seriesName) + '</span><b style="color:' + (item.color || '#dff4ff') + '">' + escapeHtml(item.value) + ' 件</b></div>').join('')
        return head + rows
      },
    },
    legend: {
      data: ['入库量', '出库量'],
      top: 0,
      right: 2,
      itemWidth: 12,
      itemHeight: 6,
      itemGap: 14,
      icon: 'roundRect',
      textStyle: { color: '#a9c9e8', fontSize: 12 },
    },
    grid: { left: 6, right: 14, top: 34, bottom: 2, containLabel: true },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: dates.map(formatShortDate),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: PALETTE.axisLine } },
      axisLabel: { color: PALETTE.subText, fontSize: 11, margin: 10 },
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitNumber: 4,
      axisLabel: { color: PALETTE.subText, fontSize: 11 },
      splitLine: { lineStyle: { color: PALETTE.splitLine, type: 'dashed' } },
    },
    series: [
      {
        name: '入库量',
        type: 'line',
        smooth: 0.4,
        symbol: 'circle',
        symbolSize: 6,
        data: inbound,
        lineStyle: { width: 2, color: PALETTE.cyan, shadowColor: 'rgba(34, 225, 255, 0.65)', shadowBlur: 8 },
        itemStyle: { color: PALETTE.cyan, borderColor: '#06203b', borderWidth: 1.5 },
        areaStyle: { color: verticalGradient('rgba(34, 225, 255, 0.34)', 'rgba(34, 225, 255, 0.01)') },
      },
      {
        name: '出库量',
        type: 'line',
        smooth: 0.4,
        symbol: 'circle',
        symbolSize: 6,
        data: outbound,
        lineStyle: { width: 2, color: PALETTE.orange, shadowColor: 'rgba(255, 179, 71, 0.55)', shadowBlur: 8 },
        itemStyle: { color: PALETTE.orange, borderColor: '#06203b', borderWidth: 1.5 },
        areaStyle: { color: verticalGradient('rgba(255, 179, 71, 0.26)', 'rgba(255, 179, 71, 0.01)') },
      },
    ],
  }
})

// ---- 库存 TOP ----
const goodsTopList = computed(() => [...screenData.value.goodsTop].sort((a, b) => b.quantity - a.quantity).slice(0, GOODS_TOP_LIMIT))
const goodsTotal = computed(() => screenData.value.goodsTop.reduce((sum, item) => sum + item.quantity, 0))
const hasGoodsData = computed(() => screenData.value.goodsTop.length > 0)

const goodsOption = computed(() => {
  const list = goodsTopList.value
  const names = list.map((item) => item.name)
  const maxValue = Math.max(1, ...list.map((item) => item.quantity))
  const barWidth = list.length <= 4 ? 30 : list.length <= 6 ? 20 : 12
  return {
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(34, 225, 255, 0.06)' } },
      formatter: (params) => {
        const item = Array.isArray(params) ? params[0] : params
        const row = list[item.dataIndex] || {}
        return '<div style="font-weight:600;color:#eaf8ff;margin-bottom:5px">' + escapeHtml(row.name || '') + '</div>'
          + '<div style="display:flex;justify-content:space-between;gap:22px;line-height:1.7"><span>库存数量</span><b style="color:#22e1ff">' + escapeHtml(row.quantity) + ' 件</b></div>'
      },
    },
    grid: { left: 2, right: 52, top: 8, bottom: 8, containLabel: true },
    xAxis: { type: 'value', show: false, max: maxValue * 1.12 },
    yAxis: {
      type: 'category',
      inverse: true,
      data: names,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#c2def7', fontSize: 12, width: 104, overflow: 'truncate', margin: 12 },
    },
    series: [
      {
        name: '库存数量',
        type: 'bar',
        barWidth,
        data: list.map((item, index) => ({
          value: item.quantity,
          itemStyle: {
            color: goodsGradient(index),
            borderRadius: barWidth / 2,
            shadowBlur: 10,
            shadowColor: index < 3 ? 'rgba(255, 179, 71, 0.45)' : 'rgba(34, 225, 255, 0.4)',
          },
        })),
        showBackground: true,
        backgroundStyle: { color: 'rgba(58, 130, 200, 0.16)', borderRadius: barWidth / 2 },
        label: {
          show: true,
          position: 'right',
          distance: 10,
          color: '#e8f8ff',
          fontSize: 13,
          fontWeight: 700,
          fontFamily: 'Bahnschrift, Segoe UI, sans-serif',
          formatter: '{c}',
        },
        emphasis: { focus: 'series' },
      },
    ],
  }
})

// ---- 仓库温湿度（双 Y 轴：柱状温度 + 折线湿度） ----
const hasTempData = computed(() => screenData.value.tempHumidity.names.length > 0)

const tempOption = computed(() => {
  const { names, temperatures, humidities } = screenData.value.tempHumidity
  const barWidth = names.length <= 3 ? 26 : names.length <= 5 ? 18 : 12
  return {
    color: [PALETTE.orange, PALETTE.cyan],
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(34, 225, 255, 0.05)' } },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        if (!list.length) return ''
        const index = list[0].dataIndex
        const name = names[index] || list[0].axisValue || ''
        const rows = list.map((item) => {
          const isTemp = String(item.seriesName).indexOf('温度') >= 0
          return '<div style="display:flex;justify-content:space-between;gap:22px;line-height:1.7"><span>' + item.marker + escapeHtml(item.seriesName) + '</span><b style="color:' + (item.color || '#dff4ff') + '">' + escapeHtml(item.value) + (isTemp ? ' °C' : ' %') + '</b></div>'
        }).join('')
        return '<div style="font-weight:600;color:#eaf8ff;margin-bottom:5px">' + escapeHtml(name) + '</div>' + rows
      },
    },
    legend: {
      data: ['温度(°C)', '湿度(%)'],
      top: 0,
      right: 2,
      itemWidth: 12,
      itemHeight: 6,
      itemGap: 12,
      icon: 'roundRect',
      textStyle: { color: '#a9c9e8', fontSize: 12 },
    },
    grid: { left: 6, right: 8, top: 34, bottom: 2, containLabel: true },
    xAxis: {
      type: 'category',
      data: names,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: PALETTE.axisLine } },
      axisLabel: { color: PALETTE.subText, fontSize: 11, interval: 0, margin: 10, formatter: (value) => truncateText(value, 6) },
    },
    yAxis: [
      {
        type: 'value',
        name: '°C',
        nameTextStyle: { color: '#ffb347', fontSize: 11, padding: [0, 0, 0, -8] },
        splitNumber: 4,
        axisLabel: { color: PALETTE.subText, fontSize: 11 },
        splitLine: { lineStyle: { color: PALETTE.splitLine, type: 'dashed' } },
      },
      {
        type: 'value',
        name: '%',
        nameTextStyle: { color: '#22e1ff', fontSize: 11, padding: [0, 0, 0, 0] },
        splitNumber: 4,
        axisLabel: { color: PALETTE.subText, fontSize: 11 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '温度(°C)',
        type: 'bar',
        yAxisIndex: 0,
        data: temperatures,
        barWidth,
        itemStyle: { borderRadius: [4, 4, 0, 0], color: verticalGradient('#ffb347', 'rgba(255, 138, 61, 0.12)') },
      },
      {
        name: '湿度(%)',
        type: 'line',
        yAxisIndex: 1,
        data: humidities,
        smooth: 0.35,
        symbol: 'circle',
        symbolSize: 7,
        z: 4,
        lineStyle: { width: 2, color: PALETTE.cyan, shadowColor: 'rgba(34, 225, 255, 0.65)', shadowBlur: 8 },
        itemStyle: { color: PALETTE.cyan, borderColor: '#06182f', borderWidth: 2 },
      },
    ],
  }
})

// ---- 仓库容量饱和度（横向进度条式柱状图 + 顶部合计） ----
const hasCapacityData = computed(() => screenData.value.warehouseCapacity.warehouses.length > 0)

const capacitySummary = computed(() => {
  const rows = screenData.value.warehouseCapacity.warehouses
  const totalSlots = rows.reduce((sum, item) => sum + item.totalSlots, 0)
  const usedSlots = rows.reduce((sum, item) => sum + item.usedSlots, 0)
  const availableSlots = rows.reduce((sum, item) => sum + item.availableSlots, 0)
  const rate = totalSlots > 0 ? Math.round((usedSlots / totalSlots) * 1000) / 10 : 0
  return { totalSlots, usedSlots, availableSlots, rate }
})

const capacityOption = computed(() => {
  const rows = screenData.value.warehouseCapacity.warehouses
  const barWidth = rows.length <= 4 ? 26 : 14
  return {
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(34, 225, 255, 0.05)' } },
      formatter: (params) => {
        const item = Array.isArray(params) ? params[0] : params
        const row = rows[item.dataIndex] || {}
        return '<div style="font-weight:600;color:#eaf8ff;margin-bottom:5px">' + escapeHtml(row.warehouseName || '') + '</div>'
          + '<div style="line-height:1.75">饱和度：<b style="color:#ffd166">' + escapeHtml(row.saturation) + '%</b></div>'
          + '<div style="line-height:1.75">已用：' + escapeHtml(row.usedSlots) + ' / 总量：' + escapeHtml(row.totalSlots) + '</div>'
          + '<div style="line-height:1.75">可用：' + escapeHtml(row.availableSlots) + ' 库位</div>'
      },
    },
    grid: { left: 2, right: 58, top: 10, bottom: 2, containLabel: true },
    xAxis: {
      type: 'value',
      min: 0,
      max: 100,
      interval: 25,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#6f9cc2', fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: 'rgba(88, 165, 235, 0.1)', type: 'dashed' } },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map((item) => item.warehouseName),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#c2def7', fontSize: 12, width: 96, overflow: 'truncate', margin: 12 },
    },
    series: [
      {
        name: '容量饱和度',
        type: 'bar',
        barWidth,
        data: rows.map((item) => ({
          value: item.saturation,
          itemStyle: {
            color: capacityGradient(item.saturation),
            borderRadius: barWidth / 2,
            shadowBlur: 10,
            shadowColor: 'rgba(34, 225, 255, 0.35)',
          },
        })),
        showBackground: true,
        backgroundStyle: { color: 'rgba(58, 130, 200, 0.18)', borderRadius: barWidth / 2 },
        label: {
          show: true,
          position: 'right',
          distance: 10,
          color: '#e8f8ff',
          fontSize: 14,
          fontWeight: 700,
          fontFamily: 'Bahnschrift, Segoe UI, sans-serif',
          formatter: '{c}%',
        },
      },
    ],
  }
})

// ---- 仓库地图 ----
const geoList = computed(() => [...screenData.value.warehouseGeo].sort((a, b) => b.value - a.value))
const geoTotalValue = computed(() => geoList.value.reduce((sum, item) => sum + item.value, 0))

function geoBarWidth(value) {
  const max = Math.max(1, ...geoList.value.map((item) => item.value))
  return Math.max(8, Math.min(100, Math.round((Number(value) || 0) / max * 100)))
}

/**
 * 计算地图视野（boundingCoords：[[左上经度, 左上纬度], [右下经度, 右下纬度]]）。
 * 默认聚焦到仓库分布区域（如当前 3 个仓库集中在山东，自动放大到山东及周边，避免全国视角下点位与标签拥挤）；
 * 若仓库分布更广则自动扩大视野覆盖全部点位；无点位时回退到全国视野。
 */
function computeMapView(points) {
  if (!points.length) {
    return [[CHINA_BOUNDS.minLng, CHINA_BOUNDS.maxLat], [CHINA_BOUNDS.maxLng, CHINA_BOUNDS.minLat]]
  }
  let minLng = Infinity
  let maxLng = -Infinity
  let minLat = Infinity
  let maxLat = -Infinity
  points.forEach((point) => {
    minLng = Math.min(minLng, point.coord[0])
    maxLng = Math.max(maxLng, point.coord[0])
    minLat = Math.min(minLat, point.coord[1])
    maxLat = Math.max(maxLat, point.coord[1])
  })
  const centerLng = (minLng + maxLng) / 2
  const centerLat = (minLat + maxLat) / 2
  const spanLng = maxLng - minLng
  const spanLat = maxLat - minLat
  let viewLng = Math.min(CHINA_BOUNDS.maxLng - CHINA_BOUNDS.minLng, Math.max(10.5, spanLng * 2.4 + 3))
  let viewLat = Math.min(CHINA_BOUNDS.maxLat - CHINA_BOUNDS.minLat, Math.max(5.2, spanLat * 2.4 + 2.6))
  // 标签主要显示在点位右侧/上方，视野整体略向东偏移，为标签留出空间
  const shiftLng = viewLng * 0.08
  let west = centerLng - viewLng / 2 + shiftLng
  let east = centerLng + viewLng / 2 + shiftLng
  let south = centerLat - viewLat / 2
  let north = centerLat + viewLat / 2
  // 超出中国范围时整体平移回界内
  if (west < CHINA_BOUNDS.minLng) {
    east += CHINA_BOUNDS.minLng - west
    west = CHINA_BOUNDS.minLng
  }
  if (east > CHINA_BOUNDS.maxLng) {
    west -= east - CHINA_BOUNDS.maxLng
    east = CHINA_BOUNDS.maxLng
  }
  if (south < CHINA_BOUNDS.minLat) {
    north += CHINA_BOUNDS.minLat - south
    south = CHINA_BOUNDS.minLat
  }
  if (north > CHINA_BOUNDS.maxLat) {
    south -= north - CHINA_BOUNDS.maxLat
    north = CHINA_BOUNDS.maxLat
  }
  return [[west, north], [east, south]]
}

const mapOption = computed(() => {
  const points = geoList.value
  const capacityByName = new Map(
    screenData.value.warehouseCapacity.warehouses.map((item) => [item.warehouseName, item])
  )
  const maxValue = Math.max(1, ...points.map((item) => item.value))

  // 标签方位轮换（右 → 上 → 下 → 左），避免相邻仓库（如济南/青岛/威海）标签互相遮挡
  const labelPositions = ['right', 'top', 'bottom', 'left']
  const positionByName = new Map()
  ;[...points].sort((a, b) => a.coord[0] - b.coord[0]).forEach((item, index) => {
    positionByName.set(item.name, labelPositions[index % labelPositions.length])
  })

  const scatterData = points.map((item) => {
    const capacity = capacityByName.get(item.name)
    return {
      name: item.name,
      // value: [经度, 纬度, 库存量]，effectScatter 用前两位定位、第三位控制气泡大小
      value: [item.coord[0], item.coord[1], item.value],
      rawQuantity: item.value,
      saturation: capacity ? capacity.saturation : null,
      label: { position: positionByName.get(item.name) || 'right' },
    }
  })

  return {
    tooltip: {
      ...TOOLTIP_STYLE,
      trigger: 'item',
      formatter: (params) => {
        const data = params.data || {}
        if (!Array.isArray(data.value)) return ''
        const saturationHtml = data.saturation != null
          ? '<br/><span style="color:#9fc4e6">容量饱和度：</span><b style="color:#ffd166">' + escapeHtml(data.saturation) + '%</b>'
          : ''
        return '<div style="font-size:13px;font-weight:600;color:#eaf8ff;margin-bottom:5px">' + escapeHtml(data.name) + '</div>'
          + '<div style="line-height:1.7"><span style="color:#9fc4e6">库存量：</span><b style="color:#22e1ff">' + escapeHtml(data.rawQuantity) + '</b> 件</div>'
          + saturationHtml
          + '<div style="line-height:1.7;color:#7ea4c4;font-size:11px">坐标：' + escapeHtml(data.value[0]) + ', ' + escapeHtml(data.value[1]) + '</div>'
      },
    },
    geo: {
      map: 'china',
      roam: false,
      silent: true,
      aspectScale: 0.75,
      left: 4,
      right: 4,
      top: 4,
      bottom: 4,
      boundingCoords: computeMapView(points),
      label: { show: false },
      itemStyle: {
        areaColor: verticalGradient('#123a63', '#081d39'),
        borderColor: 'rgba(77, 170, 255, 0.58)',
        borderWidth: 0.9,
        shadowColor: 'rgba(20, 120, 220, 0.5)',
        shadowBlur: 14,
      },
      emphasis: { disabled: true },
      select: { disabled: true },
    },
    series: [
      {
        name: '仓库库存',
        type: 'effectScatter',
        coordinateSystem: 'geo',
        zlevel: 2,
        data: scatterData,
        symbolSize: (value) => {
          const quantity = Number(value && value[2]) || 0
          return 11 + Math.round((quantity / maxValue) * 9) // 气泡 11~20px，大小映射库存量
        },
        showEffectOn: 'render',
        rippleEffect: { brushType: 'stroke', scale: 3.4, period: 4.2, number: 3 },
        itemStyle: {
          color: '#ffbf5a',
          borderColor: '#fff1cf',
          borderWidth: 1,
          shadowColor: 'rgba(255, 180, 80, 0.9)',
          shadowBlur: 12,
        },
        label: {
          show: true,
          position: 'right',
          distance: 9,
          formatter: (params) => '{name|' + params.name + '}\n{value|库存 ' + params.value[2] + ' 件}',
          rich: {
            name: { color: '#f0fbff', fontSize: 13, fontWeight: 700, lineHeight: 20, textShadowColor: 'rgba(0, 8, 20, 0.95)', textShadowBlur: 6 },
            value: { color: '#ffd57e', fontSize: 12, fontWeight: 600, lineHeight: 18, textShadowColor: 'rgba(0, 8, 20, 0.95)', textShadowBlur: 6 },
          },
        },
        emphasis: { scale: 1.2, itemStyle: { color: '#ffe0a3', borderColor: '#ffffff' } },
      },
    ],
  }
})

/* ===================== 任务统计 ===================== */
const taskStats = computed(() => screenData.value.taskStats)
const completionRate = computed(() => {
  const { total, completed } = taskStats.value
  if (!total) return 0
  return Math.max(0, Math.min(100, Math.round((completed / total) * 100)))
})

/* ===================== 生命周期 ===================== */
let unmounted = false
let previousTitle = ''
let previousOverflow = ''

onMounted(() => {
  unmounted = false
  previousTitle = document.title
  document.title = '实时数据大屏 · 预制菜 WMS'
  previousOverflow = document.documentElement.style.overflow
  document.documentElement.style.overflow = 'hidden'

  // 实时时钟：每秒刷新
  now.value = new Date()
  clockTimer = setInterval(() => {
    now.value = new Date()
  }, 1000)

  // 1920x1080 等比缩放，适配任意分辨率
  updateScale()
  window.addEventListener('resize', handleWindowResize)

  // 地图与业务数据并行加载、互不阻塞：地图失败只降级地图模块
  loadMap()
  loadInitialData()

  // 启动单例实时通道（内部处理指数退避重连、5 秒轮询降级、WS 恢复切回）
  screenRealtime.start({
    onData: (data, meta) => applyData(data, meta),
    onStatus: (status, info) => handleRealtimeStatus(status, info),
  })

  // 最新操作日志自动滚动
  if (logTimer) clearInterval(logTimer)
  logTimer = setInterval(tickLogScroll, LOG_SCROLL_INTERVAL)
})

onBeforeUnmount(() => {
  unmounted = true
  if (clockTimer) {
    clearInterval(clockTimer)
    clockTimer = null
  }
  if (logTimer) {
    clearInterval(logTimer)
    logTimer = null
  }
  if (logResetTimer) {
    clearTimeout(logResetTimer)
    logResetTimer = null
  }
  if (scaleFrame) {
    cancelAnimationFrame(scaleFrame)
    scaleFrame = 0
  }
  window.removeEventListener('resize', handleWindowResize)
  // 页面销毁：关闭 WebSocket、重连定时器、轮询定时器与看门狗
  screenRealtime.stop()
  document.title = previousTitle
  document.documentElement.style.overflow = previousOverflow
})
</script>

<style scoped>
/* ===================== 整屏与缩放 ===================== */
.screen-viewport {
  position: fixed;
  inset: 0;
  z-index: 2000;
  overflow: hidden;
  background: #030812;
  color: #d9ecff;
  font-family: 'Microsoft YaHei', 'PingFang SC', 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.screen-stage {
  position: absolute;
  top: 50%;
  left: 50%;
  display: flex;
  flex-direction: column;
  width: 1920px;
  height: 1080px;
  padding: 14px 22px 16px;
  overflow: hidden;
  background:
    radial-gradient(ellipse 58% 42% at 50% 0%, rgba(30, 120, 230, 0.3), transparent 70%),
    radial-gradient(ellipse 46% 40% at 100% 100%, rgba(0, 170, 200, 0.14), transparent 70%),
    radial-gradient(ellipse 40% 36% at 0% 100%, rgba(40, 90, 220, 0.14), transparent 70%),
    linear-gradient(155deg, #071427 0%, #050e1d 46%, #06152a 100%);
  box-shadow: 0 0 120px rgba(0, 0, 0, 0.7);
  transform-origin: center center;
  will-change: transform;
}

/* 背景网格（仅装饰，不影响交互） */
.screen-stage::before {
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  content: '';
  background-image:
    linear-gradient(rgba(56, 150, 235, 0.06) 1px, transparent 1px),
    linear-gradient(90deg, rgba(56, 150, 235, 0.06) 1px, transparent 1px);
  background-size: 48px 48px;
  -webkit-mask-image: radial-gradient(ellipse at 50% 42%, #000 28%, transparent 88%);
  mask-image: radial-gradient(ellipse at 50% 42%, #000 28%, transparent 88%);
}

.screen-stage > * {
  position: relative;
  z-index: 1;
}

.screen-stage *,
.screen-stage *::before,
.screen-stage *::after {
  box-sizing: border-box;
}

/* ===================== 顶部信息条 ===================== */
.screen-header {
  position: relative;
  display: flex;
  flex: 0 0 86px;
  align-items: center;
  justify-content: space-between;
  height: 86px;
  margin-bottom: 14px;
  border-bottom: 1px solid rgba(64, 160, 255, 0.22);
}

.screen-header::after {
  position: absolute;
  bottom: -1px;
  left: 24%;
  right: 24%;
  height: 2px;
  content: '';
  background: linear-gradient(90deg, transparent, rgba(34, 225, 255, 0.95) 32%, rgba(255, 179, 71, 0.85) 50%, rgba(34, 225, 255, 0.95) 68%, transparent);
  filter: drop-shadow(0 0 6px rgba(34, 225, 255, 0.8));
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  z-index: 2;
}

.brand-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
  font-size: 14px;
  font-weight: 800;
  letter-spacing: 1px;
  color: #e9fcff;
  background: linear-gradient(145deg, rgba(34, 225, 255, 0.24), rgba(37, 99, 235, 0.32));
  border: 1px solid rgba(34, 225, 255, 0.78);
  box-shadow: 0 0 18px rgba(34, 225, 255, 0.35), inset 0 0 12px rgba(34, 225, 255, 0.22);
  clip-path: polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%);
}

.brand-name {
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 2px;
  color: #e8f8ff;
  text-shadow: 0 0 12px rgba(34, 190, 255, 0.45);
}

.brand-sub {
  margin-top: 3px;
  font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
  font-size: 10px;
  letter-spacing: 2.4px;
  color: #5f8db5;
}

.header-center {
  position: absolute;
  top: 0;
  left: 50%;
  display: flex;
  align-items: center;
  gap: 18px;
  height: 86px;
  pointer-events: none;
  transform: translateX(-50%);
}

.header-title-box {
  text-align: center;
}

.header-title {
  margin: 0;
  font-size: 38px;
  font-weight: 800;
  line-height: 1.08;
  letter-spacing: 10px;
  text-indent: 10px;
  color: transparent;
  background: linear-gradient(180deg, #ffffff 8%, #b9f2ff 48%, #38b6ff 100%);
  -webkit-background-clip: text;
  background-clip: text;
  filter: drop-shadow(0 0 16px rgba(34, 200, 255, 0.45));
}

.header-subtitle {
  margin-top: 4px;
  font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
  font-size: 10px;
  letter-spacing: 4.2px;
  color: #6aa2cd;
}

.header-wing {
  position: relative;
  width: 110px;
  height: 2px;
  background: linear-gradient(90deg, transparent, rgba(34, 225, 255, 0.75));
}

.header-wing::after {
  position: absolute;
  top: -3px;
  right: -5px;
  width: 8px;
  height: 8px;
  content: '';
  background: #22e1ff;
  box-shadow: 0 0 10px #22e1ff;
  transform: rotate(45deg);
}

.header-wing--right {
  transform: scaleX(-1);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
  z-index: 2;
}

.status-block {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.live-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 26px;
  padding: 0 10px;
  font-size: 12px;
  letter-spacing: 0.5px;
  color: #74f0c4;
  background: rgba(10, 40, 42, 0.55);
  border: 1px solid rgba(47, 230, 168, 0.4);
  border-radius: 13px;
}

.status-dot {
  width: 7px;
  height: 7px;
  background: currentColor;
  border-radius: 50%;
  box-shadow: 0 0 8px currentColor;
}

.live-status.is-ws {
  color: #4ff0c0;
  background: rgba(9, 48, 42, 0.55);
  border-color: rgba(47, 230, 168, 0.5);
}

.live-status.is-ws .status-dot {
  animation: pulse-dot 1.6s ease-in-out infinite;
}

.live-status.is-polling {
  color: #ffbe6b;
  background: rgba(58, 34, 8, 0.55);
  border-color: rgba(255, 179, 71, 0.55);
}

.live-status.is-polling .status-dot {
  animation: pulse-dot 1s ease-in-out infinite;
}

.live-status.is-connecting {
  color: #6bc8ff;
  background: rgba(10, 36, 66, 0.55);
  border-color: rgba(60, 160, 255, 0.45);
}

.live-status.is-connecting .status-dot {
  animation: pulse-dot 1.2s ease-in-out infinite;
}

.live-status.is-closed {
  color: #ff7d93;
  border-color: rgba(255, 92, 122, 0.45);
}

.status-extra {
  padding: 0 4px;
  font-family: 'Bahnschrift', 'Consolas', monospace;
  font-size: 10px;
  background: rgba(255, 179, 71, 0.18);
  border-radius: 3px;
}

.update-text {
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: #6f9cc2;
  letter-spacing: 0.4px;
}

.clock {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  padding-left: 16px;
  line-height: 1.1;
  border-left: 1px solid rgba(64, 160, 255, 0.22);
}

.clock-date {
  font-size: 12px;
  letter-spacing: 1px;
  color: #8db6d8;
}

.clock-time {
  margin-top: 3px;
  font-family: 'Bahnschrift', 'DIN Alternate', 'Consolas', 'Courier New', monospace;
  font-size: 28px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: 2px;
  color: #eafaff;
  text-shadow: 0 0 14px rgba(34, 225, 255, 0.55);
}

/* ===================== 主体栅格 ===================== */
.screen-main {
  display: grid;
  flex: 1;
  grid-template-columns: 440px minmax(0, 1fr) 440px;
  gap: 16px;
  min-height: 0;
}

.screen-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  min-height: 0;
}

.panel-trend,
.panel-temp {
  flex: 0 0 380px;
  height: 380px;
}

.panel-goods,
.panel-capacity {
  flex: 1;
  min-height: 0;
}

.panel-map {
  flex: 1;
  min-height: 0;
}

.panel-task {
  flex: 0 0 318px;
  height: 318px;
}

/* ===================== 通用面板 ===================== */
.panel {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 12px 16px 14px;
  overflow: hidden;
  background: linear-gradient(180deg, rgba(12, 35, 66, 0.82) 0%, rgba(6, 20, 42, 0.9) 100%);
  border: 1px solid rgba(58, 155, 255, 0.26);
  border-radius: 6px;
  box-shadow: inset 0 0 24px rgba(22, 98, 180, 0.12), 0 0 16px rgba(0, 70, 150, 0.14);
}

.panel::before {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  height: 2px;
  pointer-events: none;
  content: '';
  background: linear-gradient(90deg, transparent, rgba(34, 225, 255, 0.9) 20%, rgba(54, 160, 255, 0.5) 55%, transparent 90%);
  opacity: 0.85;
}

.panel::after {
  position: absolute;
  top: 0;
  left: 0;
  width: 16px;
  height: 16px;
  pointer-events: none;
  content: '';
  border-top: 2px solid #22e1ff;
  border-left: 2px solid #22e1ff;
  border-top-left-radius: 6px;
  opacity: 0.85;
}

.panel-header {
  position: relative;
  z-index: 3;
  display: flex;
  flex: 0 0 34px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 34px;
  margin-bottom: 6px;
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: 1px;
  color: #e8f7ff;
  white-space: nowrap;
  text-shadow: 0 0 12px rgba(74, 190, 255, 0.35);
}

.panel-title::before {
  flex: 0 0 4px;
  width: 4px;
  height: 16px;
  content: '';
  background: linear-gradient(180deg, #6ff3ff, #1f8fff);
  border-radius: 2px;
  box-shadow: 0 0 10px rgba(34, 225, 255, 0.8);
}

.panel-title-tag {
  padding: 2px 6px;
  font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
  font-size: 10px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: 1.2px;
  color: #6f9dc6;
  white-space: nowrap;
  background: rgba(20, 64, 110, 0.35);
  border: 1px solid rgba(79, 158, 235, 0.28);
  border-radius: 2px;
}

.panel-extra {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #86aecf;
  white-space: nowrap;
}

.extra-item {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.extra-item b {
  margin: 0 1px;
  font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
  font-size: 14px;
  font-weight: 700;
  color: #dff4ff;
}

.extra-item--cyan b,
b.is-cyan {
  color: #22e1ff;
}

.extra-item--orange b,
b.is-amber {
  color: #ffb347;
}

b.is-green {
  color: #4ff0c0;
}

.extra-divider {
  width: 1px;
  height: 10px;
  background: rgba(79, 158, 235, 0.35);
}

.panel-body {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
}

.panel-body--chart {
  overflow: hidden;
}

.chart-empty {
  position: absolute;
  inset: 0;
  z-index: 4;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  letter-spacing: 1px;
  color: #7fa3c4;
  pointer-events: none;
  background: rgba(4, 13, 28, 0.42);
}

/* ===================== 地图模块 ===================== */
.panel-body--map {
  position: relative;
}

.map-legend {
  position: absolute;
  bottom: 6px;
  left: 8px;
  z-index: 3;
  display: flex;
  gap: 16px;
  font-size: 11px;
  color: #8fb6d8;
  pointer-events: none;
}

.map-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.legend-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  background: #22e1ff;
  border-radius: 50%;
  box-shadow: 0 0 8px rgba(34, 225, 255, 0.8);
}

.legend-dot--amber {
  background: #ffbf5a;
  box-shadow: 0 0 8px rgba(255, 191, 90, 0.85);
}

.legend-dot--cyan {
  background: #22e1ff;
  box-shadow: 0 0 8px rgba(34, 225, 255, 0.85);
}

.legend-dot--red {
  background: #ff5c7a;
  box-shadow: 0 0 8px rgba(255, 92, 122, 0.85);
}

.legend-ripple {
  display: inline-block;
  width: 11px;
  height: 11px;
  border: 1px solid rgba(255, 191, 90, 0.9);
  border-radius: 50%;
  box-shadow: 0 0 0 3px rgba(255, 191, 90, 0.16), 0 0 10px rgba(255, 191, 90, 0.5);
}

.map-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  height: 550px;
  color: #8fb6d8;
}

.map-loading-ring {
  width: 38px;
  height: 38px;
  border: 2px solid rgba(34, 225, 255, 0.18);
  border-top-color: #22e1ff;
  border-radius: 50%;
  box-shadow: 0 0 14px rgba(34, 225, 255, 0.35);
  animation: spin 1s linear infinite;
}

.map-state-text {
  font-size: 14px;
  letter-spacing: 1px;
  color: #b8dcf7;
}

.map-state-sub {
  font-family: 'Bahnschrift', 'Consolas', monospace;
  font-size: 11px;
  color: #5f8db5;
}

/* 地图加载失败降级视图 */
.map-fallback {
  display: flex;
  flex-direction: column;
  height: 550px;
  padding: 6px 4px 0;
}

.fallback-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  background: rgba(64, 34, 8, 0.35);
  border: 1px solid rgba(255, 179, 71, 0.32);
  border-radius: 4px;
}

.fallback-icon {
  display: flex;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-family: 'Bahnschrift', sans-serif;
  font-size: 15px;
  font-weight: 700;
  color: #1a0e00;
  background: #ffb347;
  border-radius: 50%;
  box-shadow: 0 0 12px rgba(255, 179, 71, 0.6);
}

.fallback-info {
  flex: 1;
  min-width: 0;
}

.fallback-title {
  font-size: 13px;
  font-weight: 600;
  color: #ffd9a3;
}

.fallback-desc {
  margin-top: 2px;
  overflow: hidden;
  font-size: 11px;
  color: #b08a60;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fallback-retry {
  flex: 0 0 auto;
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
  color: #ffd9a3;
  cursor: pointer;
  background: rgba(255, 179, 71, 0.14);
  border: 1px solid rgba(255, 179, 71, 0.55);
  border-radius: 3px;
  transition: all 0.2s ease;
}

.fallback-retry:hover {
  color: #1a0e00;
  background: #ffb347;
}

.geo-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 12px;
  justify-content: center;
  padding: 14px 8px;
  overflow: hidden;
}

.geo-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.geo-rank {
  flex: 0 0 26px;
  font-family: 'Bahnschrift', 'Consolas', monospace;
  font-size: 16px;
  font-weight: 700;
  color: #ffbf5a;
}

.geo-main {
  flex: 1;
  min-width: 0;
}

.geo-name-line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 6px;
}

.geo-name {
  font-size: 14px;
  font-weight: 600;
  color: #e8f7ff;
}

.geo-value {
  font-size: 12px;
  color: #8fb6d8;
}

.geo-value b {
  font-family: 'Bahnschrift', sans-serif;
  font-size: 16px;
  color: #ffd166;
}

.geo-bar {
  height: 8px;
  overflow: hidden;
  background: rgba(58, 130, 200, 0.2);
  border-radius: 4px;
}

.geo-bar-fill {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #ff9f43, #ffd166);
  border-radius: 4px;
  box-shadow: 0 0 10px rgba(255, 179, 71, 0.45);
  transition: width 0.5s ease;
}

.geo-coord {
  flex: 0 0 128px;
  font-family: 'Bahnschrift', 'Consolas', monospace;
  font-size: 11px;
  color: #6f9cc2;
  text-align: right;
}

.geo-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  color: #7fa3c4;
}

.fallback-foot {
  padding-top: 8px;
  font-size: 10px;
  color: #5c86ab;
  text-align: center;
  border-top: 1px dashed rgba(64, 150, 235, 0.16);
}

/* ===================== 任务统计 + 日志 ===================== */
.task-body {
  display: flex;
  flex: 1;
  gap: 18px;
  min-height: 0;
}

.task-stats {
  display: flex;
  flex: 0 0 286px;
  flex-direction: column;
  gap: 10px;
  width: 286px;
  padding-right: 18px;
  border-right: 1px solid rgba(64, 160, 255, 0.16);
}

.task-stat-row {
  display: flex;
  flex: 0 0 118px;
  gap: 8px;
  height: 118px;
}

.task-stat {
  position: relative;
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  min-width: 0;
  overflow: hidden;
  background: linear-gradient(180deg, rgba(20, 62, 112, 0.42), rgba(8, 26, 52, 0.5));
  border: 1px solid rgba(58, 155, 255, 0.22);
  border-radius: 4px;
}

.task-stat::before {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  height: 2px;
  content: '';
  background: linear-gradient(90deg, transparent, currentColor, transparent);
  opacity: 0.9;
}

.task-stat-label {
  font-size: 12px;
  letter-spacing: 0.5px;
  color: #8fb6d8;
}

.task-stat-value {
  font-family: 'Bahnschrift', 'DIN Alternate', 'Segoe UI', sans-serif;
  font-size: 36px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
  color: #eafaff;
  text-shadow: 0 0 14px rgba(34, 225, 255, 0.45);
}

.task-stat-unit {
  font-size: 10px;
  color: #6f9cc2;
}

.task-stat--total {
  color: #22e1ff;
}

.task-stat--done {
  color: #2fe6a8;
}

.task-stat--done .task-stat-value {
  color: #6ff7cb;
  text-shadow: 0 0 14px rgba(47, 230, 168, 0.5);
}

.task-stat--pending {
  color: #ffb347;
}

.task-stat--pending .task-stat-value {
  color: #ffd166;
  text-shadow: 0 0 14px rgba(255, 179, 71, 0.5);
}

.task-progress {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  gap: 8px;
  min-height: 0;
}

.task-progress-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  font-size: 13px;
  color: #b7d6f2;
}

.task-progress-head b {
  font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
  font-size: 20px;
  font-weight: 700;
  color: #4ff0c0;
  text-shadow: 0 0 12px rgba(47, 230, 168, 0.45);
}

.task-progress-track {
  position: relative;
  height: 10px;
  overflow: hidden;
  background: rgba(58, 130, 200, 0.2);
  border-radius: 5px;
  box-shadow: inset 0 0 6px rgba(0, 0, 0, 0.35);
}

.task-progress-fill {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #1f8fff, #22e1ff 55%, #4ff0c0);
  border-radius: 5px;
  box-shadow: 0 0 12px rgba(34, 225, 255, 0.55);
  transition: width 0.6s ease;
}

.task-progress-foot {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: #7fa3c4;
}

.task-progress-tip {
  color: #ffbe6b;
}

.log-panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.log-head {
  display: flex;
  flex: 0 0 24px;
  align-items: center;
  justify-content: space-between;
  height: 24px;
  margin-bottom: 6px;
}

.log-title {
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.5px;
  color: #cfe8ff;
}

.log-live {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: #61d9b6;
}

.log-live-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  background: #4ff0c0;
  border-radius: 50%;
  box-shadow: 0 0 8px rgba(79, 240, 192, 0.9);
  animation: pulse-dot 1.4s ease-in-out infinite;
}

.log-viewport {
  position: relative;
  flex: 0 0 192px;
  height: 192px;
  overflow: hidden;
  -webkit-mask-image: linear-gradient(180deg, transparent 0, #000 8px, #000 calc(100% - 10px), transparent 100%);
  mask-image: linear-gradient(180deg, transparent 0, #000 8px, #000 calc(100% - 10px), transparent 100%);
}

.log-track {
  will-change: transform;
  transition: transform 0.55s cubic-bezier(0.22, 0.61, 0.36, 1);
}

.log-track.is-no-transition {
  transition: none;
}

.log-row {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 48px;
  border-bottom: 1px dashed rgba(64, 150, 235, 0.12);
}

.log-index {
  flex: 0 0 16px;
  font-family: 'Bahnschrift', 'Consolas', monospace;
  font-size: 10px;
  color: #4f7ca3;
}

.log-time {
  flex: 0 0 56px;
  font-family: 'Bahnschrift', 'Consolas', monospace;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: #8fb6d8;
}

.log-tag {
  flex: 0 0 auto;
  min-width: 44px;
  max-width: 66px;
  height: 20px;
  padding: 0 6px;
  overflow: hidden;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 1px solid;
  border-radius: 2px;
}

.log-tag--in {
  color: #6ff7cb;
  background: rgba(47, 230, 168, 0.12);
  border-color: rgba(47, 230, 168, 0.42);
}

.log-tag--out {
  color: #ffd08a;
  background: rgba(255, 179, 71, 0.12);
  border-color: rgba(255, 179, 71, 0.45);
}

.log-tag--qc {
  color: #c4b5fd;
  background: rgba(167, 139, 250, 0.12);
  border-color: rgba(167, 139, 250, 0.45);
}

.log-tag--check {
  color: #7dd3fc;
  background: rgba(56, 189, 248, 0.12);
  border-color: rgba(56, 189, 248, 0.42);
}

.log-tag--adjust {
  color: #ffd166;
  background: rgba(255, 209, 102, 0.1);
  border-color: rgba(255, 209, 102, 0.4);
}

.log-tag--default {
  color: #a9c9e8;
  background: rgba(120, 160, 200, 0.12);
  border-color: rgba(120, 160, 200, 0.35);
}

.log-content {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  color: #b9d4ec;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.log-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 192px;
  font-size: 13px;
  color: #6f95b7;
}

.log-foot {
  display: flex;
  justify-content: space-between;
  margin-top: auto;
  padding-top: 6px;
  font-size: 10px;
  color: #5c86ab;
}

/* ===================== 容量模块 ===================== */
.panel-body--capacity {
  display: flex;
  flex-direction: column;
}

.capacity-summary {
  display: flex;
  flex: 0 0 62px;
  gap: 10px;
  height: 62px;
  margin-bottom: 8px;
}

.cap-tile {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
  background: linear-gradient(135deg, rgba(16, 54, 98, 0.5), rgba(7, 24, 48, 0.55));
  border: 1px solid rgba(58, 155, 255, 0.22);
  border-radius: 4px;
}

.cap-tile-label {
  font-size: 12px;
  letter-spacing: 0.5px;
  color: #8fb6d8;
}

.cap-tile-value {
  font-family: 'Bahnschrift', 'DIN Alternate', 'Segoe UI', sans-serif;
  font-size: 26px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: #eafaff;
  text-shadow: 0 0 12px rgba(34, 225, 255, 0.35);
}

.cap-tile--used .cap-tile-value {
  color: #ffd166;
  text-shadow: 0 0 12px rgba(255, 179, 71, 0.4);
}

.cap-tile--free .cap-tile-value {
  color: #4ff0c0;
  text-shadow: 0 0 12px rgba(47, 230, 168, 0.4);
}

.capacity-chart {
  position: relative;
  flex: 0 0 400px;
  height: 400px;
}

.capacity-legend {
  display: flex;
  flex: 0 0 18px;
  align-items: center;
  justify-content: flex-end;
  gap: 14px;
  height: 18px;
  font-size: 11px;
  color: #7fa3c4;
}

.capacity-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

/* ===================== 动画 ===================== */
@keyframes pulse-dot {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.45;
    transform: scale(0.78);
  }
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
