<template>
  <div class="knowledge-page">
    <!-- 左侧：知识库列表 -->
    <aside class="kb-panel">
      <div class="kb-panel-header">
        <span class="kb-panel-title">我的知识库</span>
        <button class="icon-btn" title="新建知识库" @click="openCreateKb">
          <el-icon><Plus /></el-icon>
        </button>
      </div>

      <div class="kb-list">
        <div v-if="kbLoading" class="kb-list-tip">加载中...</div>
        <template v-else>
          <div v-if="kbList.length === 0" class="kb-empty">
            <p>暂无知识库</p>
            <p class="kb-empty-hint">点击右上角 “+” 新建知识库</p>
          </div>
          <div
            v-for="kb in kbList"
            :key="kb.id"
            class="kb-item"
            :class="{ active: kb.id === currentKbId }"
            @click="selectKb(kb)"
          >
            <div class="kb-item-main">
              <div class="kb-item-name" :title="kb.name">{{ kb.name }}</div>
              <div class="kb-item-meta">{{ kb.docCount }} 个文档</div>
            </div>
            <div class="kb-item-actions">
              <button class="icon-btn sm" title="重命名" @click.stop="openRenameKb(kb)">
                <el-icon><Edit /></el-icon>
              </button>
              <button class="icon-btn sm danger" title="删除知识库" @click.stop="removeKb(kb)">
                <el-icon><Delete /></el-icon>
              </button>
            </div>
          </div>
        </template>
      </div>
    </aside>

    <!-- 右侧：文档管理 / 知识图谱 -->
    <section class="kb-main">
      <template v-if="currentKb">
        <header class="kb-toolbar">
          <div class="kb-title-wrap">
            <h2 class="kb-title">{{ currentKb.name }}</h2>
            <p class="kb-desc">{{ currentKb.description || '暂无描述' }}</p>
          </div>
          <div class="kb-toolbar-actions">
            <button class="btn" :disabled="!currentKb" @click="startGraphQa">
              <el-icon><Share /></el-icon> GraphRAG 问答
            </button>
            <button class="btn btn-primary" :disabled="!currentKb" @click="startQa">
              <el-icon><ChatDotRound /></el-icon> 开始问答
            </button>
          </div>
        </header>

        <!-- 顶部统计条：文档数 / 块数 / 实体数 / 关系数（接口失败时自动降级） -->
        <div class="kb-stats">
          <div
            v-for="item in statItems"
            :key="item.key"
            class="kb-stat"
            :class="{ degraded: item.degraded }"
            :title="item.title"
          >
            <div class="kb-stat-icon" :class="'tone-' + item.tone">
              <el-icon><component :is="statIcon(item.icon)" /></el-icon>
            </div>
            <div class="kb-stat-body">
              <div class="kb-stat-value">{{ statsLoading ? '…' : item.value }}</div>
              <div class="kb-stat-label">{{ item.label }}</div>
            </div>
          </div>
          <div v-if="statsDegraded" class="kb-stats-note" :title="statsError || '统计接口暂不可用，已使用本地数据降级显示'">
            统计接口暂不可用，部分指标为降级值
          </div>
        </div>

        <div class="kb-tabs">
          <button :class="{ active: activeTab === 'docs' }" @click="switchTab('docs')">文档管理</button>
          <button :class="{ active: activeTab === 'graph' }" @click="switchTab('graph')">知识图谱</button>
          <button :class="{ active: activeTab === 'search' }" @click="switchTab('search')">语义检索测试</button>
        </div>

        <!-- 文档管理 -->
        <div v-show="activeTab === 'docs'" class="tab-panel docs-panel">
          <div class="panel-toolbar">
            <span class="panel-tip">支持 txt / md / pdf / docx / xlsx / csv</span>
            <div class="panel-toolbar-actions">
              <button class="btn" :disabled="docsLoading" @click="loadDocuments">
                <el-icon><Refresh /></el-icon> 刷新
              </button>
              <button class="btn btn-primary" :disabled="uploading" @click="triggerUpload">
                <el-icon><UploadFilled /></el-icon> {{ uploading ? '上传中...' : '上传文档' }}
              </button>
            </div>
            <input
              ref="uploadInput"
              class="hidden-file"
              type="file"
              accept=".txt,.md,.pdf,.docx,.xlsx,.csv"
              @change="onUploadChange"
            />
          </div>

          <div class="table-wrap">
            <table class="data-table doc-table">
              <thead>
                <tr>
                  <th>文件名</th>
                  <th class="col-type">类型</th>
                  <th class="col-size">大小</th>
                  <th class="col-status">状态</th>
                  <th class="col-chunk">块数</th>
                  <th class="col-time">上传时间</th>
                  <th class="col-op">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="doc in documents" :key="doc.docId">
                  <td class="doc-name" :title="doc.filename">{{ doc.filename }}</td>
                  <td><span class="file-type">{{ doc.fileType }}</span></td>
                  <td>{{ formatSize(doc.size) }}</td>
                  <td>
                    <span
                      class="status-tag"
                      :class="docStatusClass(doc.status)"
                      :title="doc.raw && doc.raw.errorMsg ? doc.raw.errorMsg : ''"
                    >
                      {{ docStatusText(doc.status) }}
                    </span>
                  </td>
                  <td>{{ doc.chunkCount != null ? doc.chunkCount : '-' }}</td>
                  <td class="time-cell">{{ formatDateTime(doc.createdAt) || '-' }}</td>
                  <td class="op-cell">
                    <button class="link-btn" :disabled="uploading" @click="triggerUpdate(doc)">更新</button>
                    <button class="link-btn" @click="downloadDoc(doc)">下载</button>
                    <button class="link-btn danger" @click="removeDoc(doc)">删除</button>
                  </td>
                </tr>
                <tr v-if="docsLoading">
                  <td colspan="7" class="empty-cell">文档加载中...</td>
                </tr>
                <tr v-else-if="documents.length === 0">
                  <td colspan="7" class="empty-cell">
                    暂无文档，点击右上角“上传文档”开始构建知识库
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <input
            ref="updateInput"
            class="hidden-file"
            type="file"
            accept=".txt,.md,.pdf,.docx,.xlsx,.csv"
            @change="onUpdateChange"
          />
        </div>

        <!-- 知识图谱 -->
        <div v-show="activeTab === 'graph'" class="tab-panel graph-panel">
          <div class="panel-toolbar">
            <span class="panel-tip">
              实体 <b>{{ graphStats.nodeCount }}</b> 个 · 关系 <b>{{ graphStats.edgeCount }}</b> 条
              <span v-if="graphFilterActive" class="panel-warn">
                · 当前显示 <b>{{ graphVisibleNodeCount }}</b> 个节点 / <b>{{ graphVisibleLinkCount }}</b> 条关系
              </span>
              <span v-if="graphLimitHit" class="panel-warn">（已截取前 300 条）</span>
            </span>
            <div class="panel-toolbar-actions">
              <button class="btn" :disabled="graphLoading" @click="loadGraph">
                <el-icon><RefreshRight /></el-icon> 刷新图谱
              </button>
            </div>
          </div>

          <!-- 节点搜索 / 布局切换 -->
          <div class="graph-controls">
            <div class="graph-search">
              <el-icon class="graph-search-icon"><Search /></el-icon>
              <input
                v-model="graphKeyword"
                class="graph-search-input"
                type="text"
                placeholder="搜索节点名称，如：质检、入库"
                @input="onGraphKeywordInput"
                @keyup.enter="focusFirstMatchedNode"
              />
              <button v-if="graphKeyword" class="search-clear" title="清空搜索" @click="clearGraphKeyword">&times;</button>
            </div>
            <div class="graph-layout-switch" role="group" aria-label="图谱布局">
              <button :class="{ active: graphLayout === 'force' }" @click="setGraphLayout('force')">力导向</button>
              <button :class="{ active: graphLayout === 'circular' }" @click="setGraphLayout('circular')">环形</button>
            </div>
            <span v-if="graphKeyword" class="graph-match-tip">
              匹配 <b>{{ graphMatchedCount }}</b> 个节点（回车定位第一个）
            </span>
          </div>

          <!-- 分类筛选 -->
          <div v-if="graphCategories.length" class="graph-categories">
            <span class="graph-categories-label">分类</span>
            <button class="cat-chip" :class="{ active: !graphSelectedCats.length }" @click="clearCategoryFilter">全部</button>
            <button
              v-for="cat in graphCategories"
              :key="cat"
              class="cat-chip"
              :class="{ active: graphSelectedCats.includes(cat) }"
              :title="'只看分类：' + cat"
              @click="toggleCategory(cat)"
            >{{ cat }}</button>
          </div>

          <div class="graph-body">
            <div v-show="!graphEmpty" ref="graphRef" class="graph-canvas"></div>

            <div v-if="graphLoading" class="graph-loading">图谱加载中...</div>

            <div v-if="graphEmpty && !graphLoading" class="graph-empty">
              <el-icon class="graph-empty-icon"><Share /></el-icon>
              <p>{{ graphError || '暂无图谱数据' }}</p>
              <p class="graph-empty-hint">上传文档并完成实体关系抽取后，这里会展示实体共现关系图</p>
              <button class="btn" @click="loadGraph">重新加载</button>
            </div>

            <!-- 搜索/分类筛选后无节点 -->
            <div v-if="graphFilterEmpty && !graphLoading" class="graph-empty">
              <el-icon class="graph-empty-icon"><Search /></el-icon>
              <p>没有符合当前筛选条件的节点</p>
              <p class="graph-empty-hint">试试清空搜索关键词，或切换分类筛选</p>
              <button class="btn" @click="resetGraphFilters">重置筛选</button>
            </div>

            <!-- 节点详情 -->
            <div v-if="selectedNode" class="node-info">
              <div class="node-info-header">
                <span>节点信息</span>
                <button class="icon-btn sm" title="取消高亮" @click="clearNodeSelection">&times;</button>
              </div>
              <div class="node-info-row"><label>名称</label><span>{{ selectedNode.name }}</span></div>
              <div class="node-info-row"><label>类型</label><span>{{ selectedNode.category }}</span></div>
              <div class="node-info-row"><label>权重</label><span>{{ selectedNode.value }}</span></div>
              <div class="node-info-row"><label>关联关系</label><span>{{ selectedNode.degree }} 条</span></div>
              <div v-if="selectedNode.neighbors && selectedNode.neighbors.length" class="node-info-row node-info-row-wrap">
                <label>相邻节点</label>
                <div class="node-neighbors">
                  <button
                    v-for="nb in selectedNode.neighbors.slice(0, 10)"
                    :key="nb.id"
                    class="neighbor-chip"
                    :title="'点击查看并高亮：' + nb.name"
                    @click="selectGraphNode(nb.id)"
                  >{{ nb.name }}</button>
                </div>
              </div>
            </div>

            <div v-if="!graphEmpty || graphFilterEmpty" class="graph-hint">搜索/筛选 · 点击节点高亮相邻 · 滚轮缩放 · 拖拽平移</div>
          </div>
        </div>

        <!-- 语义检索测试 -->
        <div v-show="activeTab === 'search'" class="tab-panel search-panel">
          <div class="search-bar">
            <div class="search-input-wrap">
              <el-icon class="search-icon"><Search /></el-icon>
              <input
                ref="searchInput"
                v-model="searchQuery"
                class="search-input"
                type="text"
                placeholder="输入一个自然语言问题，测试向量语义检索效果，例如：冷冻库温度要求是多少？"
                :disabled="searchLoading"
                @keyup.enter="submitSearch"
              />
              <button v-if="searchQuery && !searchLoading" class="search-clear" title="清空" @click="clearSearch">&times;</button>
            </div>
            <button class="btn btn-primary" :disabled="searchLoading || !searchQuery.trim()" @click="submitSearch">
              <el-icon><Search /></el-icon> {{ searchLoading ? '检索中...' : '语义检索' }}
            </button>
          </div>

          <div class="search-hint-bar">
            <span v-if="lastSearchQuery">
              问题「{{ lastSearchQuery }}」· 命中 {{ searchResults.length }} 个片段
              <span v-if="embeddingText">· 向量模型 {{ embeddingText }}</span>
            </span>
            <span v-else>不依赖关键词匹配，按语义相似度召回 Top 5 知识片段；点击结果可高亮查看</span>
            <button v-if="searchResults.length && !searchLoading" class="link-btn" @click="clearSearchResults">清空结果</button>
          </div>

          <div v-if="searchLoading" class="search-state">
            <el-icon class="search-state-icon spin"><Loading /></el-icon>
            <p>正在向量检索知识库...</p>
          </div>

          <div v-else-if="searchError" class="search-state">
            <el-icon class="search-state-icon"><WarnTriangleFilled /></el-icon>
            <p class="search-state-error">{{ searchError }}</p>
            <p class="search-state-sub">若后端尚未部署 /kb/{kbId}/search 接口，接口就绪后该面板会自动可用</p>
            <button class="btn" @click="submitSearch">重试</button>
          </div>

          <div v-else-if="!searchHasSearched" class="search-state">
            <el-icon class="search-state-icon"><Search /></el-icon>
            <p>输入问题，验证知识库的语义检索效果</p>
            <div class="search-examples">
              <button v-for="q in searchExamples" :key="q" class="example-chip" @click="runExampleSearch(q)">{{ q }}</button>
            </div>
          </div>

          <div v-else-if="!searchResults.length" class="search-state">
            <el-icon class="search-state-icon"><Search /></el-icon>
            <p>没有召回相关片段</p>
            <p class="search-state-sub">换个问法试试，或先上传文档并完成向量化</p>
          </div>

          <ul v-else class="search-results">
            <li
              v-for="(item, index) in searchResults"
              :key="index"
              class="search-result"
              :class="{ active: selectedResultIndex === index }"
              @click="selectResult(index)"
            >
              <div class="result-head">
                <span class="result-rank">{{ index + 1 }}</span>
                <span class="result-file" :title="item.filename">{{ item.filename }}</span>
                <span class="result-score" :title="'相似度：' + formatScore(item.score)">
                  <span class="score-bar"><i :style="{ width: scorePercent(item.score) + '%' }"></i></span>
                  {{ formatScore(item.score) }}
                </span>
              </div>
              <p class="result-text">{{ item.text || '（该片段没有文本内容）' }}</p>
              <div v-if="selectedResultIndex === index" class="result-meta">
                <span v-if="item.docId">文档 ID：{{ item.docId }}</span>
                <span v-if="item.chunkId"> · 块 ID：{{ item.chunkId }}</span>
                <span v-if="!item.docId && !item.chunkId">已选中该片段</span>
              </div>
            </li>
          </ul>
        </div>
      </template>

      <!-- 未选择知识库 -->
      <div v-else class="kb-welcome">
        <el-icon class="kb-welcome-icon"><Collection /></el-icon>
        <p class="kb-welcome-title">请选择或创建一个知识库</p>
        <p class="kb-welcome-hint">创建知识库并上传文档后，即可进行 RAG / GraphRAG 问答</p>
        <button class="btn btn-primary" @click="openCreateKb">
          <el-icon><Plus /></el-icon> 新建知识库
        </button>
      </div>
    </section>

    <!-- 新建 / 重命名弹窗 -->
    <div class="dialog-overlay" v-if="dialogVisible" @click.self="closeDialog">
      <div class="dialog-box">
        <div class="dialog-header">
          <h3>{{ dialogMode === 'create' ? '新建知识库' : '重命名知识库' }}</h3>
          <button class="dialog-close" @click="closeDialog">&times;</button>
        </div>
        <div class="dialog-body">
          <div class="form-item">
            <label>名称 <span class="required">*</span></label>
            <input
              type="text"
              v-model="dialogForm.name"
              placeholder="请输入知识库名称，例如：WMS 仓储制度库"
              maxlength="50"
              @keyup.enter="submitDialog"
            />
          </div>
          <div class="form-item">
            <label>描述</label>
            <input
              type="text"
              v-model="dialogForm.description"
              placeholder="选填，简单描述知识库用途"
              maxlength="200"
              @keyup.enter="submitDialog"
            />
          </div>
        </div>
        <div class="dialog-footer">
          <button class="btn" @click="closeDialog">取消</button>
          <button class="btn btn-primary" :disabled="dialogSubmitting" @click="submitDialog">
            {{ dialogSubmitting ? '提交中...' : '确认' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import * as echarts from 'echarts'
import { ElIcon, ElMessage, ElMessageBox } from 'element-plus'
import {
  Plus, Edit, Delete, Refresh, RefreshRight, UploadFilled, ChatDotRound, Collection, Share,
  Search, Document, Files, Connection, Loading, WarnTriangleFilled
} from '@element-plus/icons-vue'
import request from '@/utils/request.js'
import {
  extractList, pick, normalizeKb, normalizeDoc, normalizeGraph, formatSize, formatDateTime,
  fileExt, getErrorMessage
} from '@/utils/kb.js'

const GRAPH_LIMIT = 300
const GRAPH_PALETTE = ['#10b981', '#5ab1ef', '#b6a2de', '#f59e0b', '#ef4444', '#14b8a6', '#8b5cf6', '#f97316', '#0ea5e9', '#84cc16']
// 统计条图标：模板里通过 statIcon() 取组件，避免把组件对象放进响应式数据
const STAT_ICONS = { document: Document, files: Files, share: Share, connection: Connection }
const SEARCH_EXAMPLES = ['冷冻库温度要求是多少？', '入库流程有哪些步骤？', '质检不合格怎么处理？', '库存盘点多久一次？']

export default {
  name: 'KnowledgePage',
  components: {
    ElIcon, Plus, Edit, Delete, Refresh, RefreshRight, UploadFilled, ChatDotRound, Collection, Share,
    Search, Loading, WarnTriangleFilled
  },
  data() {
    return {
      // 知识库列表
      kbLoading: false,
      kbList: [],
      currentKbId: null,
      // 文档
      activeTab: 'docs',
      docsLoading: false,
      documents: [],
      uploading: false,
      updateTargetDoc: null,
      // 图谱
      graphLoading: false,
      graphEmpty: true,
      graphError: '',
      graphStats: { nodeCount: 0, edgeCount: 0 },
      graphLimitHit: false,
      selectedNode: null,
      graphNodeIndex: new Map(),
      // 图谱交互：搜索 / 分类筛选 / 布局 / 相邻高亮
      graphNodes: [],
      graphLinks: [],
      graphCategories: [],
      graphLayout: 'force',
      graphKeyword: '',
      graphSelectedCats: [],
      graphMatchedCount: 0,
      graphVisibleNodeCount: 0,
      graphVisibleLinkCount: 0,
      graphFilterEmpty: false,
      graphKeywordTimer: null,
      selectedNodeId: null,
      // 顶部统计条
      stats: null,
      statsLoading: false,
      statsError: '',
      // 语义检索测试
      searchQuery: '',
      searchLoading: false,
      searchError: '',
      searchHasSearched: false,
      searchResults: [],
      lastSearchQuery: '',
      selectedResultIndex: -1,
      searchExamples: SEARCH_EXAMPLES,
      // 新建/重命名弹窗
      dialogVisible: false,
      dialogMode: 'create',
      dialogTargetKb: null,
      dialogSubmitting: false,
      dialogForm: { name: '', description: '' },
    }
  },
  computed: {
    currentKb() {
      if (this.currentKbId == null) return null
      return this.kbList.find((kb) => kb.id === this.currentKbId) || null
    },
    // 统计接口失败且已结束加载时，标记为降级
    statsDegraded() {
      return this.currentKb != null && !this.stats && !this.statsLoading
    },
    // 顶部统计条：优先用 /kb/{id}/stats，失败时用本地文档/图谱数据降级
    statItems() {
      const stats = this.stats || {}
      const hasStats = !!this.stats
      const docFallback = this.documents.length || (this.currentKb && this.currentKb.docCount) || 0
      const chunkFallback = this.documents.reduce((sum, doc) => sum + (Number(doc.chunkCount) || 0), 0)
      const entityFallback = this.graphStats.nodeCount || 0
      const relationFallback = this.graphStats.edgeCount || 0
      const resolve = (primary, fallback, fallbackLabel) => {
        if (hasStats && primary !== undefined && primary !== null && primary !== '') {
          return { value: this.formatCount(primary), degraded: false, title: '来自 /kb/{kbId}/stats 接口' }
        }
        if (fallback) {
          return { value: this.formatCount(fallback), degraded: true, title: fallbackLabel }
        }
        return { value: '—', degraded: true, title: '统计接口暂不可用，且暂无本地数据可降级' }
      }
      const docsItem = resolve(stats.docCount, docFallback, '降级值：来自当前知识库文档列表')
      const chunksItem = resolve(stats.chunkCount, chunkFallback, '降级值：由文档块数求和')
      const entitiesItem = resolve(stats.entityCount, entityFallback, '降级值：来自已加载的知识图谱')
      const relationsItem = resolve(stats.relationCount, relationFallback, '降级值：来自已加载的知识图谱')
      return [
        { key: 'docs', label: '文档数', icon: 'document', tone: 'emerald', ...docsItem },
        { key: 'chunks', label: '向量块数', icon: 'files', tone: 'sky', ...chunksItem },
        { key: 'entities', label: '图谱实体', icon: 'share', tone: 'violet', ...entitiesItem },
        { key: 'relations', label: '图谱关系', icon: 'connection', tone: 'amber', ...relationsItem },
      ]
    },
    graphFilterActive() {
      return !!this.graphKeyword || this.graphSelectedCats.length > 0
    },
    embeddingText() {
      return (this.stats && this.stats.embedding) || ''
    },
  },
  mounted() {
    this.loadKbList()
    window.addEventListener('resize', this.handleResize)
  },
  beforeUnmount() {
    window.removeEventListener('resize', this.handleResize)
    if (this.graphKeywordTimer) {
      clearTimeout(this.graphKeywordTimer)
      this.graphKeywordTimer = null
    }
    if (this.graphChart) {
      this.graphChart.dispose()
      this.graphChart = null
    }
  },
  methods: {
    formatSize,
    formatDateTime,
    fileExt,

    // ==================== 知识库 ====================
    async loadKbList(selectId) {
      this.kbLoading = true
      try {
        const res = await request.get('/kb/list')
        if (res && res.code === 200) {
          this.kbList = extractList(res.data).map(normalizeKb)
          const previousKbId = this.currentKbId
          const wanted = selectId != null ? selectId : this.currentKbId
          const matched = this.kbList.find((kb) => kb.id === wanted)
          if (matched) {
            this.currentKbId = matched.id
          } else if (this.kbList.length) {
            this.currentKbId = this.kbList[0].id
          } else {
            this.currentKbId = null
          }
          if (previousKbId !== this.currentKbId) {
            this.resetSearchPanel()
            this.restartStats()
            this.graphKeyword = ''
            this.graphSelectedCats = []
            this.graphMatchedCount = 0
            this.selectedNodeId = null
          }
          await this.loadDocuments()
          this.loadStats()
          if (this.activeTab === 'graph' && this.currentKbId != null) {
            this.loadGraph()
          }
        } else {
          ElMessage.error((res && res.msg) || '获取知识库列表失败')
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '获取知识库列表失败，请稍后重试'))
      } finally {
        this.kbLoading = false
      }
    },

    selectKb(kb) {
      if (!kb || kb.id === this.currentKbId) return
      this.currentKbId = kb.id
      this.selectedNode = null
      this.selectedNodeId = null
      this.graphEmpty = true
      this.graphStats = { nodeCount: 0, edgeCount: 0 }
      this.graphKeyword = ''
      this.graphSelectedCats = []
      this.graphMatchedCount = 0
      this.disposeGraph()
      this.resetSearchPanel()
      this.restartStats()
      this.loadDocuments()
      this.loadStats()
      if (this.activeTab === 'graph') {
        this.$nextTick(() => this.loadGraph())
      }
    },

    openCreateKb() {
      this.dialogMode = 'create'
      this.dialogTargetKb = null
      this.dialogForm = { name: '', description: '' }
      this.dialogVisible = true
    },

    openRenameKb(kb) {
      this.dialogMode = 'rename'
      this.dialogTargetKb = kb
      this.dialogForm = { name: kb.name, description: kb.description || '' }
      this.dialogVisible = true
    },

    closeDialog() {
      if (this.dialogSubmitting) return
      this.dialogVisible = false
      this.dialogTargetKb = null
    },

    async submitDialog() {
      if (this.dialogSubmitting) return
      const name = (this.dialogForm.name || '').trim()
      if (!name) {
        ElMessage.warning('请输入知识库名称')
        return
      }
      const description = (this.dialogForm.description || '').trim()
      this.dialogSubmitting = true
      try {
        if (this.dialogMode === 'create') {
          const res = await request.post('/kb', { name, description })
          if (res && res.code === 200) {
            ElMessage.success('知识库创建成功')
            this.dialogVisible = false
            const created = res.data || {}
            const newId = created.kbId != null ? created.kbId : created.id
            await this.loadKbList(newId != null ? Number(newId) : null)
          } else {
            ElMessage.error((res && res.msg) || '创建知识库失败')
          }
        } else {
          const kb = this.dialogTargetKb
          const res = await request.put('/kb/' + kb.id, { name, description })
          if (res && res.code === 200) {
            ElMessage.success('知识库已更新')
            this.dialogVisible = false
            await this.loadKbList(kb.id)
          } else {
            ElMessage.error((res && res.msg) || '重命名失败')
          }
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '操作失败，请稍后重试'))
      } finally {
        this.dialogSubmitting = false
      }
    },

    async removeKb(kb) {
      try {
        await ElMessageBox.confirm(
          '删除知识库“' + kb.name + '”后，其下所有文档、向量与图谱数据都会被删除，且不可恢复。确定删除吗？',
          '删除知识库',
          { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
        )
      } catch (error) {
        return
      }
      try {
        const res = await request.delete('/kb/' + kb.id)
        if (res && res.code === 200) {
          ElMessage.success('知识库已删除')
          if (this.currentKbId === kb.id) {
            this.currentKbId = null
            this.documents = []
            this.disposeGraph()
            this.graphEmpty = true
            this.graphStats = { nodeCount: 0, edgeCount: 0 }
            this.resetSearchPanel()
            this.restartStats()
          }
          await this.loadKbList()
        } else {
          ElMessage.error((res && res.msg) || '删除知识库失败')
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '删除知识库失败，请稍后重试'))
      }
    },

    // ==================== 文档管理 ====================
    async loadDocuments() {
      if (this.currentKbId == null) {
        this.documents = []
        return
      }
      this.docsLoading = true
      try {
        const res = await request.get('/kb/' + this.currentKbId + '/documents')
        if (res && res.code === 200) {
          this.documents = extractList(res.data).map(normalizeDoc)
        } else {
          ElMessage.error((res && res.msg) || '获取文档列表失败')
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '获取文档列表失败，请稍后重试'))
      } finally {
        this.docsLoading = false
      }
    },

    validateFile(file) {
      if (!file) return '未选择文件'
      const ext = fileExt(file.name)
      const allowed = ['txt', 'md', 'pdf', 'docx', 'xlsx', 'csv']
      if (!allowed.includes(ext)) {
        return '不支持的文件类型，仅支持 txt / md / pdf / docx / xlsx / csv'
      }
      if (file.size > 20 * 1024 * 1024) {
        return '文件过大，单个文件不能超过 20MB'
      }
      return ''
    },

    triggerUpload() {
      if (this.currentKbId == null || this.uploading) return
      const input = this.$refs.uploadInput
      if (input) {
        input.value = ''
        input.click()
      }
    },

    onUploadChange(event) {
      const input = event && event.target
      const file = input && input.files && input.files[0]
      if (input) input.value = ''
      if (!file) return
      const invalid = this.validateFile(file)
      if (invalid) {
        ElMessage.warning(invalid)
        return
      }
      this.uploadDocument(file)
    },

    async uploadDocument(file) {
      this.uploading = true
      try {
        const formData = new FormData()
        formData.append('file', file)
        // 本项目的 request 默认 Content-Type 为 application/json，multipart 必须显式声明；
        // boundary 由浏览器自动补全。同步解析/向量化/构图耗时，超时放宽到 60s。
        const res = await request.post('/kb/' + this.currentKbId + '/documents', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 60000,
        })
        if (res && res.code === 200) {
          const data = res.data || {}
          const chunks = data.chunks != null ? data.chunks : data.chunkCount
          ElMessage.success('文档上传成功' + (chunks != null ? '，解析出 ' + chunks + ' 个文本块' : ''))
          await this.loadKbList(this.currentKbId)
        } else {
          ElMessage.error((res && res.msg) || '文档上传失败')
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '文档上传失败，请稍后重试'))
      } finally {
        this.uploading = false
      }
    },

    triggerUpdate(doc) {
      if (this.uploading) return
      this.updateTargetDoc = doc
      const input = this.$refs.updateInput
      if (input) {
        input.value = ''
        input.click()
      }
    },

    onUpdateChange(event) {
      const input = event && event.target
      const file = input && input.files && input.files[0]
      if (input) input.value = ''
      if (!file) return
      const invalid = this.validateFile(file)
      if (invalid) {
        ElMessage.warning(invalid)
        return
      }
      const doc = this.updateTargetDoc
      if (!doc) return
      this.updateDocument(doc, file)
    },

    async updateDocument(doc, file) {
      this.uploading = true
      try {
        const formData = new FormData()
        formData.append('file', file)
        const res = await request.put('/kb/documents/' + doc.docId, formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 60000,
        })
        if (res && res.code === 200) {
          ElMessage.success('文档已更新并重新构建向量/图谱')
          this.updateTargetDoc = null
          await this.loadKbList(this.currentKbId)
        } else {
          ElMessage.error((res && res.msg) || '更新文档失败')
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '更新文档失败，请稍后重试'))
      } finally {
        this.uploading = false
      }
    },

    async downloadDoc(doc) {
      try {
        // 响应类型为 blob 时，request 拦截器返回完整 response 对象
        const response = await request.get(
          '/kb/documents/' + doc.docId + '/download',
          {},
          { responseType: 'blob', timeout: 60000 }
        )
        const blob = response && response.data instanceof Blob ? response.data : new Blob([response && response.data])
        let filename = doc.filename || 'document'
        const headers = (response && response.headers) || {}
        const disposition = headers['content-disposition'] || headers['Content-Disposition'] || ''
        if (disposition) {
          const match = /filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i.exec(disposition)
          if (match && match[1]) {
            try {
              filename = decodeURIComponent(match[1])
            } catch (e) {
              filename = match[1]
            }
          }
        }
        const url = URL.createObjectURL(blob)
        const link = document.createElement('a')
        link.href = url
        link.download = filename
        document.body.appendChild(link)
        link.click()
        document.body.removeChild(link)
        setTimeout(() => URL.revokeObjectURL(url), 1000)
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '文件下载失败，请稍后重试'))
      }
    },

    async removeDoc(doc) {
      try {
        await ElMessageBox.confirm(
          '删除文档“' + doc.filename + '”后，其文本块、向量与图谱数据会一并删除。确定删除吗？',
          '删除文档',
          { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
        )
      } catch (error) {
        return
      }
      try {
        const res = await request.delete('/kb/documents/' + doc.docId)
        if (res && res.code === 200) {
          ElMessage.success('文档已删除')
          await this.loadKbList(this.currentKbId)
        } else {
          ElMessage.error((res && res.msg) || '删除文档失败')
        }
      } catch (error) {
        ElMessage.error(await getErrorMessage(error, '删除文档失败，请稍后重试'))
      }
    },

    docStatusText(status) {
      if (status === null || status === undefined || status === '') return '已入库'
      if (typeof status === 'number') {
        return ({ 0: '待处理', 1: '已入库', 2: '解析失败', 3: '处理中' })[status] || '状态 ' + status
      }
      const key = String(status).toLowerCase()
      const map = {
        success: '已入库', ok: '已入库', done: '已入库', ready: '已入库', '1': '已入库',
        failed: '解析失败', fail: '解析失败', error: '解析失败', '0': '解析失败',
        parsing: '解析中', processing: '处理中', pending: '待处理',
      }
      return map[key] || String(status)
    },

    docStatusClass(status) {
      const text = this.docStatusText(status)
      if (text.indexOf('失败') >= 0) return 'failed'
      if (text.indexOf('处理') >= 0 || text.indexOf('待') >= 0 || text.indexOf('解析中') >= 0) return 'pending'
      return 'success'
    },

    // ==================== 顶部统计条 ====================
    async loadStats() {
      const kbId = this.currentKbId
      if (kbId == null) {
        this.stats = null
        this.statsError = ''
        this.statsLoading = false
        return
      }
      this.statsLoading = true
      this.statsError = ''
      try {
        // 契约：GET /kb/{kbId}/stats -> { docCount, chunkCount, entityCount, relationCount, embedding, ... }
        const res = await request.get('/kb/' + kbId + '/stats', {}, { timeout: 15000 })
        if (this.currentKbId !== kbId) return
        if (res && res.code === 200 && res.data && typeof res.data === 'object') {
          this.stats = res.data
        } else {
          this.stats = null
          this.statsError = (res && res.msg) || '统计接口暂不可用'
        }
      } catch (error) {
        if (this.currentKbId !== kbId) return
        // 统计条属于增强信息：失败不弹错误提示，静默降级
        this.stats = null
        this.statsError = await getErrorMessage(error, '统计接口暂不可用（后端未部署 /kb/{kbId}/stats 时自动降级）')
      } finally {
        if (this.currentKbId === kbId) this.statsLoading = false
      }
    },

    restartStats() {
      this.stats = null
      this.statsError = ''
      this.statsLoading = false
    },

    statIcon(key) {
      return STAT_ICONS[key] || Share
    },

    formatCount(value) {
      const num = Number(value)
      if (!Number.isFinite(num) || num < 0) return '—'
      if (num >= 10000) return (num / 10000).toFixed(1).replace(/\.0$/, '') + ' 万'
      return String(Math.round(num))
    },

    // ==================== 语义检索测试 ====================
    async submitSearch() {
      const query = this.searchQuery.trim()
      if (!query || this.searchLoading || this.currentKbId == null) return
      const kbId = this.currentKbId
      this.searchLoading = true
      this.searchError = ''
      this.selectedResultIndex = -1
      try {
        // 契约：GET /kb/{kbId}/search?q=...&topK=5 -> { results: [{docId, filename, text, score}] }
        const res = await request.get('/kb/' + kbId + '/search', { q: query, topK: 5 }, { timeout: 20000 })
        if (this.currentKbId !== kbId) return
        this.searchHasSearched = true
        this.lastSearchQuery = query
        if (res && res.code === 200) {
          this.searchResults = this.normalizeSearchResults(res.data)
        } else {
          this.searchResults = []
          this.searchError = (res && res.msg) || '语义检索失败'
        }
      } catch (error) {
        if (this.currentKbId !== kbId) return
        this.searchHasSearched = true
        this.lastSearchQuery = query
        this.searchResults = []
        this.searchError = await getErrorMessage(error, '语义检索暂不可用，请确认后端 /kb/{kbId}/search 已就绪')
      } finally {
        if (this.currentKbId === kbId) this.searchLoading = false
      }
    },

    // 兼容 Spring 包装 / rag-service 原始返回 / 字段名微调
    normalizeSearchResults(data, depth = 0) {
      let list = []
      if (Array.isArray(data)) {
        list = data
      } else if (data && typeof data === 'object') {
        const candidates = [data.results, data.list, data.records, data.items, data.hits, data.data]
        for (const candidate of candidates) {
          if (Array.isArray(candidate)) {
            list = candidate
            break
          }
        }
        if (!list.length && depth < 3 && data.data && typeof data.data === 'object' && !Array.isArray(data.data)) {
          return this.normalizeSearchResults(data.data, depth + 1)
        }
      }
      return list.map((item, index) => {
        const source = item && typeof item === 'object' ? item : {}
        const docId = Number(pick(source, ['docId', 'doc_id', 'documentId', 'document_id'], 0)) || null
        const filename = String(
          pick(source, ['filename', 'fileName', 'file_name', 'docName', 'doc_name'], '') ||
            (docId ? '文档 ' + docId : '文档 ' + (index + 1))
        )
        return {
          docId,
          chunkId: pick(source, ['chunkId', 'chunk_id', 'id'], ''),
          filename,
          text: String(pick(source, ['text', 'snippet', 'content', 'chunk'], '')).trim(),
          score: this.parseScore(pick(source, ['score', 'similarity', 'distance'], null)),
          raw: source,
        }
      })
    },

    parseScore(value) {
      if (value === null || value === undefined || value === '') return null
      const num = Number(value)
      return Number.isFinite(num) ? num : null
    },

    scorePercent(score) {
      const num = Number(score)
      if (score === null || score === undefined || !Number.isFinite(num)) return 0
      return Math.max(2, Math.min(100, num * 100))
    },

    formatScore(score) {
      const num = Number(score)
      if (score === null || score === undefined || !Number.isFinite(num)) return '—'
      return (Math.max(0, Math.min(1, num)) * 100).toFixed(1) + '%'
    },

    selectResult(index) {
      this.selectedResultIndex = this.selectedResultIndex === index ? -1 : index
    },

    runExampleSearch(question) {
      this.searchQuery = question
      this.submitSearch()
    },

    clearSearchResults() {
      this.searchResults = []
      this.selectedResultIndex = -1
      this.searchHasSearched = false
      this.lastSearchQuery = ''
    },

    clearSearch() {
      this.searchQuery = ''
      this.searchError = ''
      this.clearSearchResults()
    },

    resetSearchPanel() {
      this.searchQuery = ''
      this.searchLoading = false
      this.searchError = ''
      this.searchHasSearched = false
      this.searchResults = []
      this.lastSearchQuery = ''
      this.selectedResultIndex = -1
    },

    // ==================== 知识图谱 ====================
    switchTab(tab) {
      this.activeTab = tab
      if (tab === 'graph') {
        this.$nextTick(() => {
          if (this.graphEmpty || !this.graphChart) {
            this.loadGraph()
          } else {
            this.handleResize()
          }
        })
      } else if (tab === 'search') {
        this.$nextTick(() => {
          const input = this.$refs.searchInput
          if (input && input.focus) input.focus()
        })
      }
    },

    disposeChart() {
      if (this.graphChart) {
        this.graphChart.dispose()
        this.graphChart = null
      }
    },

    disposeGraph() {
      this.disposeChart()
      this.graphNodeIndex = new Map()
      this.selectedNode = null
      this.selectedNodeId = null
      this.graphNodes = []
      this.graphLinks = []
      this.graphCategories = []
      this.graphVisibleNodeCount = 0
      this.graphVisibleLinkCount = 0
      this.graphFilterEmpty = false
      this.graphMatchedCount = 0
    },

    async loadGraph() {
      if (this.currentKbId == null) return
      this.graphLoading = true
      this.graphError = ''
      try {
        const res = await request.get(
          '/kb/' + this.currentKbId + '/graph',
          { limit: GRAPH_LIMIT },
          { timeout: 30000 }
        )
        if (res && res.code === 200) {
          const { nodes, links } = normalizeGraph(res.data)
          this.graphNodes = nodes
          this.graphLinks = links
          this.graphCategories = []
          nodes.forEach((node) => {
            if (this.graphCategories.indexOf(node.category) < 0) this.graphCategories.push(node.category)
          })
          this.graphStats = { nodeCount: nodes.length, edgeCount: links.length }
          this.graphLimitHit = nodes.length >= GRAPH_LIMIT || links.length >= GRAPH_LIMIT
          this.graphEmpty = nodes.length === 0
          this.selectedNode = null
          this.selectedNodeId = null
          this.graphKeyword = ''
          this.graphSelectedCats = []
          this.graphMatchedCount = 0
          this.graphNodeIndex = new Map(nodes.map((node) => [node.id, node]))
          await this.$nextTick()
          if (nodes.length) {
            this.renderGraphView(true)
          } else {
            this.disposeGraph()
          }
        } else {
          this.graphEmpty = true
          this.graphError = (res && res.msg) || '获取知识图谱失败'
          this.disposeGraph()
        }
      } catch (error) {
        this.graphEmpty = true
        this.disposeGraph()
        this.graphError = await getErrorMessage(error, '图谱服务暂不可用，请稍后重试')
        ElMessage.error(this.graphError)
      } finally {
        this.graphLoading = false
      }
    },

    // 构建当前视图（分类筛选 + 搜索高亮 + 相邻高亮 + 布局）
    buildGraphOption() {
      const keyword = (this.graphKeyword || '').trim().toLowerCase()
      const selectedCats = this.graphSelectedCats || []
      const visibleNodes = this.graphNodes.filter(
        (node) => !selectedCats.length || selectedCats.indexOf(node.category) >= 0
      )
      const visibleIds = new Set(visibleNodes.map((node) => node.id))
      const visibleLinks = this.graphLinks.filter(
        (link) => visibleIds.has(link.source) && visibleIds.has(link.target)
      )
      this.graphVisibleNodeCount = visibleNodes.length
      this.graphVisibleLinkCount = visibleLinks.length
      this.graphFilterEmpty = this.graphNodes.length > 0 && visibleNodes.length === 0

      // 搜索命中（按节点名称，忽略大小写）
      let keywordMatches = []
      if (keyword) {
        keywordMatches = visibleNodes.filter(
          (node) => String(node.name || '').toLowerCase().indexOf(keyword) >= 0
        )
        this.graphMatchedCount = keywordMatches.length
      }

      // 高亮集合：优先“选中节点 + 相邻节点”，其次“搜索命中节点”；为空表示不高亮
      let highlightIds = null
      if (this.selectedNodeId != null && visibleIds.has(this.selectedNodeId)) {
        highlightIds = new Set([this.selectedNodeId])
        visibleLinks.forEach((link) => {
          if (link.source === this.selectedNodeId) highlightIds.add(link.target)
          if (link.target === this.selectedNodeId) highlightIds.add(link.source)
        })
      } else if (keyword) {
        highlightIds = new Set(keywordMatches.map((node) => node.id))
      }

      const categories = this.graphCategories
      const categoryIndex = new Map(categories.map((name, index) => [name, index]))
      const textColor = this.getCssVar('--foreground-regular', '#666')
      const primaryColor = this.getCssVar('--primary', '#10b981')
      const showAllLabels = this.graphLayout === 'force' || visibleNodes.length <= 80
      const selectedId = this.selectedNodeId

      const chartNodes = visibleNodes.map((node) => {
        const index = categoryIndex.get(node.category) || 0
        const baseSize = Math.max(16, Math.min(48, 16 + Math.log2(node.degree + 1) * 9))
        const highlighted = !highlightIds || highlightIds.has(node.id)
        const isSelected = node.id === selectedId
        const itemStyle = {
          color: GRAPH_PALETTE[index % GRAPH_PALETTE.length],
          opacity: highlighted ? 1 : 0.14,
        }
        if (isSelected) {
          itemStyle.borderColor = primaryColor
          itemStyle.borderWidth = 3
          itemStyle.shadowBlur = 14
          itemStyle.shadowColor = primaryColor
        } else if (highlighted && highlightIds) {
          itemStyle.borderColor = primaryColor
          itemStyle.borderWidth = 1.5
        }
        return {
          id: node.id,
          name: node.name,
          category: index,
          value: node.value,
          symbolSize: isSelected ? baseSize * 1.25 : highlighted ? baseSize : Math.max(12, baseSize * 0.8),
          itemStyle,
          label: {
            show: highlighted && (highlightIds !== null || showAllLabels),
            fontWeight: isSelected ? 700 : 400,
            color: highlighted ? textColor : 'rgba(140, 140, 140, 0.35)',
          },
        }
      })

      const chartLinks = visibleLinks.map((link) => {
        const linkedToSelection =
          selectedId != null && (link.source === selectedId || link.target === selectedId)
        const bothHighlighted =
          !highlightIds || (highlightIds.has(link.source) && highlightIds.has(link.target))
        return {
          source: link.source,
          target: link.target,
          value: link.value,
          rawLabel: link.label,
          lineStyle: {
            opacity: linkedToSelection ? 0.95 : bothHighlighted ? 0.55 : 0.06,
            width: linkedToSelection ? 2.4 : bothHighlighted ? 1 : 0.6,
          },
        }
      })

      const series = {
        type: 'graph',
        layout: this.graphLayout,
        roam: true,
        draggable: true,
        scaleLimit: { min: 0.2, max: 6 },
        edgeSymbol: ['none', 'arrow'],
        edgeSymbolSize: 6,
        lineStyle: { color: 'source', opacity: 0.55, width: 1, curveness: 0.08 },
        label: {
          show: true,
          position: 'right',
          distance: 4,
          fontSize: 11,
          color: textColor,
          formatter: '{b}',
        },
        categories: categories.map((name, index) => ({
          name,
          itemStyle: { color: GRAPH_PALETTE[index % GRAPH_PALETTE.length] },
        })),
        data: chartNodes,
        links: chartLinks,
        emphasis: {
          focus: 'adjacency',
          lineStyle: { width: 2, opacity: 0.9 },
          label: { fontWeight: 600 },
        },
      }
      if (this.graphLayout === 'force') {
        series.force = { repulsion: 260, edgeLength: [70, 160], gravity: 0.06 }
      } else {
        series.circular = { rotateLabel: true }
      }

      return {
        tooltip: {
          backgroundColor: 'rgba(255,255,255,0.95)',
          borderColor: '#d1d5db',
          textStyle: { color: '#333', fontSize: 12 },
          formatter: (params) => {
            if (params.dataType === 'edge') {
              const edge = params.data
              const source = this.graphNodeIndex.get(edge.source)
              const target = this.graphNodeIndex.get(edge.target)
              return (
                (source ? source.name : edge.source) +
                ' — ' +
                (target ? target.name : edge.target) +
                '<br/>关系：' + (edge.rawLabel || '共现') +
                '<br/>权重：' + edge.value
              )
            }
            const data = params.data
            const category = categories[data.category] || '实体'
            return data.name + '<br/>类型：' + category + '<br/>权重：' + data.value
          },
        },
        legend: categories.length
          ? [{
              type: 'scroll',
              data: categories,
              top: 4,
              left: 'center',
              itemWidth: 12,
              itemHeight: 8,
              textStyle: { color: textColor, fontSize: 12 },
            }]
          : undefined,
        animationDuration: this.graphLayout === 'force' ? 800 : 600,
        series: [series],
      }
    },

    renderGraphView(full) {
      const container = this.$refs.graphRef
      if (!container) return
      if (!this.graphChart) {
        this.graphChart = echarts.init(container)
        this.graphChart.on('click', this.onGraphClick)
        full = true
      }
      this.graphChart.setOption(this.buildGraphOption(), !!full)
    },

    onGraphClick(params) {
      if (!params || params.dataType !== 'node') {
        this.clearNodeSelection()
        return
      }
      const node = this.graphNodeIndex.get(String(params.data.id))
      if (!node) {
        this.clearNodeSelection()
        return
      }
      this.selectGraphNode(node.id)
    },

    // 点击节点：高亮自身与相邻节点，并展示节点详情
    selectGraphNode(nodeId) {
      const node = this.graphNodeIndex.get(String(nodeId))
      if (!node) return
      const neighborIds = []
      this.graphLinks.forEach((link) => {
        if (link.source === node.id && neighborIds.indexOf(link.target) < 0) neighborIds.push(link.target)
        if (link.target === node.id && neighborIds.indexOf(link.source) < 0) neighborIds.push(link.source)
      })
      const neighbors = neighborIds
        .map((id) => this.graphNodeIndex.get(id))
        .filter(Boolean)
        .sort((a, b) => b.degree - a.degree)
        .map((item) => ({ id: item.id, name: item.name }))
      this.selectedNodeId = node.id
      this.selectedNode = {
        id: node.id,
        name: node.name,
        category: node.category,
        value: node.value,
        degree: node.degree,
        neighbors,
      }
      this.renderGraphView(false)
    },

    clearNodeSelection() {
      if (this.selectedNodeId == null && !this.selectedNode) return
      this.selectedNodeId = null
      this.selectedNode = null
      this.renderGraphView(false)
    },

    onGraphKeywordInput() {
      if (this.graphKeywordTimer) clearTimeout(this.graphKeywordTimer)
      this.graphKeywordTimer = setTimeout(() => {
        this.graphKeywordTimer = null
        if (!this.graphKeyword.trim()) this.graphMatchedCount = 0
        this.renderGraphView(false)
      }, 180)
    },

    clearGraphKeyword() {
      if (this.graphKeywordTimer) {
        clearTimeout(this.graphKeywordTimer)
        this.graphKeywordTimer = null
      }
      this.graphKeyword = ''
      this.graphMatchedCount = 0
      this.renderGraphView(false)
    },

    // 回车定位到第一个命中节点（选中并高亮其相邻节点）
    focusFirstMatchedNode() {
      const keyword = (this.graphKeyword || '').trim().toLowerCase()
      if (!keyword) return
      const selectedCats = this.graphSelectedCats || []
      const matched = this.graphNodes.find(
        (node) =>
          (!selectedCats.length || selectedCats.indexOf(node.category) >= 0) &&
          String(node.name || '').toLowerCase().indexOf(keyword) >= 0
      )
      if (matched) this.selectGraphNode(matched.id)
    },

    setGraphLayout(layout) {
      if (this.graphLayout === layout) return
      this.graphLayout = layout
      this.selectedNodeId = null
      this.selectedNode = null
      this.$nextTick(() => this.renderGraphView(true))
    },

    toggleCategory(category) {
      const index = this.graphSelectedCats.indexOf(category)
      if (index >= 0) {
        this.graphSelectedCats.splice(index, 1)
      } else {
        this.graphSelectedCats.push(category)
      }
      if (this.selectedNodeId != null) {
        const node = this.graphNodeIndex.get(this.selectedNodeId)
        if (node && this.graphSelectedCats.length && this.graphSelectedCats.indexOf(node.category) < 0) {
          this.selectedNodeId = null
          this.selectedNode = null
        }
      }
      this.$nextTick(() => this.renderGraphView(false))
    },

    clearCategoryFilter() {
      if (!this.graphSelectedCats.length) return
      this.graphSelectedCats = []
      this.$nextTick(() => this.renderGraphView(false))
    },

    resetGraphFilters() {
      this.graphKeyword = ''
      this.graphMatchedCount = 0
      this.graphSelectedCats = []
      this.selectedNodeId = null
      this.selectedNode = null
      this.$nextTick(() => this.renderGraphView(false))
    },

    handleResize() {
      if (!this.graphChart) return
      const container = this.$refs.graphRef
      if (container && container.offsetParent) {
        this.graphChart.resize()
      }
    },

    getCssVar(name, fallback) {
      const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
      return value || fallback
    },

    // ==================== 跳转 AI 问答 ====================
    startQa() {
      if (!this.currentKb) return
      this.$router.push({ name: 'AiChat', query: { kbId: String(this.currentKb.id), mode: 'rag' } })
    },

    startGraphQa() {
      if (!this.currentKb) return
      this.$router.push({ name: 'AiChat', query: { kbId: String(this.currentKb.id), mode: 'graph' } })
    },
  },
}
</script>

<style scoped>
.knowledge-page {
  display: flex;
  gap: 16px;
  height: calc(100vh - 150px);
  min-height: 520px;
}

/* ========== 左侧知识库列表 ========== */
.kb-panel {
  width: 264px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.kb-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 16px 12px;
  border-bottom: 1px solid var(--border-light);
}
.kb-panel-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--foreground);
}

.kb-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.kb-list-tip {
  padding: 24px 0;
  text-align: center;
  font-size: 13px;
  color: var(--foreground-muted);
}

.kb-empty {
  padding: 40px 16px;
  text-align: center;
  font-size: 13px;
  color: var(--foreground-muted);
}
.kb-empty p { margin: 0 0 6px; }
.kb-empty-hint { font-size: 12px; color: var(--foreground-placeholder); }

.kb-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 10px 12px;
  border-radius: var(--radius-lg);
  cursor: pointer;
  transition: all 0.2s ease;
  border: 1px solid transparent;
}
.kb-item:hover { background: var(--background-deep); }
.kb-item.active {
  background: var(--primary-bg);
  border-color: hsl(var(--primary-h), var(--primary-s), 60% / 30%);
}
.kb-item-main { min-width: 0; flex: 1; }
.kb-item-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--foreground);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kb-item.active .kb-item-name { color: var(--primary); font-weight: 600; }
.kb-item-meta {
  margin-top: 2px;
  font-size: 11px;
  color: var(--foreground-muted);
}
.kb-item-actions { display: none; gap: 2px; }
.kb-item:hover .kb-item-actions,
.kb-item.active .kb-item-actions { display: flex; }

/* ========== 通用小按钮 ========== */
.icon-btn {
  width: 26px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--foreground-muted);
  cursor: pointer;
  font-size: 15px;
  transition: all 0.2s ease;
  padding: 0;
}
.icon-btn:hover { background: var(--bg-secondary); color: var(--primary); }
.icon-btn.sm { width: 22px; height: 22px; font-size: 13px; }
.icon-btn.danger:hover { background: var(--danger-bg); color: var(--danger); }

/* ========== 右侧主区域 ========== */
.kb-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}

.kb-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 20px 12px;
}
.kb-title-wrap { min-width: 0; }
.kb-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--foreground);
  letter-spacing: -0.3px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kb-desc {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--foreground-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kb-toolbar-actions { display: flex; gap: 8px; flex-shrink: 0; }

.kb-tabs {
  display: flex;
  gap: 4px;
  padding: 0 20px;
  border-bottom: 1px solid var(--border-light);
}
.kb-tabs button {
  padding: 10px 14px;
  border: none;
  background: transparent;
  color: var(--foreground-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  position: relative;
  transition: color 0.2s ease;
}
.kb-tabs button:hover { color: var(--primary); }
.kb-tabs button.active { color: var(--primary); font-weight: 600; }
.kb-tabs button.active::after {
  content: '';
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: -1px;
  height: 2px;
  border-radius: 2px;
  background: var(--primary);
}

/* ========== 顶部统计条 ========== */
.kb-stats {
  display: flex;
  align-items: stretch;
  gap: 10px;
  padding: 0 20px 12px;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.kb-stat {
  flex: 1 1 0;
  min-width: 132px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--background);
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.kb-stat:hover { border-color: var(--border); box-shadow: var(--shadow-sm); }
.kb-stat.degraded { border-style: dashed; }
.kb-stat-icon {
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--radius-md);
  font-size: 17px;
}
.kb-stat-icon.tone-emerald { background: var(--primary-bg); color: var(--primary); }
.kb-stat-icon.tone-sky { background: hsl(205 85% 50% / 12%); color: hsl(205 80% 48%); }
.kb-stat-icon.tone-violet { background: hsl(265 70% 60% / 12%); color: hsl(265 60% 58%); }
.kb-stat-icon.tone-amber { background: var(--warning-bg); color: var(--warning); }
.kb-stat-body { min-width: 0; }
.kb-stat-value { font-size: 17px; font-weight: 700; line-height: 1.2; color: var(--foreground); }
.kb-stat-label { margin-top: 2px; font-size: 11px; color: var(--foreground-muted); white-space: nowrap; }
.kb-stats-note { align-self: center; font-size: 11px; color: var(--foreground-placeholder); cursor: help; }

.tab-panel {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.panel-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  flex-shrink: 0;
}
.panel-tip { font-size: 12px; color: var(--foreground-muted); }
.panel-tip b { color: var(--primary); font-weight: 600; }
.panel-warn { color: var(--warning); margin-left: 4px; }
.panel-toolbar-actions { display: flex; gap: 8px; }

/* ========== 图谱：节点搜索 / 布局切换 / 分类筛选 ========== */
.graph-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 20px 10px;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.graph-search {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 250px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md);
  background: var(--card);
  transition: all 0.2s ease;
}
.graph-search:focus-within {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 16%);
}
.graph-search-icon { font-size: 14px; color: var(--foreground-placeholder); }
.graph-search-input {
  flex: 1;
  min-width: 0;
  height: 100%;
  border: none;
  outline: none;
  background: transparent;
  font-size: 12px;
  color: var(--foreground);
}
.graph-search-input::placeholder { color: var(--foreground-placeholder); }
.graph-layout-switch {
  display: inline-flex;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
}
.graph-layout-switch button {
  border: none;
  background: var(--card);
  color: var(--foreground-muted);
  font-size: 12px;
  padding: 6px 13px;
  cursor: pointer;
  transition: all 0.2s ease;
}
.graph-layout-switch button + button { border-left: 1px solid var(--border); }
.graph-layout-switch button:hover { color: var(--primary); }
.graph-layout-switch button.active { background: var(--primary); color: var(--text-on-primary); }
.graph-match-tip { font-size: 12px; color: var(--foreground-muted); }
.graph-match-tip b { color: var(--primary); }
.graph-categories {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 20px 10px;
  overflow-x: auto;
  flex-shrink: 0;
}
.graph-categories-label { margin-right: 2px; font-size: 11px; color: var(--foreground-placeholder); flex-shrink: 0; }
.cat-chip {
  flex-shrink: 0;
  padding: 4px 11px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--card);
  color: var(--foreground-muted);
  font-size: 11px;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}
.cat-chip:hover { border-color: var(--primary); color: var(--primary); }
.cat-chip.active {
  background: var(--primary-bg);
  border-color: hsl(var(--primary-h), var(--primary-s), 60% / 45%);
  color: var(--primary);
  font-weight: 600;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--card);
  color: var(--foreground-regular);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
  outline: none;
}
.btn:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
.btn:disabled { cursor: not-allowed; opacity: 0.6; }
.btn-primary {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--text-on-primary);
}
.btn-primary:hover:not(:disabled) {
  background: var(--primary-hover);
  border-color: var(--primary-hover);
  color: var(--text-on-primary);
}

/* ========== 文档表格 ========== */
.table-wrap {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 0 20px 16px;
}
.doc-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; }
.doc-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--background-deep);
  color: var(--foreground-regular);
  font-weight: 600;
  padding: 10px 12px;
  text-align: left;
  font-size: 12px;
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
.doc-table tbody td {
  padding: 11px 12px;
  border-bottom: 1px solid var(--border-light);
  color: var(--foreground);
  vertical-align: middle;
}
.doc-table tbody tr:hover { background: var(--bg-secondary); }
.doc-name {
  max-width: 300px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}
.col-type { width: 70px; }
.col-size { width: 90px; }
.col-status { width: 92px; }
.col-chunk { width: 62px; }
.col-time { width: 160px; }
.col-op { width: 130px; }
.time-cell { color: var(--foreground-muted); font-size: 12px; white-space: nowrap; }

.file-type {
  display: inline-block;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--background-deep);
  color: var(--foreground-regular);
  font-size: 11px;
  font-weight: 500;
}

.status-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: var(--radius-sm);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.status-tag.success { background: var(--success-bg); color: var(--success); }
.status-tag.pending { background: var(--warning-bg); color: var(--warning); }
.status-tag.failed { background: var(--danger-bg); color: var(--danger); }

.op-cell { white-space: nowrap; }
.link-btn {
  border: none;
  background: transparent;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
  padding: 2px 5px;
  border-radius: var(--radius-sm);
  transition: background 0.2s ease;
}
.link-btn:hover { background: var(--primary-bg); }
.link-btn.danger { color: var(--danger); }
.link-btn.danger:hover { background: var(--danger-bg); }

.empty-cell {
  text-align: center;
  color: var(--foreground-muted);
  padding: 48px 0 !important;
  font-size: 13px;
}

.hidden-file { display: none; }

/* ========== 知识图谱 ========== */
.graph-body {
  flex: 1;
  min-height: 0;
  position: relative;
  padding: 0 20px 16px;
}
.graph-canvas {
  width: 100%;
  height: 100%;
  min-height: 380px;
  border-radius: var(--radius-lg);
  background: var(--background);
  border: 1px solid var(--border-light);
}
.graph-loading {
  position: absolute;
  top: 12px;
  left: 50%;
  transform: translateX(-50%);
  font-size: 12px;
  color: var(--foreground-muted);
  background: var(--topbar-bg);
  padding: 4px 12px;
  border-radius: 20px;
}
.graph-empty {
  position: absolute;
  inset: 0 20px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  text-align: center;
  border: 1px dashed var(--border);
  border-radius: var(--radius-lg);
  color: var(--foreground-muted);
  font-size: 13px;
}
.graph-empty p { margin: 0; }
.graph-empty-icon { font-size: 36px; color: var(--foreground-placeholder); }
.graph-empty-hint { font-size: 12px; color: var(--foreground-placeholder); }

.node-info {
  position: absolute;
  top: 12px;
  right: 32px;
  width: 240px;
  max-height: calc(100% - 60px);
  overflow-y: auto;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
  font-size: 12px;
  z-index: 2;
}
.node-info-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  font-weight: 600;
  color: var(--foreground);
  border-bottom: 1px solid var(--border-light);
  background: var(--background-deep);
}
.node-info-row {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-bottom: 1px solid var(--border-light);
}
.node-info-row:last-child { border-bottom: none; }
.node-info-row label { color: var(--foreground-muted); flex-shrink: 0; }
.node-info-row span {
  color: var(--foreground);
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.graph-hint {
  position: absolute;
  right: 32px;
  bottom: 26px;
  font-size: 11px;
  color: var(--foreground-placeholder);
  pointer-events: none;
}

.node-info-row-wrap { flex-direction: column; align-items: flex-start; gap: 6px; }
.node-neighbors { display: flex; flex-wrap: wrap; gap: 4px; width: 100%; }
.neighbor-chip {
  max-width: 100%;
  padding: 2px 8px;
  border: 1px solid var(--border-light);
  border-radius: 999px;
  background: var(--background-deep);
  color: var(--foreground-regular);
  font-size: 11px;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: all 0.2s ease;
}
.neighbor-chip:hover { border-color: var(--primary); color: var(--primary); }

/* ========== 语义检索测试 ========== */
.search-panel { padding: 0 20px 16px; gap: 10px; }
.search-bar { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }
.search-input-wrap {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 38px;
  padding: 0 12px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-lg);
  background: var(--card);
  transition: all 0.2s ease;
}
.search-input-wrap:focus-within {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 18%);
}
.search-icon { font-size: 15px; color: var(--foreground-placeholder); }
.search-input {
  flex: 1;
  min-width: 0;
  height: 100%;
  border: none;
  outline: none;
  background: transparent;
  font-size: 13px;
  color: var(--foreground);
}
.search-input::placeholder { color: var(--foreground-placeholder); }
.search-clear {
  border: none;
  background: transparent;
  color: var(--foreground-placeholder);
  font-size: 18px;
  line-height: 1;
  padding: 0 2px;
  cursor: pointer;
}
.search-clear:hover { color: var(--foreground); }
.search-hint-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: var(--foreground-muted);
  flex-shrink: 0;
}
.search-embedding { color: var(--foreground-placeholder); }
.search-state {
  flex: 1;
  min-height: 220px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 30px;
  text-align: center;
  border: 1px dashed var(--border);
  border-radius: var(--radius-lg);
  color: var(--foreground-muted);
  font-size: 13px;
}
.search-state p { margin: 0; }
.search-state-icon { font-size: 34px; color: var(--foreground-placeholder); }
.search-state-error { color: var(--danger); }
.search-state-sub { font-size: 12px; color: var(--foreground-placeholder); }
.search-examples { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 4px; }
.example-chip {
  padding: 5px 12px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--card);
  color: var(--foreground-regular);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s ease;
}
.example-chip:hover { border-color: var(--primary); color: var(--primary); background: var(--primary-bg); }
.search-results {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  list-style: none;
  margin: 0;
  padding: 0 2px 4px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.search-result {
  padding: 12px 14px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--card);
  cursor: pointer;
  transition: all 0.18s ease;
}
.search-result:hover { border-color: hsl(var(--primary-h), var(--primary-s), 70%); background: var(--bg-secondary); }
.search-result.active {
  border-color: var(--primary);
  background: var(--primary-bg);
  box-shadow: 0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 15%);
}
.result-head { display: flex; align-items: center; gap: 8px; }
.result-rank {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--background-deep);
  color: var(--foreground-regular);
  font-size: 11px;
  font-weight: 700;
}
.search-result.active .result-rank { background: var(--primary); color: var(--text-on-primary); }
.result-file {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--foreground);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.result-score { display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0; font-size: 11px; color: var(--foreground-muted); }
.score-bar { width: 54px; height: 5px; border-radius: 3px; background: var(--background-deep); overflow: hidden; }
.score-bar i {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: linear-gradient(90deg, var(--primary), hsl(var(--primary-h), var(--primary-s), 55%));
}
.result-text {
  margin: 8px 0 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--foreground-regular);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.search-result.active .result-text { display: block; -webkit-line-clamp: unset; }
.result-meta { margin-top: 8px; font-size: 11px; color: var(--foreground-placeholder); }

@keyframes kb-spin { to { transform: rotate(360deg); } }
.spin { animation: kb-spin 0.9s linear infinite; }

/* ========== 未选择知识库 ========== */
.kb-welcome {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  text-align: center;
  padding: 40px;
}
.kb-welcome-icon { font-size: 46px; color: var(--foreground-placeholder); }
.kb-welcome-title { margin: 4px 0 0; font-size: 16px; font-weight: 600; color: var(--foreground); }
.kb-welcome-hint { margin: 0 0 8px; font-size: 13px; color: var(--foreground-muted); }

/* ========== 弹窗 ========== */
.dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
  backdrop-filter: blur(2px);
}
.dialog-box {
  width: 460px;
  max-width: 92vw;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-float);
  overflow: hidden;
}
.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 20px;
  border-bottom: 1px solid var(--border-light);
}
.dialog-header h3 { margin: 0; font-size: 16px; font-weight: 600; color: var(--foreground); }
.dialog-close {
  border: none;
  background: none;
  color: var(--foreground-placeholder);
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
  padding: 0;
}
.dialog-close:hover { color: var(--foreground); }
.dialog-body { padding: 16px 20px; display: flex; flex-direction: column; gap: 12px; }
.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 10px 20px 16px;
  border-top: 1px solid var(--border-light);
}
.form-item { display: flex; flex-direction: column; gap: 4px; }
.form-item label { font-size: 13px; color: var(--foreground-regular); font-weight: 500; }
.form-item .required { color: var(--danger); }
.form-item input {
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md);
  font-size: 13px;
  color: var(--foreground);
  outline: none;
  transition: all 0.2s ease;
}
.form-item input:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 20%);
}

@media (max-width: 1024px) {
  .kb-panel { width: 220px; }
}
@media (max-width: 768px) {
  .knowledge-page { flex-direction: column; height: auto; min-height: 0; }
  .kb-panel { width: 100%; max-height: 220px; }
  .kb-main { min-height: 480px; }
  .kb-toolbar { flex-direction: column; align-items: flex-start; }
  .graph-canvas { min-height: 300px; }
  .kb-stats { padding: 0 12px 10px; }
  .kb-stat { min-width: calc(50% - 5px); }
  .kb-tabs { padding: 0 12px; }
  .search-bar { flex-wrap: wrap; }
  .search-input-wrap { flex: 1 1 100%; }
  .search-hint-bar { flex-direction: column; align-items: flex-start; }
  .graph-controls { padding: 0 12px 8px; }
  .graph-search { width: 100%; }
  .graph-categories { padding: 0 12px 8px; }
  .graph-body { padding: 0 12px 12px; }
}
</style>
