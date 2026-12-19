<template>
  <div class="ai-center">
    <!-- ===================== 顶部横幅 ===================== -->
    <header class="ac-hero">
      <div class="hero-left">
        <div class="hero-eyebrow">
          <span class="eyebrow-pulse"></span>
          <span class="eyebrow-text">AI CAPABILITY CENTER</span>
          <span class="source-badge" :class="'src-' + sourceState" :title="sourceNote">{{ sourceLabel }}</span>
        </div>
        <h1 class="hero-title">AI 能力中心</h1>
        <p class="hero-sub">
          DeepSeek V4.1 Flash · BGE 语义向量 · RAG / GraphRAG 知识问答 · 人脸识别登录，一站式能力总览与 3 步演示入口。
        </p>
        <div class="hero-tags">
          <span class="h-tag"><el-icon><Cpu /></el-icon>DeepSeek V4.1 Flash</span>
          <span class="h-tag"><el-icon><Connection /></el-icon>BGE 语义向量</span>
          <span class="h-tag"><el-icon><ChatDotRound /></el-icon>RAG 问答</span>
          <span class="h-tag"><el-icon><Share /></el-icon>GraphRAG</span>
          <span class="h-tag"><el-icon><Camera /></el-icon>人脸登录</span>
        </div>
      </div>
      <div class="hero-right">
        <button class="ac-btn ghost" :disabled="loading" @click="refreshAll">
          <el-icon :class="{ rotating: loading }"><Refresh /></el-icon>
          <span>{{ loading ? '刷新中…' : '刷新数据' }}</span>
        </button>
        <button class="ac-btn primary" @click="openDemo">
          <el-icon><VideoPlay /></el-icon>
          <span>演示模式</span>
        </button>
      </div>
    </header>

    <!-- ===================== 指标卡 ===================== -->
    <section class="metric-grid">
      <article
        v-for="card in metricCards"
        :key="card.key"
        class="metric-card"
        :class="{ 'is-empty': card.empty }"
      >
        <div class="metric-icon" :style="{ background: card.tint, color: card.color }">
          <el-icon><component :is="card.icon" /></el-icon>
        </div>
        <div class="metric-body">
          <div class="metric-label">{{ card.label }}</div>
          <div class="metric-value">{{ card.value }}</div>
          <div class="metric-sub" :title="card.sub">{{ card.sub }}</div>
        </div>
      </article>
    </section>

    <!-- ===================== 我的 AI 身份（任务1 人脸 ↔ 任务2/3 AI 能力联动） ===================== -->
    <section class="ac-card identity-card" :class="{ 'is-unbound': !identityBound }">
      <div class="id-head">
        <span class="id-avatar"><el-icon><Camera /></el-icon></span>
        <div class="id-head-text">
          <div class="id-title">我的 AI 身份</div>
          <div class="id-sub">人脸凭证绑定后，AI 能力中心与知识库问答共享同一身份</div>
        </div>
      </div>
      <div class="id-stats">
        <div class="id-stat">
          <span class="id-stat-label">绑定状态</span>
          <span class="id-badge" :class="identityBound ? 'bound' : 'unbound'">
            {{ identityBound ? '已绑定人脸' : '未绑定' }}
          </span>
        </div>
        <div class="id-stat">
          <span class="id-stat-label">质量分</span>
          <span class="id-stat-value">{{ identityQualityText }}</span>
        </div>
        <div class="id-stat">
          <span class="id-stat-label">更新时间</span>
          <span class="id-stat-value">{{ identityUpdatedText }}</span>
        </div>
      </div>
      <div class="id-actions">
        <button class="ac-btn sm primary" @click="goProfile">
          <el-icon><User /></el-icon>
          <span>{{ identityBound ? '去个人中心' : '去刷脸绑定' }}</span>
        </button>
      </div>
      <p v-if="faceStatus.loaded && !faceStatus.ok" class="id-hint">
        人脸接口不可用，已按约定降级显示「未绑定」
      </p>
    </section>

    <!-- ===================== 服务状态 + 图表 ===================== -->
    <div class="ac-main-row">
      <section class="ac-card status-card">
        <header class="card-head">
          <h2 class="card-title">AI 服务状态</h2>
          <span class="card-hint">{{ lastRefresh ? '更新于 ' + lastRefresh : '尚未刷新' }}</span>
        </header>
        <ul class="status-list">
          <li v-for="item in serviceList" :key="item.key" class="status-item">
            <span class="status-dot" :class="'dot-' + item.state"></span>
            <div class="status-main">
              <div class="status-name">{{ item.name }}</div>
              <div class="status-detail" :title="item.detail">{{ item.detail }}</div>
            </div>
            <span class="status-badge" :class="'badge-' + item.state">{{ stateText(item.state) }}</span>
          </li>
        </ul>
        <p v-if="statusNotice" class="status-notice">{{ statusNotice }}</p>
      </section>

      <div class="chart-grid">
        <section class="ac-card chart-card">
          <header class="card-head">
            <h2 class="card-title">文档类型分布</h2>
            <span class="card-hint">{{ docTypeHint }}</span>
          </header>
          <div class="chart-body">
            <div ref="pieRef" class="chart-canvas"></div>
            <div v-if="!hasDocType" class="chart-empty">暂无文档类型数据</div>
          </div>
        </section>

        <section class="ac-card chart-card">
          <header class="card-head">
            <h2 class="card-title">各知识库文档数</h2>
            <span class="card-hint">{{ kbDocSeries.length ? '共 ' + kbDocSeries.length + ' 个库' : '暂无数据' }}</span>
          </header>
          <div class="chart-body">
            <div ref="barRef" class="chart-canvas"></div>
            <div v-if="!hasKbDocs" class="chart-empty">暂无知识库数据</div>
          </div>
        </section>

        <section class="ac-card chart-card">
          <header class="card-head">
            <h2 class="card-title">知识图谱规模</h2>
            <span class="card-hint">{{ graphScaleHint }}</span>
          </header>
          <div class="chart-body">
            <div ref="scaleRef" class="chart-canvas"></div>
            <div v-if="!hasGraphScale" class="chart-empty">暂无图谱统计</div>
          </div>
        </section>
      </div>
    </div>

    <!-- ===================== 功能入口 ===================== -->
    <section class="entry-section">
      <header class="section-head">
        <h2 class="section-title">功能入口</h2>
        <button class="link-btn" @click="openDemo">不会演示？查看 3 步指引</button>
      </header>
      <div class="entry-grid">
        <button v-for="item in entryCards" :key="item.key" class="entry-card" @click="item.action()">
          <span class="entry-icon">
            <el-icon><component :is="item.icon" /></el-icon>
          </span>
          <span class="entry-main">
            <span class="entry-title">{{ item.title }}</span>
            <span class="entry-desc">{{ item.desc }}</span>
          </span>
          <el-icon class="entry-arrow"><ArrowRight /></el-icon>
        </button>
      </div>
    </section>

    <!-- ===================== 数据来源说明 ===================== -->
    <footer class="ac-footnote">
      <span class="foot-note">{{ sourceNote }}</span>
      <span v-if="lastRefresh" class="foot-time">上次刷新 {{ lastRefresh }}</span>
    </footer>

    <!-- ===================== 演示模式弹窗 ===================== -->
    <div v-if="demoVisible" class="demo-overlay" @click.self="closeDemo">
      <div class="demo-dialog" role="dialog" aria-modal="true" aria-label="演示模式三步指引">
        <header class="demo-head">
          <div>
            <h3 class="demo-title">演示模式 · 3 步走完 AI 全链路</h3>
            <p class="demo-sub">刷脸登录 → 个人 AI 身份 → 知识库 / RAG · GraphRAG 问答，每一步都可直接跳转</p>
          </div>
          <button class="demo-close" title="关闭" @click="closeDemo">
            <el-icon><Close /></el-icon>
          </button>
        </header>

        <div class="demo-steps">
          <div v-for="(step, index) in demoSteps" :key="step.key" class="demo-step">
            <div class="step-index">{{ index + 1 }}</div>
            <div class="step-body">
              <h4 class="step-title">{{ step.title }}</h4>
              <p class="step-desc">{{ step.desc }}</p>
              <div v-if="step.key === 'face'" class="step-identity">
                <span class="step-identity-label">当前 AI 身份</span>
                <span class="id-badge" :class="identityBound ? 'bound' : 'unbound'">
                  {{ identityBound ? '已绑定人脸' : '未绑定' }}
                </span>
                <span class="step-identity-meta">
                  质量分 {{ identityQualityText }} · 更新 {{ identityUpdatedText }}
                </span>
              </div>
              <div class="step-actions">
                <button
                  v-for="btn in step.buttons"
                  :key="btn.handler"
                  class="ac-btn sm"
                  :class="btn.kind === 'primary' ? 'primary' : 'ghost'"
                  @click="runDemoAction(btn.handler)"
                >
                  {{ btn.label }}
                </button>
              </div>
            </div>
          </div>
        </div>

        <footer class="demo-foot">
          <span class="demo-tip">
            依赖服务：8001 人脸 / 8002 RAG / 8003 图谱 / 8004 大模型，演示前请确认已启动。
          </span>
          <div class="demo-foot-actions">
            <button class="ac-btn ghost" @click="closeDemo">关闭</button>
            <button class="ac-btn primary" @click="startDemo">
              <el-icon><VideoPlay /></el-icon>
              <span>开始演示</span>
            </button>
          </div>
        </footer>
      </div>
    </div>
  </div>
</template>

<script>
// AI 能力中心：汇总知识库 / 文档 / 向量 / 图谱指标与 AI 服务状态，并提供图表与演示入口。
// 数据接口（后端契约 v2）：
//   GET /kb/overview          当前用户全部 KB 的聚合指标
//   GET /kb/list              知识库列表（既有接口，用于拿 KB 维度）
//   GET /kb/{kbId}/stats      单个 KB 的统计（含 docTypes）
//   GET /ai/status            各 AI 服务在线状态
// 接口尚未就绪时的降级策略（页面始终可用，不伪造数据）：
//   overview 缺失 → 用 /kb/list + /kb/{id}/stats 汇总；stats 缺失 → 用 /kb/{id}/documents 统计文档类型与数量、
//   用 /kb/{id}/graph 统计实体/关系（可能被截断）；/ai/status 缺失 → 仅用既有 /face/status 探测人脸服务，
//   其余状态显示“未知”。所有取不到的指标显示“—”并在底部说明数据来源。
import * as echarts from 'echarts'
import { ElIcon, ElMessage, ElMessageBox } from 'element-plus'
import {
  Refresh, VideoPlay, ArrowRight, Cpu, Connection, ChatDotRound, Share, Camera,
  Collection, Document, Files, Close, User
} from '@element-plus/icons-vue'
import request from '@/utils/request.js'
import { extractList, normalizeKb, normalizeDoc, normalizeGraph, formatDateTime, pick } from '@/utils/kb.js'
import { useTheme } from '@/composables/useTheme.js'

const PALETTE = ['#10b981', '#5ab1ef', '#b6a2de', '#f59e0b', '#ef4444', '#14b8a6', '#8b5cf6', '#ec4899']
const GRAPH_LIMIT = 300

export default {
  name: 'AiCenterPage',
  components: {
    ElIcon, Refresh, VideoPlay, ArrowRight, Cpu, Connection, ChatDotRound, Share, Camera,
    Collection, Document, Files, Close, User
  },
  setup() {
    const { theme } = useTheme()
    return { theme }
  },
  data() {
    return {
      loading: false,
      lastRefresh: '',
      // 指标数据
      overview: null,
      overviewOk: false,
      overviewError: '',
      kbList: [],
      kbListOk: false,
      // 每个 KB 的统计（stats 或降级后的 documents/graph 结果）
      perKb: [],
      // AI 服务状态
      aiStatus: null,
      aiStatusOk: false,
      aiStatusError: '',
      // 我的 AI 身份：GET /face/status（registered / qualityScore / updatedAt），失败按约定降级为未绑定
      faceStatus: { loaded: false, ok: false, registered: false, qualityScore: null, updatedAt: '' },
      // 图表实例
      pieChart: null,
      barChart: null,
      scaleChart: null,
      // 演示模式
      demoVisible: false,
      demoSteps: [
        {
          key: 'face',
          title: '刷脸登录 · 我的 AI 身份',
          desc: '打开登录页切到「人脸登录」完成刷脸；再到个人中心绑定或更新人脸模板，绑定状态与质量分会同步展示在「我的 AI 身份」卡片。',
          buttons: [
            { label: '去刷脸登录', kind: 'primary', handler: 'face' },
            { label: '去绑定 AI 身份', kind: 'ghost', handler: 'profile' }
          ]
        },
        {
          key: 'kb',
          title: '知识库管理',
          desc: '进入知识库页新建知识库，上传 md / txt / pdf / docx 等文档；等待解析与向量化完成后，可在「知识图谱」Tab 查看实体关系。',
          buttons: [{ label: '进入知识库', kind: 'primary', handler: 'knowledge' }]
        },
        {
          key: 'qa',
          title: 'RAG / GraphRAG 问答',
          desc: '进入 AI 助手页，选择 RAG 或 GraphRAG 模式并选中知识库后提问；回答附带引用来源，GraphRAG 额外展示实体关系命中。',
          buttons: [
            { label: 'RAG 问答', kind: 'primary', handler: 'rag' },
            { label: 'GraphRAG 问答', kind: 'ghost', handler: 'graph' }
          ]
        }
      ]
    }
  },
  computed: {
    // ---------- 指标汇总（overview 优先，其次按 KB 聚合） ----------
    perKbStats() {
      return this.perKb.map((item) => {
        const stats = item.stats || {}
        const docs = item.fallbackDocs || null
        const graph = item.fallbackGraph || null
        return {
          id: item.id,
          name: item.name,
          docCount: this.firstNum([stats.docCount, docs ? docs.length : null, item.docCount]),
          chunkCount: this.firstNum([stats.chunkCount]),
          entityCount: this.firstNum([stats.entityCount, graph ? graph.nodes : null]),
          relationCount: this.firstNum([stats.relationCount, graph ? graph.links : null]),
          queryCount: this.firstNum([stats.queryCount]),
          docTypes: Array.isArray(stats.docTypes) && stats.docTypes.length
            ? stats.docTypes
            : (docs ? this.aggregateTypes(docs) : []),
          fromStats: !!item.stats,
          truncated: !item.stats && !!graph
        }
      })
    },
    totalKb() {
      const fromOverview = this.pickNum(this.overview, ['kbCount'])
      if (fromOverview != null) return fromOverview
      if (this.kbListOk) return this.kbList.length
      return null
    },
    totalDocs() {
      const fromOverview = this.pickNum(this.overview, ['docCount'])
      if (fromOverview != null) return fromOverview
      return this.sumField('docCount')
    },
    totalChunks() {
      const fromOverview = this.pickNum(this.overview, ['chunkCount'])
      if (fromOverview != null) return fromOverview
      return this.sumField('chunkCount')
    },
    totalEntities() {
      const fromOverview = this.pickNum(this.overview, ['entityCount'])
      if (fromOverview != null) return fromOverview
      return this.sumField('entityCount')
    },
    totalRelations() {
      const fromOverview = this.pickNum(this.overview, ['relationCount'])
      if (fromOverview != null) return fromOverview
      return this.sumField('relationCount')
    },
    totalQueries() {
      const fromOverview = this.pickNum(this.overview, ['queryCount'])
      if (fromOverview != null) return fromOverview
      return this.sumField('queryCount')
    },
    metricCards() {
      const avgChunk = this.totalChunks != null && this.totalDocs
        ? (this.totalChunks / this.totalDocs).toFixed(1)
        : ''
      return [
        {
          key: 'kb',
          label: '知识库',
          value: this.fmt(this.totalKb),
          sub: this.totalQueries != null ? '累计问答 ' + this.fmt(this.totalQueries) + ' 次' : '我的知识库总数',
          icon: 'Collection',
          color: '#10b981',
          tint: 'rgba(16, 185, 129, 0.12)',
          empty: this.totalKb == null
        },
        {
          key: 'doc',
          label: '文档',
          value: this.fmt(this.totalDocs),
          sub: this.totalDocs ? '已入库文档（md / txt / pdf / docx 等）' : '尚未上传文档',
          icon: 'Document',
          color: '#5ab1ef',
          tint: 'rgba(90, 177, 239, 0.14)',
          empty: this.totalDocs == null
        },
        {
          key: 'chunk',
          label: '向量块',
          value: this.fmt(this.totalChunks),
          sub: avgChunk ? '平均 ' + avgChunk + ' 块 / 文档' : '文档切片向量化结果',
          icon: 'Files',
          color: '#b6a2de',
          tint: 'rgba(182, 162, 222, 0.16)',
          empty: this.totalChunks == null
        },
        {
          key: 'graph',
          label: '图谱实体 / 关系',
          value: this.fmt(this.totalEntities) + ' / ' + this.fmt(this.totalRelations),
          sub: 'Neo4j 知识图谱规模',
          icon: 'Connection',
          color: '#f59e0b',
          tint: 'rgba(245, 158, 11, 0.14)',
          empty: this.totalEntities == null && this.totalRelations == null
        }
      ]
    },
    // ---------- 图表数据 ----------
    docTypeSeries() {
      const map = new Map()
      this.perKbStats.forEach((kb) => {
        kb.docTypes.forEach((item) => {
          const name = String(item.type || '其他').toUpperCase()
          const count = Number(item.count) || 0
          if (count <= 0) return
          map.set(name, (map.get(name) || 0) + count)
        })
      })
      return Array.from(map.entries())
        .map(([name, value]) => ({ name, value }))
        .sort((a, b) => b.value - a.value)
    },
    hasDocType() {
      return this.docTypeSeries.length > 0
    },
    docTypeHint() {
      if (!this.hasDocType) return '暂无数据'
      const total = this.docTypeSeries.reduce((sum, item) => sum + item.value, 0)
      return '共 ' + total + ' 篇 · ' + this.docTypeSeries.length + ' 类'
    },
    kbDocSeries() {
      return this.perKbStats.map((kb) => ({ name: kb.name, value: kb.docCount || 0 }))
    },
    hasKbDocs() {
      return this.kbDocSeries.length > 0
    },
    graphScaleSeries() {
      return this.perKbStats
        .filter((kb) => kb.entityCount != null || kb.relationCount != null)
        .map((kb) => ({ name: kb.name, entities: kb.entityCount || 0, relations: kb.relationCount || 0 }))
    },
    hasGraphScale() {
      return this.graphScaleSeries.length > 0
    },
    graphScaleHint() {
      if (!this.hasGraphScale) return '暂无统计'
      const truncated = this.perKbStats.some((kb) => kb.truncated)
      return truncated ? '降级统计（可能截断）' : '实体 / 关系'
    },
    // ---------- 数据来源状态 ----------
    sourceState() {
      if (this.overviewOk) return 'live'
      if (this.kbListOk) return 'degraded'
      return 'offline'
    },
    sourceLabel() {
      if (this.sourceState === 'live') return '实时数据'
      if (this.sourceState === 'degraded') return '降级视图'
      return '接口未就绪'
    },
    sourceNote() {
      if (this.sourceState === 'live') {
        return '指标来源：GET /kb/overview；图表来源：GET /kb/{kbId}/stats；服务状态：GET /ai/status。'
      }
      if (this.sourceState === 'degraded') {
        const reason = this.overviewError ? '（/kb/overview：' + this.overviewError + '）' : ''
        return '降级视图' + reason + '：指标改为 /kb/list + /kb/{kbId}/stats 聚合，缺失项以 /kb/{kbId}/documents、/kb/{kbId}/graph 兜底；显示“—”表示该接口暂不可用。'
      }
      return '暂未取到指标：请确认已登录，且后端已实现 GET /kb/overview、GET /kb/{kbId}/stats、GET /ai/status。'
    },
    // ---------- 服务状态 ----------
    serviceList() {
      const status = this.aiStatus || {}
      const llm = status.llm || null
      const rag = status.rag || null
      const graph = status.graph || null
      const face = status.face || null
      const embedding = (llm && llm.embedding) || (rag && rag.embedding) || ''

      let bgeState = 'unknown'
      let bgeDetail = 'embedding 模型未知'
      if (embedding) {
        const lower = String(embedding).toLowerCase()
        bgeDetail = String(embedding)
        if (lower.indexOf('bge') >= 0) {
          bgeState = 'online'
        } else if (lower.indexOf('hash') >= 0) {
          bgeState = 'offline'
          bgeDetail = String(embedding) + '（BGE 未生效）'
        }
      }

      let faceState = 'unknown'
      let faceDetail = '状态未返回'
      if (face && typeof face.online === 'boolean') {
        faceState = face.online ? 'online' : 'offline'
        faceDetail = face.online ? '刷脸登录可用' : '人脸服务离线'
      } else if (this.faceStatus.loaded) {
        // /face/status 只读库，不能证明人脸服务(8001)健康，因此健康状态记为未知
        faceState = 'unknown'
        faceDetail = '健康未知 · ' + (this.faceStatus.ok
          ? (this.faceStatus.registered ? '已绑定人脸' : '未绑定人脸')
          : '人脸接口不可用（降级显示未绑定）')
      } else if (!this.aiStatusOk) {
        faceDetail = '未探测到'
      }

      return [
        {
          key: 'llm',
          name: (rag && rag.llm === 'deepseek') ? 'DeepSeek V4.1 Flash' : '本地大模型 Qwen',
          state: (rag && rag.llm === 'deepseek') ? this.onlineState(rag) : this.onlineState(llm),
          detail: (rag && rag.llm === 'deepseek')
            ? ((rag.model ? String(rag.model) : 'deepseek-flash') + ' · 云端生成')
            : ((llm && llm.model) ? String(llm.model) : '未返回模型名')
        },
        {
          key: 'bge',
          name: 'BGE 语义向量',
          state: bgeState,
          detail: bgeDetail
        },
        {
          key: 'rag',
          name: 'RAG 检索服务',
          state: this.onlineState(rag),
          detail: (rag && rag.llm) ? '生成器 ' + rag.llm : '8002 · /v1/retrieve'
        },
        {
          key: 'graph',
          name: 'Neo4j 知识图谱',
          state: this.onlineState(graph),
          detail: (graph && graph.backend) ? '后端 ' + graph.backend : '8003 · /v1/retrieve'
        },
        {
          key: 'face',
          name: '人脸识别',
          state: faceState,
          detail: faceDetail
        }
      ]
    },
    statusNotice() {
      if (this.aiStatusOk) return ''
      const reason = this.aiStatusError ? '（接口返回：' + this.aiStatusError + '）' : ''
      const faceInfo = this.faceStatus.ok
        ? '账号人脸绑定信息已从 GET /face/status 读取'
        : '账号人脸接口不可用，已降级显示未绑定'
      return '未取到 GET /ai/status' + reason + '：' + faceInfo + '，服务健康状态记为「未知」。'
    },
    // ---------- 我的 AI 身份 ----------
    identityBound() {
      return !!(this.faceStatus.ok && this.faceStatus.registered)
    },
    identityQualityText() {
      if (!this.faceStatus.loaded) return '读取中…'
      if (!this.faceStatus.ok) return '—'
      const score = this.faceStatus.qualityScore
      if (score == null) return '—'
      const num = Number(score)
      return Number.isFinite(num) ? num.toFixed(1) + ' 分' : String(score)
    },
    identityUpdatedText() {
      if (!this.faceStatus.loaded) return '读取中…'
      if (!this.faceStatus.ok) return '—'
      return formatDateTime(this.faceStatus.updatedAt) || '—'
    },
    // ---------- 功能入口 ----------
    entryCards() {
      return [
        {
          key: 'kb',
          title: '知识库',
          desc: '新建 / 管理知识库，上传与更新文档',
          icon: 'Collection',
          action: () => this.goRoute('Knowledge')
        },
        {
          key: 'rag',
          title: 'RAG 问答',
          desc: '文档切片语义检索增强，回答附引用',
          icon: 'ChatDotRound',
          action: () => this.goAi('rag')
        },
        {
          key: 'graph',
          title: 'GraphRAG',
          desc: '实体关系图谱扩展，多跳增强问答',
          icon: 'Share',
          action: () => this.goAi('graph')
        },
        {
          key: 'face',
          title: '人脸登录',
          desc: '刷脸快速登录，需先在个人中心录入人脸',
          icon: 'Camera',
          action: () => this.goFaceLogin()
        }
      ]
    }
  },
  watch: {
    // 主题切换后重绘图表（ECharts 无法解析 CSS 变量，必须重新取色）
    theme() {
      this.$nextTick(() => this.renderCharts())
    }
  },
  mounted() {
    this.refreshAll()
    window.addEventListener('resize', this.handleResize)
    window.addEventListener('keydown', this.handleKeydown)
  },
  beforeUnmount() {
    window.removeEventListener('resize', this.handleResize)
    window.removeEventListener('keydown', this.handleKeydown)
    this.disposeCharts()
  },
  methods: {
    // ==================== 通用工具 ====================
    // 兼容 { code, msg, data } 包装与裸对象两种返回
    unwrap(payload) {
      if (payload == null) throw new Error('接口无返回')
      if (typeof payload === 'object' && !Array.isArray(payload) && ('code' in payload)) {
        if (Number(payload.code) === 200) return payload.data
        throw new Error(payload.msg || ('接口返回 code=' + payload.code))
      }
      return payload
    },
    async safeGet(url, params, config) {
      try {
        const res = await request.get(url, params || {}, config || {})
        const data = this.unwrap(res)
        // 防御：接口未实现时会被 SPA 回退成 index.html（200 + HTML），这里视为失败，避免把 HTML 当数据。
        if (typeof data === 'string' && /<!doctype|<html/i.test(data)) {
          return { ok: false, message: '接口返回 HTML（可能未实现或被代理回退）' }
        }
        return { ok: true, data }
      } catch (error) {
        return { ok: false, message: this.errText(error) }
      }
    },
    errText(error) {
      if (!error) return '未知错误'
      const resp = error.response && error.response.data
      if (resp && typeof resp === 'object' && resp.msg) return resp.msg
      return error.message || '请求失败'
    },
    toNum(value) {
      if (value == null || value === '') return null
      const num = Number(value)
      return Number.isFinite(num) ? num : null
    },
    firstNum(list) {
      for (const item of list) {
        const num = this.toNum(item)
        if (num != null) return num
      }
      return null
    },
    pickNum(obj, keys) {
      if (!obj || typeof obj !== 'object') return null
      return this.toNum(pick(obj, keys, null))
    },
    sumField(field) {
      const list = this.perKbStats
      if (!list.length) return null
      let total = 0
      let has = false
      list.forEach((item) => {
        const value = item[field]
        if (value != null) {
          has = true
          total += value
        }
      })
      return has ? total : null
    },
    fmt(value) {
      const num = this.toNum(value)
      if (num == null) return '—'
      return num.toLocaleString('zh-CN')
    },
    stateText(state) {
      if (state === 'online') return '在线'
      if (state === 'offline') return '离线'
      return '未知'
    },
    onlineState(obj) {
      if (!obj || typeof obj !== 'object') return 'unknown'
      if (obj.online === true) return 'online'
      if (obj.online === false) return 'offline'
      return 'unknown'
    },
    aggregateTypes(docs) {
      const map = new Map()
      docs.forEach((doc) => {
        const type = String(doc.fileType || '其他').toUpperCase()
        map.set(type, (map.get(type) || 0) + 1)
      })
      return Array.from(map.entries()).map(([type, count]) => ({ type, count }))
    },
    normalizeStats(data) {
      if (!data || typeof data !== 'object' || Array.isArray(data)) return null
      const rawTypes = Array.isArray(data.docTypes)
        ? data.docTypes
        : (Array.isArray(data.doc_types) ? data.doc_types : [])
      const docTypes = rawTypes
        .map((item) => ({
          type: String(pick(item, ['type', 'fileType', 'file_type', 'ext', 'name'], '其他') || '其他'),
          count: this.toNum(pick(item, ['count', 'docCount', 'num', 'value'], 0)) || 0
        }))
        .filter((item) => item.count > 0)
      return {
        docCount: this.pickNum(data, ['docCount', 'doc_count', 'documentCount']),
        chunkCount: this.pickNum(data, ['chunkCount', 'chunk_count', 'chunks']),
        entityCount: this.pickNum(data, ['entityCount', 'entity_count', 'entities']),
        relationCount: this.pickNum(data, ['relationCount', 'relation_count', 'relations']),
        queryCount: this.pickNum(data, ['queryCount', 'query_count', 'queries']),
        docTypes
      }
    },

    // ==================== 数据加载 ====================
    async refreshAll() {
      if (this.loading) return
      this.loading = true
      try {
        await Promise.all([this.loadOverview(), this.loadKbList(), this.loadAiStatus(), this.loadFaceStatus()])
        await this.loadPerKbData()
        this.lastRefresh = new Date().toLocaleTimeString('zh-CN', { hour12: false })
      } finally {
        this.loading = false
        await this.$nextTick()
        this.renderCharts()
      }
    },
    async loadOverview() {
      const res = await this.safeGet('/kb/overview')
      if (res.ok && res.data && typeof res.data === 'object' && !Array.isArray(res.data)) {
        this.overview = res.data
        this.overviewOk = true
        this.overviewError = ''
      } else {
        this.overview = null
        this.overviewOk = false
        this.overviewError = res.message || '返回为空'
        console.warn('[ai-center] /kb/overview 不可用：' + this.overviewError)
      }
    },
    async loadKbList() {
      const res = await this.safeGet('/kb/list')
      if (res.ok) {
        this.kbList = extractList(res.data).map(normalizeKb).filter((kb) => kb.id > 0)
        this.kbListOk = true
      } else {
        this.kbList = []
        this.kbListOk = false
        console.warn('[ai-center] /kb/list 不可用：' + (res.message || '返回为空'))
      }
    },
    async loadAiStatus() {
      const res = await this.safeGet('/ai/status')
      if (res.ok && res.data && typeof res.data === 'object' && !Array.isArray(res.data)) {
        const data = res.data
        if (data.llm || data.rag || data.graph || data.face) {
          this.aiStatus = data
          this.aiStatusOk = true
          this.aiStatusError = ''
          return
        }
      }
      this.aiStatus = null
      this.aiStatusOk = false
      this.aiStatusError = res.message || '返回为空'
      console.warn('[ai-center] /ai/status 不可用：' + this.aiStatusError)
    },
    // 我的 AI 身份：读取当前账号人脸绑定状态（契约要求接口失败时降级显示「未绑定」）
    async loadFaceStatus() {
      const res = await this.safeGet('/face/status')
      if (res.ok && res.data && typeof res.data === 'object' && !Array.isArray(res.data)) {
        const data = res.data
        this.faceStatus = {
          loaded: true,
          ok: true,
          registered: !!data.registered,
          qualityScore: data.qualityScore != null ? data.qualityScore : null,
          updatedAt: data.updatedAt ? String(data.updatedAt) : ''
        }
      } else {
        this.faceStatus = { loaded: true, ok: false, registered: false, qualityScore: null, updatedAt: '' }
        console.warn('[ai-center] /face/status 不可用：' + (res.message || '返回为空'))
      }
    },
    async loadPerKbData() {
      if (!this.kbListOk || !this.kbList.length) {
        this.perKb = []
        return
      }
      const results = await Promise.all(this.kbList.map(async (kb) => {
        const res = await this.safeGet('/kb/' + kb.id + '/stats')
        return {
          id: kb.id,
          name: kb.name,
          docCount: kb.docCount,
          stats: res.ok ? this.normalizeStats(res.data) : null,
          fallbackDocs: null,
          fallbackGraph: null
        }
      }))
      const missing = results.filter((item) => !item.stats)
      if (missing.length) {
        await Promise.all(missing.map(async (item) => {
          const docsRes = await this.safeGet('/kb/' + item.id + '/documents')
          if (docsRes.ok) {
            item.fallbackDocs = extractList(docsRes.data).map(normalizeDoc)
          }
          const graphRes = await this.safeGet(
            '/kb/' + item.id + '/graph',
            { limit: GRAPH_LIMIT },
            { timeout: 20000 }
          )
          if (graphRes.ok) {
            const graph = normalizeGraph(graphRes.data)
            item.fallbackGraph = { nodes: graph.nodes.length, links: graph.links.length }
          }
        }))
      }
      this.perKb = results
    },

    // ==================== 图表 ====================
    cssVar(name, fallback) {
      try {
        const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
        return value || fallback
      } catch (e) {
        return fallback
      }
    },
    chartTheme() {
      return {
        // 暗色主题下 --foreground-muted 对比度偏低，坐标轴/图例统一用 regular 一级文字色
        text: this.cssVar('--foreground-regular', '#888'),
        border: this.cssVar('--border-light', '#eee'),
        card: this.cssVar('--card', '#ffffff')
      }
    },
    renderCharts() {
      this.renderPie()
      this.renderBar()
      this.renderScale()
    },
    renderPie() {
      const container = this.$refs.pieRef
      if (!container) return
      if (this.pieChart) {
        this.pieChart.dispose()
        this.pieChart = null
      }
      const data = this.docTypeSeries
      if (!data.length) return
      const theme = this.chartTheme()
      this.pieChart = echarts.init(container)
      this.pieChart.setOption({
        color: PALETTE,
        tooltip: { trigger: 'item', formatter: '{b}：{c} 篇（{d}%）' },
        legend: {
          bottom: 0,
          left: 'center',
          icon: 'circle',
          itemWidth: 8,
          itemHeight: 8,
          itemGap: 10,
          textStyle: { color: theme.text, fontSize: 11 }
        },
        series: [
          {
            type: 'pie',
            radius: ['42%', '66%'],
            center: ['50%', '44%'],
            avoidLabelOverlap: true,
            itemStyle: { borderColor: theme.card, borderWidth: 2, borderRadius: 6 },
            label: { show: false },
            labelLine: { show: false },
            data
          }
        ]
      })
    },
    renderBar() {
      const container = this.$refs.barRef
      if (!container) return
      if (this.barChart) {
        this.barChart.dispose()
        this.barChart = null
      }
      const items = this.kbDocSeries
      if (!items.length) return
      const theme = this.chartTheme()
      this.barChart = echarts.init(container)
      this.barChart.setOption({
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: '{b}<br/>文档：{c} 篇'
        },
        grid: { left: 6, right: 14, top: 16, bottom: 2, containLabel: true },
        xAxis: {
          type: 'category',
          data: items.map((item) => item.name),
          axisTick: { show: false },
          axisLine: { lineStyle: { color: theme.border } },
          axisLabel: {
            color: theme.text,
            fontSize: 11,
            interval: 0,
            hideOverlap: true,
            rotate: items.length > 5 ? 26 : 0,
            formatter: (value) => (value && value.length > 8 ? value.slice(0, 8) + '…' : value)
          }
        },
        yAxis: {
          type: 'value',
          name: '篇',
          nameTextStyle: { color: theme.text, fontSize: 11 },
          minInterval: 1,
          axisLabel: { color: theme.text, fontSize: 11 },
          splitLine: { lineStyle: { color: theme.border, type: 'dashed' } }
        },
        series: [
          {
            type: 'bar',
            data: items.map((item) => item.value),
            barMaxWidth: 26,
            itemStyle: {
              borderRadius: [6, 6, 0, 0],
              color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: '#10b981' },
                { offset: 1, color: '#6ee7b7' }
              ])
            }
          }
        ]
      })
    },
    renderScale() {
      const container = this.$refs.scaleRef
      if (!container) return
      if (this.scaleChart) {
        this.scaleChart.dispose()
        this.scaleChart = null
      }
      const items = this.graphScaleSeries
      if (!items.length) return
      const theme = this.chartTheme()
      this.scaleChart = echarts.init(container)
      this.scaleChart.setOption({
        color: ['#10b981', '#5ab1ef'],
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
        legend: {
          top: 0,
          right: 0,
          icon: 'roundRect',
          itemWidth: 8,
          itemHeight: 8,
          itemGap: 10,
          textStyle: { color: theme.text, fontSize: 11 }
        },
        grid: { left: 6, right: 16, top: 26, bottom: 2, containLabel: true },
        xAxis: {
          type: 'value',
          minInterval: 1,
          axisLabel: { color: theme.text, fontSize: 11 },
          splitLine: { lineStyle: { color: theme.border, type: 'dashed' } }
        },
        yAxis: {
          type: 'category',
          data: items.map((item) => item.name),
          axisTick: { show: false },
          axisLine: { lineStyle: { color: theme.border } },
          axisLabel: {
            color: theme.text,
            fontSize: 11,
            formatter: (value) => (value && value.length > 8 ? value.slice(0, 8) + '…' : value)
          }
        },
        series: [
          {
            name: '实体',
            type: 'bar',
            data: items.map((item) => item.entities),
            barMaxWidth: 12,
            itemStyle: { borderRadius: [0, 4, 4, 0] }
          },
          {
            name: '关系',
            type: 'bar',
            data: items.map((item) => item.relations),
            barMaxWidth: 12,
            itemStyle: { borderRadius: [0, 4, 4, 0] }
          }
        ]
      })
    },
    disposeCharts() {
      ['pieChart', 'barChart', 'scaleChart'].forEach((key) => {
        if (this[key]) {
          this[key].dispose()
          this[key] = null
        }
      })
    },
    handleResize() {
      if (this.pieChart) this.pieChart.resize()
      if (this.barChart) this.barChart.resize()
      if (this.scaleChart) this.scaleChart.resize()
    },
    handleKeydown(event) {
      if (event && event.key === 'Escape' && this.demoVisible) {
        this.closeDemo()
      }
    },

    // ==================== 跳转与演示 ====================
    goRoute(name) {
      this.$router.push({ name })
    },
    goAi(mode) {
      this.$router.push({ name: 'AiChat', query: { mode } })
    },
    goProfile() {
      this.closeDemo()
      this.$router.push({ name: 'Profile' })
    },
    async goFaceLogin() {
      this.closeDemo()
      const token = localStorage.getItem('token')
      if (!token) {
        this.$router.push({ name: 'Login' })
        return
      }
      try {
        await ElMessageBox.confirm(
          '刷脸登录需要在登录页重新认证。演示会先退出当前账号，再用摄像头刷脸登录，是否继续？',
          '演示第 1 步：刷脸登录',
          { confirmButtonText: '退出并前往登录', cancelButtonText: '取消', type: 'warning' }
        )
      } catch (error) {
        return
      }
      this.clearSession()
      this.$router.push({ name: 'Login' })
    },
    clearSession() {
      try {
        const username = JSON.parse(localStorage.getItem('userInfo') || '{}').username || ''
        const sessionId = localStorage.getItem('ai_session_id') || ''
        if (username && sessionId) {
          localStorage.removeItem('ai_chat_msg_' + username + '_' + sessionId)
        }
      } catch (e) { /* ignore */ }
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      localStorage.removeItem('ai_session_id')
    },
    openDemo() {
      this.demoVisible = true
    },
    closeDemo() {
      this.demoVisible = false
    },
    startDemo() {
      this.goFaceLogin()
    },
    runDemoAction(handler) {
      if (handler === 'face') {
        this.goFaceLogin()
      } else if (handler === 'profile') {
        this.goProfile()
      } else if (handler === 'knowledge') {
        this.closeDemo()
        this.goRoute('Knowledge')
      } else if (handler === 'rag') {
        this.closeDemo()
        this.goAi('rag')
      } else if (handler === 'graph') {
        this.closeDemo()
        this.goAi('graph')
      } else {
        ElMessage.warning('未知的演示步骤')
      }
    }
  }
}
</script>

<style scoped>
/* ===================== 页面骨架 ===================== */
.ai-center {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* ===================== 顶部横幅 ===================== */
.ac-hero {
  position: relative;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  padding: 20px 24px;
  border-radius: var(--radius-xl);
  border: 1px solid var(--border-light);
  background: linear-gradient(135deg, hsl(var(--primary-h), 70%, 97%) 0%, var(--card) 58%);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}
[data-theme="dark"] .ac-hero {
  background: linear-gradient(135deg, hsl(var(--primary-h), 32%, 16%) 0%, var(--card) 62%);
}
.ac-hero::after {
  content: '';
  position: absolute;
  right: -70px;
  top: -90px;
  width: 240px;
  height: 240px;
  border-radius: 50%;
  background: radial-gradient(circle, hsl(var(--primary-h) 84% 40% / 14%), transparent 68%);
  pointer-events: none;
}
.hero-left {
  position: relative;
  z-index: 1;
  min-width: 0;
}
.hero-eyebrow {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  letter-spacing: 1.2px;
  color: var(--foreground-muted);
}
.eyebrow-pulse {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--primary);
  box-shadow: 0 0 0 3px hsl(var(--primary-h) 84% 40% / 18%);
}
.eyebrow-text {
  font-weight: 600;
}
.source-badge {
  margin-left: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10px;
  letter-spacing: 0.4px;
  border: 1px solid transparent;
}
.src-live {
  color: var(--success);
  background: var(--success-bg);
  border-color: hsl(var(--primary-h) 50% 85%);
}
.src-degraded {
  color: var(--warning);
  background: var(--warning-bg);
  border-color: hsl(36 80% 85%);
}
.src-offline {
  color: var(--foreground-muted);
  background: var(--bg-secondary);
  border-color: var(--border);
}
.hero-title {
  margin: 8px 0 6px;
  font-size: 24px;
  font-weight: 700;
  color: var(--foreground);
  letter-spacing: 0.5px;
}
.hero-sub {
  margin: 0;
  max-width: 720px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--foreground-regular);
}
.hero-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.h-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11px;
  color: var(--foreground-regular);
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
}
.h-tag .el-icon {
  color: var(--primary);
  font-size: 13px;
}
.hero-right {
  position: relative;
  z-index: 1;
  display: flex;
  gap: 10px;
  flex-shrink: 0;
}

/* ===================== 按钮 ===================== */
.ac-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 36px;
  padding: 0 16px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--card);
  color: var(--foreground-regular);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}
.ac-btn:hover:not(:disabled) {
  border-color: var(--primary);
  color: var(--primary);
}
.ac-btn.primary {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--text-on-primary);
  box-shadow: 0 2px 8px hsl(var(--primary-h) 84% 40% / 24%);
}
.ac-btn.primary:hover:not(:disabled) {
  background: var(--primary-hover);
  border-color: var(--primary-hover);
  color: var(--text-on-primary);
}
.ac-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.ac-btn.sm {
  height: 30px;
  padding: 0 12px;
  font-size: 12px;
}
.rotating {
  animation: ac-spin 0.9s linear infinite;
}
@keyframes ac-spin {
  to { transform: rotate(360deg); }
}

/* ===================== 指标卡 ===================== */
.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.metric-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 16px 18px;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-sm);
  transition: transform 0.2s ease, box-shadow 0.2s ease;
}
.metric-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-md);
}
.metric-icon {
  width: 44px;
  height: 44px;
  flex: 0 0 44px;
  border-radius: var(--radius-lg);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
}
.metric-body {
  min-width: 0;
  flex: 1;
}
.metric-label {
  font-size: 12px;
  color: var(--foreground-muted);
}
.metric-value {
  font-size: 24px;
  font-weight: 700;
  line-height: 1.25;
  color: var(--foreground);
  letter-spacing: 0.5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.metric-sub {
  margin-top: 2px;
  font-size: 11px;
  color: var(--foreground-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.metric-card.is-empty .metric-value {
  color: var(--foreground-placeholder);
}

/* ===================== 卡片通用 ===================== */
.ac-card {
  display: flex;
  flex-direction: column;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  padding: 14px 16px;
  box-shadow: var(--shadow-sm);
  min-width: 0;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border-light);
}
.card-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--foreground);
}
.card-hint {
  font-size: 11px;
  color: var(--foreground-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ===================== 我的 AI 身份 ===================== */
.identity-card {
  position: relative;
  flex-direction: row;
  align-items: center;
  gap: 18px;
  padding: 14px 18px;
  border-left: 3px solid var(--primary);
}
.identity-card.is-unbound {
  border-left-color: var(--warning);
}
.id-head {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 250px;
}
.id-avatar {
  width: 38px;
  height: 38px;
  flex: 0 0 38px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 19px;
  background: var(--primary-bg);
  color: var(--primary);
}
.identity-card.is-unbound .id-avatar {
  background: var(--warning-bg);
  color: var(--warning);
}
.id-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--foreground);
}
.id-sub {
  margin-top: 2px;
  font-size: 11px;
  color: var(--foreground-muted);
}
.id-stats {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 28px;
  flex-wrap: wrap;
}
.id-stat {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.id-stat-label {
  font-size: 11px;
  color: var(--foreground-muted);
}
.id-stat-value {
  font-size: 13px;
  font-weight: 600;
  color: var(--foreground);
  font-variant-numeric: tabular-nums;
}
.id-badge {
  align-self: flex-start;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.id-badge.bound {
  color: var(--success);
  background: var(--success-bg);
}
.id-badge.unbound {
  color: var(--warning);
  background: var(--warning-bg);
}
.id-actions {
  flex-shrink: 0;
}
.id-hint {
  position: absolute;
  left: 18px;
  bottom: 3px;
  margin: 0;
  font-size: 10px;
  color: var(--warning);
}
.step-identity {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  background: var(--primary-bg);
}
.identity-card.is-unbound .step-identity {
  background: var(--warning-bg);
}
.step-identity-label {
  font-size: 11px;
  color: var(--foreground-muted);
}
.step-identity-meta {
  font-size: 11px;
  color: var(--foreground-regular);
}
@media (max-width: 1200px) {
  .identity-card {
    flex-wrap: wrap;
    gap: 12px;
  }
  .id-stats {
    gap: 18px;
    order: 3;
    flex-basis: 100%;
  }
  .id-hint {
    position: static;
  }
}

/* ===================== 服务状态 ===================== */
.ac-main-row {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}
.status-card {
  min-width: 0;
}
.status-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  flex: 1;
}
.status-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px dashed var(--border-light);
}
.status-item:last-child {
  border-bottom: none;
}
.status-dot {
  width: 8px;
  height: 8px;
  flex: 0 0 8px;
  border-radius: 50%;
  background: var(--foreground-placeholder);
}
.dot-online {
  background: var(--success);
  box-shadow: 0 0 0 3px hsl(160 84% 40% / 16%);
}
.dot-offline {
  background: var(--danger);
  box-shadow: 0 0 0 3px hsl(5 90% 58% / 16%);
}
.dot-unknown {
  background: var(--warning);
  box-shadow: 0 0 0 3px hsl(36 80% 50% / 16%);
}
.status-main {
  flex: 1;
  min-width: 0;
}
.status-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--foreground);
}
.status-detail {
  font-size: 11px;
  color: var(--foreground-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.status-badge {
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
}
.badge-online {
  color: var(--success);
  background: var(--success-bg);
}
.badge-offline {
  color: var(--danger);
  background: var(--danger-bg);
}
.badge-unknown {
  color: var(--warning);
  background: var(--warning-bg);
}
.status-notice {
  margin: 10px 0 0;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--warning-bg);
  color: var(--warning);
  font-size: 11px;
  line-height: 1.6;
}

/* ===================== 图表 ===================== */
.chart-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  min-width: 0;
}
.chart-card {
  min-width: 0;
}
.chart-body {
  position: relative;
  height: 196px;
}
.chart-canvas {
  width: 100%;
  height: 100%;
}
.chart-empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  color: var(--foreground-muted);
  border: 1px dashed var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--background);
}

/* ===================== 功能入口 ===================== */
.entry-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.section-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--foreground);
}
.link-btn {
  border: none;
  background: transparent;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
  padding: 2px 0;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.link-btn:hover {
  color: var(--primary-hover);
}
.entry-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.entry-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px;
  text-align: left;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-xs);
  cursor: pointer;
  transition: all 0.2s ease;
  min-width: 0;
}
.entry-card:hover {
  border-color: var(--primary);
  box-shadow: var(--shadow-md);
  transform: translateY(-2px);
}
.entry-icon {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  border-radius: var(--radius-lg);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  background: var(--primary-bg);
  color: var(--primary);
}
.entry-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.entry-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--foreground);
}
.entry-desc {
  font-size: 11px;
  line-height: 1.5;
  color: var(--foreground-muted);
}
.entry-arrow {
  flex-shrink: 0;
  font-size: 14px;
  color: var(--foreground-placeholder);
  transition: all 0.2s ease;
}
.entry-card:hover .entry-arrow {
  color: var(--primary);
  transform: translateX(2px);
}

/* ===================== 页脚说明 ===================== */
.ac-footnote {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 4px 4px;
  flex-wrap: wrap;
}
.foot-note {
  flex: 1;
  min-width: 240px;
  font-size: 11px;
  line-height: 1.7;
  color: var(--foreground-muted);
}
.foot-time {
  font-size: 11px;
  color: var(--foreground-placeholder);
  white-space: nowrap;
}

/* ===================== 演示模式弹窗 ===================== */
.demo-overlay {
  position: fixed;
  inset: 0;
  z-index: 2500;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--overlay-bg);
  backdrop-filter: blur(2px);
  animation: ac-fade 0.18s ease;
}
.demo-dialog {
  width: min(700px, 100%);
  max-height: 86vh;
  overflow-y: auto;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-xl);
  animation: ac-pop 0.2s ease;
}
.demo-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 22px 12px;
  border-bottom: 1px solid var(--border-light);
}
.demo-title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--foreground);
}
.demo-sub {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--foreground-muted);
}
.demo-close {
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--foreground-muted);
  font-size: 15px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}
.demo-close:hover {
  background: var(--border-light);
  color: var(--foreground);
}
.demo-steps {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 22px;
}
.demo-step {
  display: flex;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--background);
}
.step-index {
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--primary);
  color: var(--text-on-primary);
  font-size: 13px;
  font-weight: 700;
}
.step-body {
  flex: 1;
  min-width: 0;
}
.step-title {
  margin: 0 0 4px;
  font-size: 14px;
  font-weight: 600;
  color: var(--foreground);
}
.step-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--foreground-regular);
}
.step-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
.demo-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 22px 18px;
  border-top: 1px solid var(--border-light);
  flex-wrap: wrap;
}
.demo-tip {
  flex: 1;
  min-width: 220px;
  font-size: 11px;
  line-height: 1.6;
  color: var(--foreground-muted);
}
.demo-foot-actions {
  display: flex;
  gap: 8px;
}
@keyframes ac-fade {
  from { opacity: 0; }
  to { opacity: 1; }
}
@keyframes ac-pop {
  from { opacity: 0; transform: translateY(8px) scale(0.98); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

/* ===================== 响应式 ===================== */
@media (max-width: 1440px) {
  .chart-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chart-card:last-child { grid-column: span 2; }
}
@media (max-width: 1200px) {
  .ac-main-row { grid-template-columns: minmax(0, 1fr); }
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .entry-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 900px) {
  .chart-grid { grid-template-columns: minmax(0, 1fr); }
  .chart-card:last-child { grid-column: span 1; }
}
@media (max-width: 768px) {
  .ac-hero { flex-direction: column; }
  .hero-right { width: 100%; }
  .hero-right .ac-btn { flex: 1; }
  .metric-grid { grid-template-columns: minmax(0, 1fr); }
  .entry-grid { grid-template-columns: minmax(0, 1fr); }
  .demo-overlay { padding: 12px; }
  .demo-steps { padding: 12px; }
  .demo-head, .demo-foot { padding-left: 14px; padding-right: 14px; }
}
</style>
