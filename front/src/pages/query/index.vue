<template>
  <div class="query-page">
    <!-- 选项卡 -->
    <div class="tab-row">
      <button v-for="tab in tabs" :key="tab.key" :class="{ active: activeTab === tab.key }" @click="switchTab(tab.key)">
        {{ tab.label }}
      </button>
    </div>

    <!-- 人员列表 -->
    <div v-if="activeTab === 'personnel'" class="tab-content">
      <div class="toolbar">
        <div class="search-bar">
          <select v-model="searchType" class="search-type">
            <option value="user_id">按ID</option>
            <option value="real_name">按姓名</option>
          </select>
          <input
            type="text"
            v-model="searchKeyword"
            placeholder="请输入搜索关键词"
            @keyup.enter="searchPersonnel"
            class="search-input"
          />
          <button class="btn btn-search" @click="searchPersonnel">搜索</button>
          <button class="btn btn-cancel" @click="resetSearch">重置</button>
          <button class="btn btn-export" @click="exportPersonnel">导出Excel</button>
        </div>
      </div>
      <div class="table-wrapper">
        <!-- 第 3 周 4.12：原生表格改为 Element Plus el-table，统一加载态/空态与主题风格 -->
        <el-table :data="pagedPersonnel" v-loading="loading.personnel" empty-text="暂无人员数据" style="width: 100%">
          <el-table-column prop="user_id" label="ID" min-width="70" />
          <el-table-column prop="username" label="用户名" min-width="110" />
          <el-table-column prop="real_name" label="姓名" min-width="100" />
          <el-table-column prop="phone" label="手机号" min-width="130" />
          <el-table-column prop="department" label="所属部门" min-width="120" />
          <el-table-column prop="position" label="职位" min-width="100" />
          <el-table-column label="账号状态" min-width="100">
            <template #default="{ row }">
              <span class="status-tag" :class="row.status === 1 ? '启用' : '禁用'">{{ row.status === 1 ? '启用' : '禁用' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 仓库列表 -->
    <div v-if="activeTab === 'warehouse'" class="tab-content">
      <div class="toolbar">
        <div class="search-bar">
          <select v-model="warehouseSearchType" class="search-type">
            <option value="warehouse_id">按ID</option>
            <option value="warehouse_name">按名称</option>
          </select>
          <input
            type="text"
            v-model="warehouseSearchKeyword"
            placeholder="请输入搜索关键词"
            @keyup.enter="searchWarehouse"
            class="search-input"
          />
          <button class="btn btn-search" @click="searchWarehouse">搜索</button>
          <button class="btn btn-cancel" @click="resetWarehouseSearch">重置</button>
          <button class="btn btn-export" @click="exportWarehouse">导出Excel</button>
        </div>
      </div>
      <div class="table-wrapper">
        <el-table :data="pagedWarehouses" v-loading="loading.warehouse" empty-text="暂无仓库数据" style="width: 100%">
          <el-table-column prop="warehouse_id" label="ID" min-width="70" />
          <el-table-column prop="warehouse_name" label="仓库名称" min-width="140" />
          <el-table-column prop="warehouse_type" label="仓库类型" min-width="110" />
          <el-table-column prop="location" label="地址" min-width="180" />
          <el-table-column prop="warehouse_size" label="仓库尺寸" min-width="110" />
          <el-table-column label="可用库位数" min-width="120">
            <template #default="{ row }">{{ row.available_slots }} / {{ row.total_slots }}</template>
          </el-table-column>
          <el-table-column label="状态" min-width="90">
            <template #default="{ row }">
              <span class="status-tag" :class="row.status === '启用' ? '启用' : '禁用'">{{ row.status === '启用' ? '启用' : '停用' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="100">
            <template #default="{ row }">
              <button class="btn-action view" @click="openViewDialog(row)">查看</button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 货物列表 -->
    <div v-if="activeTab === 'goods'" class="tab-content">
      <div class="toolbar">
        <div class="search-bar">
          <select v-model="goodsSearchType" class="search-type">
            <option value="goods_code">按货物编码</option>
            <option value="goods_name">按货物名称</option>
          </select>
          <input
            type="text"
            v-model="goodsSearchKeyword"
            placeholder="请输入搜索关键词"
            @keyup.enter="searchGoods"
            class="search-input"
          />
          <button class="btn btn-search" @click="searchGoods">搜索</button>
          <button class="btn btn-cancel" @click="resetGoodsSearch">重置</button>
          <button class="btn btn-export" @click="exportGoods">导出Excel</button>
        </div>
      </div>
      <div class="table-wrapper">
        <el-table :data="pagedGoods" v-loading="loading.goods" empty-text="暂无货物数据" style="width: 100%">
          <el-table-column prop="goods_id" label="货物ID" min-width="90" />
          <el-table-column prop="goods_code" label="货物编码" min-width="120" />
          <el-table-column prop="category" label="种类" min-width="100" />
          <el-table-column prop="goods_name" label="名称" min-width="150" />
          <el-table-column prop="storage_condition" label="储存条件" min-width="120" />
          <el-table-column prop="quantity" label="数量" min-width="80" />
          <el-table-column prop="unit" label="单位" min-width="70" />
        </el-table>
      </div>
    </div>

    <!-- 批次列表 -->
    <div v-if="activeTab === 'batch'" class="tab-content">
      <div class="toolbar">
        <div class="search-bar">
          <input
            type="text"
            v-model="batchSearchKeyword"
            placeholder="请输入批次号"
            @keyup.enter="searchBatch"
            class="search-input"
          />
          <button class="btn btn-search" @click="searchBatch">搜索</button>
          <button class="btn btn-cancel" @click="resetBatchSearch">重置</button>
          <button class="btn btn-export" @click="exportBatch">导出Excel</button>
        </div>
      </div>
      <div class="table-wrapper">
        <el-table :data="pagedBatches" v-loading="loading.batch" empty-text="暂无批次数据" style="width: 100%">
          <el-table-column prop="batch_id" label="批次号" min-width="140" />
          <el-table-column label="货物名称" min-width="140">
            <template #default="{ row }">{{ getBatchGoodsName(row.goods_id) }}</template>
          </el-table-column>
          <el-table-column prop="expiry_date" label="保质期至" min-width="120" />
          <el-table-column prop="remaining_quantity" label="数量" min-width="80" />
          <el-table-column label="状态" min-width="90">
            <template #default="{ row }">
              <span class="status-tag" :class="getBatchStatusClass(row.batch_status)">{{ row.batch_status }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 库存明细 -->
    <div v-if="activeTab === 'inventory'" class="tab-content">
      <div class="toolbar">
        <div class="search-bar">
          <div class="search-item">
            <label>批次号</label>
            <input
              type="text"
              v-model="inventorySearch.batchId"
              placeholder="请输入批次号"
              @keyup.enter="searchInventory"
              class="search-input"
            />
          </div>
          <button class="btn btn-search" @click="searchInventory">搜索</button>
          <button class="btn btn-cancel" @click="resetInventorySearch">重置</button>
          <button class="btn btn-export" @click="exportInventory">导出Excel</button>
        </div>
      </div>
      <div class="table-wrapper">
        <el-table :data="pagedInventory" v-loading="loading.inventory" empty-text="暂无库存数据" style="width: 100%">
          <el-table-column prop="inventory_id" label="ID" min-width="80" />
          <el-table-column label="货物名称" min-width="130">
            <template #default="{ row }">{{ row.goods_name || '-' }}</template>
          </el-table-column>
          <el-table-column prop="batch_id" label="批次号" min-width="120" />
          <el-table-column label="存储位置" min-width="120">
            <template #default="{ row }">{{ row.location_name || '-' }}</template>
          </el-table-column>
          <el-table-column prop="quantity" label="当前数量" min-width="90" />
          <el-table-column prop="locked_quantity" label="锁定数量" min-width="90" />
          <el-table-column label="库存状态" min-width="100">
            <template #default="{ row }">
              <span class="status-tag" :class="invStatusClass(row.inventory_status)">{{ row.inventory_status }}</span>
            </template>
          </el-table-column>
          <el-table-column label="单位" min-width="70">
            <template #default="{ row }">{{ row.unit || '-' }}</template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 操作日志 -->
    <div v-if="activeTab === 'log'" class="tab-content">
      <div class="toolbar">
        <div class="search-bar">
          <div class="search-item">
            <label>操作日期</label>
            <input type="date" v-model="logSearch.date" class="search-input" placeholder="选择日期" />
          </div>
          <div class="search-item">
            <label>操作类型</label>
            <select v-model="logSearch.operationType">
              <option value="">全部</option>
              <option v-for="t in logOperationTypes" :key="t" :value="t">{{ t }}</option>
            </select>
          </div>
          <button class="btn btn-search" @click="searchLogs">搜索</button>
          <button class="btn btn-cancel" @click="resetLogSearch">重置</button>
          <button class="btn btn-export" @click="exportLogs">导出Excel</button>
        </div>
      </div>
      <div class="table-wrapper">
        <el-table :data="pagedLogs" v-loading="loading.log" empty-text="暂无操作日志" style="width: 100%">
          <el-table-column prop="operation_time" label="时间（操作时间）" min-width="160" />
          <el-table-column label="操作人名称" min-width="110">
            <template #default="{ row }">{{ getOperatorName(row.operator_id) }}</template>
          </el-table-column>
          <el-table-column prop="operation_type" label="操作类型" min-width="110" />
          <el-table-column label="操作内容" min-width="200">
            <template #default="{ row }">{{ trimOperationContent(row.operation_content) }}</template>
          </el-table-column>
          <el-table-column label="操作结果" min-width="240">
            <template #default="{ row }">
              <span>{{ trimOperationContent(row.operation_result) }}</span>
              <a v-if="hasDetailInLog(row)" class="detail-link" @click="openDetailFromLog(row)">详情</a>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 其他选项卡（通用表格） -->
    <div v-if="activeTab !== 'personnel' && activeTab !== 'warehouse' && activeTab !== 'goods' && activeTab !== 'batch' && activeTab !== 'inventory' && activeTab !== 'log'" class="table-wrapper" v-show="false">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="col in currentColumns" :key="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="currentData.length === 0">
            <td :colspan="currentColumns.length" class="empty-cell">暂无数据</td>
          </tr>
          <tr v-for="(row, i) in currentData" :key="i">
            <td v-for="col in currentColumns" :key="col">{{ row[col] || '-' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 分页 -->
    <div class="pagination-row" v-if="activeTab === 'personnel'">
      <span class="total-info">共 {{ personnelList.length }} 条</span>
      <div class="pagination-controls">
        <button :disabled="page.personnel <= 1" @click="page.personnel = 1">首页</button>
        <button :disabled="page.personnel <= 1" @click="page.personnel--">上一页</button>
        <template v-for="p in getPageNumbers(personnelTotalPages, page.personnel)" :key="p">
          <span v-if="p === '...'" class="page-ellipsis">...</span>
          <button v-else :class="{ active: page.personnel === p }" @click="page.personnel = p">{{ p }}</button>
        </template>
        <button :disabled="page.personnel >= personnelTotalPages" @click="page.personnel++">下一页</button>
        <button :disabled="page.personnel >= personnelTotalPages" @click="page.personnel = personnelTotalPages">末页</button>
      </div>
    </div>

    <div class="pagination-row" v-if="activeTab === 'warehouse'">
      <span class="total-info">共 {{ warehouseList.length }} 条</span>
      <div class="pagination-controls">
        <button :disabled="page.warehouse <= 1" @click="page.warehouse = 1">首页</button>
        <button :disabled="page.warehouse <= 1" @click="page.warehouse--">上一页</button>
        <template v-for="p in getPageNumbers(warehouseTotalPages, page.warehouse)" :key="p">
          <span v-if="p === '...'" class="page-ellipsis">...</span>
          <button v-else :class="{ active: page.warehouse === p }" @click="page.warehouse = p">{{ p }}</button>
        </template>
        <button :disabled="page.warehouse >= warehouseTotalPages" @click="page.warehouse++">下一页</button>
        <button :disabled="page.warehouse >= warehouseTotalPages" @click="page.warehouse = warehouseTotalPages">末页</button>
      </div>
    </div>

    <div class="pagination-row" v-if="activeTab === 'goods'">
      <span class="total-info">共 {{ goodsList.length }} 条</span>
      <div class="pagination-controls">
        <button :disabled="page.goods <= 1" @click="page.goods = 1">首页</button>
        <button :disabled="page.goods <= 1" @click="page.goods--">上一页</button>
        <template v-for="p in getPageNumbers(goodsTotalPages, page.goods)" :key="p">
          <span v-if="p === '...'" class="page-ellipsis">...</span>
          <button v-else :class="{ active: page.goods === p }" @click="page.goods = p">{{ p }}</button>
        </template>
        <button :disabled="page.goods >= goodsTotalPages" @click="page.goods++">下一页</button>
        <button :disabled="page.goods >= goodsTotalPages" @click="page.goods = goodsTotalPages">末页</button>
      </div>
    </div>

    <div class="pagination-row" v-if="activeTab === 'batch'">
      <span class="total-info">共 {{ batchList.length }} 条</span>
      <div class="pagination-controls">
        <button :disabled="page.batch <= 1" @click="page.batch = 1">首页</button>
        <button :disabled="page.batch <= 1" @click="page.batch--">上一页</button>
        <template v-for="p in getPageNumbers(batchTotalPages, page.batch)" :key="p">
          <span v-if="p === '...'" class="page-ellipsis">...</span>
          <button v-else :class="{ active: page.batch === p }" @click="page.batch = p">{{ p }}</button>
        </template>
        <button :disabled="page.batch >= batchTotalPages" @click="page.batch++">下一页</button>
        <button :disabled="page.batch >= batchTotalPages" @click="page.batch = batchTotalPages">末页</button>
      </div>
    </div>

    <div class="pagination-row" v-if="activeTab === 'inventory'">
      <span class="total-info">共 {{ inventoryTableData.length }} 条</span>
      <div class="pagination-controls">
        <button :disabled="page.inventory <= 1" @click="page.inventory = 1">首页</button>
        <button :disabled="page.inventory <= 1" @click="page.inventory--">上一页</button>
        <template v-for="p in getPageNumbers(inventoryTotalPages, page.inventory)" :key="p">
          <span v-if="p === '...'" class="page-ellipsis">...</span>
          <button v-else :class="{ active: page.inventory === p }" @click="page.inventory = p">{{ p }}</button>
        </template>
        <button :disabled="page.inventory >= inventoryTotalPages" @click="page.inventory++">下一页</button>
        <button :disabled="page.inventory >= inventoryTotalPages" @click="page.inventory = inventoryTotalPages">末页</button>
      </div>
    </div>

    <div class="pagination-row" v-if="activeTab === 'log'">
      <span class="total-info">共 {{ logData.length }} 条</span>
      <div class="pagination-controls">
        <button :disabled="page.log <= 1" @click="page.log = 1">首页</button>
        <button :disabled="page.log <= 1" @click="page.log--">上一页</button>
        <template v-for="p in getPageNumbers(logTotalPages, page.log)" :key="p">
          <span v-if="p === '...'" class="page-ellipsis">...</span>
          <button v-else :class="{ active: page.log === p }" @click="page.log = p">{{ p }}</button>
        </template>
        <button :disabled="page.log >= logTotalPages" @click="page.log++">下一页</button>
        <button :disabled="page.log >= logTotalPages" @click="page.log = logTotalPages">末页</button>
      </div>
    </div>

    <!-- 盘点详情弹窗 -->
    <div class="dialog-overlay" v-if="detailDialog.visible" @click.self="detailDialog.visible = false">
      <div class="dialog-box" style="width:700px;">
        <div class="dialog-header">
          <h3>盘点详情</h3>
          <button class="dialog-close" @click="detailDialog.visible = false">&times;</button>
        </div>
        <div class="dialog-body" style="max-height:500px;overflow-y:auto;">
          <div v-if="detailDialog.surplus.length > 0" style="margin-bottom:16px;">
            <h4 style="margin:0 0 8px 0;color:var(--warning);">盘盈明细（{{ detailDialog.surplus.length }}项）</h4>
            <table class="data-table">
              <thead>
                <tr>
                  <th>序号</th>
                  <th>批次号</th>
                  <th>库位ID</th>
                  <th>差异数量</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, idx) in detailDialog.surplus" :key="'s'+idx">
                  <td>{{ idx + 1 }}</td>
                  <td>{{ item.batchId }}</td>
                  <td>LOC-{{ item.locationId }}</td>
                  <td style="color:var(--warning);font-weight:600;">+{{ item.diff }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="detailDialog.shortage.length > 0">
            <h4 style="margin:0 0 8px 0;color:var(--danger);">盘亏明细（{{ detailDialog.shortage.length }}项）</h4>
            <table class="data-table">
              <thead>
                <tr>
                  <th>序号</th>
                  <th>批次号</th>
                  <th>库位ID</th>
                  <th>差异数量</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, idx) in detailDialog.shortage" :key="'h'+idx">
                  <td>{{ idx + 1 }}</td>
                  <td>{{ item.batchId }}</td>
                  <td>LOC-{{ item.locationId }}</td>
                  <td style="color:var(--danger);font-weight:600;">{{ item.diff }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="detailDialog.surplus.length === 0 && detailDialog.shortage.length === 0" style="text-align:center;color:var(--foreground-muted);padding:20px;">
            暂无详情数据
          </div>
        </div>
      </div>
    </div>

    <!-- 仓库查看弹窗（可视化） -->
    <div class="dialog-overlay" v-if="viewDialog.visible" @click.self="viewDialog.visible = false">
      <div class="dialog-box view-dialog-box">
        <div class="dialog-header">
          <h3>{{ viewDialog.warehouse.warehouse_name }} - 库区库位可视化</h3>
          <button class="dialog-close" @click="viewDialog.visible = false">&times;</button>
        </div>
        <div class="view-dialog-body">
          <div class="zone-sidebar">
            <div class="zone-sidebar-title">库区列表</div>
            <div
              v-for="zone in viewDialog.zones"
              :key="zone.zone_id"
              class="zone-item"
              :class="{ active: viewDialog.selectedZoneId === zone.zone_id }"
              @click="selectZone(zone)"
            >
              <span class="zone-dot" :class="zone.available_slots > 0 ? 'dot-green' : 'dot-red'"></span>
              <span class="zone-name">{{ zone.zone_name }}</span>
              <span class="zone-available">可用: {{ zone.available_slots }}/{{ zone.total_slots }}</span>
            </div>
            <div v-if="viewDialog.zones.length === 0" class="zone-empty">暂无库区数据</div>
          </div>
          <div class="location-main">
            <div class="location-main-title" v-if="viewDialog.selectedZone">
              {{ viewDialog.selectedZone.zone_name }} - 库位一览
            </div>
            <div class="location-grid" v-if="viewDialog.selectedZone">
              <div
                v-for="loc in viewDialog.locations"
                :key="loc.location_id"
                class="location-card"
                :class="loc.is_occupied === 1 ? 'loc-occupied' : (loc.lock_status === '锁定' ? 'loc-locked' : 'loc-free')"
                @mouseenter="onLocMouseEnter($event, loc)"
                @mouseleave="onLocMouseLeave"
              >
                <span class="loc-name">{{ loc.location_name }}</span>
              </div>
              <div v-if="viewDialog.locations.length === 0" class="zone-empty">暂无库位数据</div>
            </div>
            <!-- 悬浮提示框（fixed定位，不受overflow裁剪） -->
            <div
              class="loc-tooltip-fixed"
              v-if="tooltipVisible"
              :style="{ left: tooltipStyle.left + 'px', top: tooltipStyle.top + 'px' }"
            >
              <div class="tooltip-row"><span class="tooltip-label">批次：</span>{{ tooltipData.batchId || '-' }}</div>
              <div class="tooltip-row"><span class="tooltip-label">货物：</span>{{ tooltipData.goodsName || '-' }}</div>
              <div class="tooltip-row"><span class="tooltip-label">到期：</span>{{ tooltipData.expiryDate || '-' }}</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import request from '@/utils/request.js'
import { ElTable, ElTableColumn, ElLoading } from 'element-plus'

export default {
  name: 'QueryPage',
  // 第 3 周 4.12：本地注册 el-table 组件与 v-loading 指令（项目未做 Element Plus 全局注册）
  components: { ElTable, ElTableColumn },
  directives: { loading: ElLoading.directive },
  data() {
    return {
      activeTab: 'personnel',
      pageSize: 10,
      page: { personnel: 1, warehouse: 1, goods: 1, batch: 1, inventory: 1, log: 1 },
      // 各 Tab 表格加载状态，供 el-table 的 v-loading 使用
      loading: { personnel: false, warehouse: false, goods: false, batch: false, inventory: false, log: false },
      tabs: [
        { key: 'personnel', label: '人员列表' },
        { key: 'warehouse', label: '仓库列表' },
        { key: 'goods', label: '货物列表' },
        { key: 'inventory', label: '库存明细' },
        { key: 'batch', label: '批次列表' },
        { key: 'log', label: '操作日志' },
      ],
      allPersonnel: [],
      personnelList: [],
      searchType: 'user_id',
      searchKeyword: '',
      allWarehouses: [],
      warehouseList: [],
      warehouseSearchType: 'warehouse_id',
      warehouseSearchKeyword: '',
      allGoods: [],
      goodsList: [],
      goodsSearchType: 'goods_code',
      goodsSearchKeyword: '',
      allBatches: [],
      batchList: [],
      batchSearchKeyword: '',
      batchGoodsMap: {},
      viewDialog: {
        visible: false,
        warehouse: {},
        zones: [],
        selectedZoneId: null,
        selectedZone: null,
        locations: [],
        locationInfoMap: {}
      },
      tooltipVisible: false,
      tooltipStyle: { left: 0, top: 0 },
      tooltipData: { batchId: '', goodsName: '', expiryDate: '' },
      inventorySearch: {
        batchId: '',
      },
      inventoryTableData: [],
      inventoryTotal: 0,
      logData: [],
      logSearch: {
        date: '',
        operationType: ''
      },
      logOperationTypes: [],
      operatorNameMap: {},
      detailDialog: {
        visible: false,
        surplus: [],
        shortage: []
      }
    }
  },
  computed: {
    currentColumns() {
      if (this.currentData.length === 0) return []
      return Object.keys(this.currentData[0])
    },
    currentData() { return [] },

    // --- 分页计算 ---
    pagedPersonnel() {
      const start = (this.page.personnel - 1) * this.pageSize
      return this.personnelList.slice(start, start + this.pageSize)
    },
    personnelTotalPages() { return Math.ceil(this.personnelList.length / this.pageSize) || 1 },

    pagedWarehouses() {
      const start = (this.page.warehouse - 1) * this.pageSize
      return this.warehouseList.slice(start, start + this.pageSize)
    },
    warehouseTotalPages() { return Math.ceil(this.warehouseList.length / this.pageSize) || 1 },

    pagedGoods() {
      const start = (this.page.goods - 1) * this.pageSize
      return this.goodsList.slice(start, start + this.pageSize)
    },
    goodsTotalPages() { return Math.ceil(this.goodsList.length / this.pageSize) || 1 },

    pagedBatches() {
      const start = (this.page.batch - 1) * this.pageSize
      return this.batchList.slice(start, start + this.pageSize)
    },
    batchTotalPages() { return Math.ceil(this.batchList.length / this.pageSize) || 1 },

    pagedInventory() {
      const start = (this.page.inventory - 1) * this.pageSize
      return this.inventoryTableData.slice(start, start + this.pageSize)
    },
    inventoryTotalPages() { return Math.ceil(this.inventoryTableData.length / this.pageSize) || 1 },

    pagedLogs() {
      const start = (this.page.log - 1) * this.pageSize
      return this.logData.slice(start, start + this.pageSize)
    },
    logTotalPages() { return Math.ceil(this.logData.length / this.pageSize) || 1 },
  },
  watch: {
    '$route.query.tab'(val) {
      if (val && ['personnel', 'warehouse', 'goods', 'inventory', 'batch', 'log'].includes(val)) {
        this.activeTab = val
      }
    }
  },
  mounted() {
    const tab = this.$route.query.tab
    if (tab && ['personnel', 'warehouse', 'goods', 'inventory', 'batch', 'log'].includes(tab)) {
      this.activeTab = tab
    }
    this.fetchPersonnel()
    this.fetchWarehouses()
    this.fetchGoods()
    this.fetchBatches()
  },
  methods: {
    // --- 分页按钮生成 ---
    getPageNumbers(totalPages, current) {
      const pages = []
      if (totalPages <= 7) {
        for (let i = 1; i <= totalPages; i++) pages.push(i)
      } else {
        pages.push(1)
        if (current > 3) pages.push('...')
        const start = Math.max(2, current - 1)
        const end = Math.min(totalPages - 1, current + 1)
        for (let i = start; i <= end; i++) pages.push(i)
        if (current < totalPages - 2) pages.push('...')
        pages.push(totalPages)
      }
      return pages
    },

    switchTab(key) {
      this.activeTab = key
      this.$router.replace({ query: { tab: key } })
      this.page[key] = 1  // 切换标签重置页码
      if (key === 'personnel' && this.personnelList.length === 0) {
        this.fetchPersonnel()
      } else if (key === 'warehouse' && this.warehouseList.length === 0) {
        this.fetchWarehouses()
      } else if (key === 'goods' && this.goodsList.length === 0) {
        this.fetchGoods()
      } else if (key === 'batch' && this.batchList.length === 0) {
        this.fetchBatches()
      } else if (key === 'inventory' && this.inventoryTableData.length === 0) {
        this.loadInventoryData()
      } else if (key === 'log' && this.logData.length === 0) {
        this.fetchLogs()
      }
    },
    async fetchPersonnel() {
      this.loading.personnel = true
      try {
        const res = await request.get('/user/personnel')
        if (res.code === 200) {
          this.allPersonnel = res.data || []
          this.personnelList = this.allPersonnel
          this.buildOperatorNameMap()
        }
      } catch (e) {
        // 静默失败，查看页不弹错误（登录失效由 request.js 统一提示并跳转）
      } finally {
        this.loading.personnel = false
      }
    },
    searchPersonnel() {
      this.page.personnel = 1
      const keyword = this.searchKeyword.trim()
      if (!keyword) {
        this.personnelList = this.allPersonnel
        return
      }
      if (this.searchType === 'user_id') {
        const id = parseInt(keyword)
        if (isNaN(id)) return
        this.personnelList = this.allPersonnel.filter(p => p.user_id === id)
      } else {
        this.personnelList = this.allPersonnel.filter(p =>
          p.real_name && p.real_name.includes(keyword)
        )
      }
    },
    resetSearch() {
      this.page.personnel = 1
      this.searchKeyword = ''
      this.personnelList = this.allPersonnel
    },
    async fetchWarehouses() {
      this.loading.warehouse = true
      try {
        const res = await request.get('/warehouse/list')
        if (res.code === 200) {
          this.allWarehouses = res.data || []
          this.warehouseList = this.allWarehouses
        }
      } catch (e) {
        // 静默失败
      } finally {
        this.loading.warehouse = false
      }
    },
    searchWarehouse() {
      this.page.warehouse = 1
      const keyword = this.warehouseSearchKeyword.trim()
      if (!keyword) {
        this.warehouseList = this.allWarehouses
        return
      }
      if (this.warehouseSearchType === 'warehouse_id') {
        const id = parseInt(keyword)
        if (isNaN(id)) return
        this.warehouseList = this.allWarehouses.filter(w => w.warehouse_id === id)
      } else {
        this.warehouseList = this.allWarehouses.filter(w =>
          w.warehouse_name && w.warehouse_name.includes(keyword)
        )
      }
    },
    resetWarehouseSearch() {
      this.page.warehouse = 1
      this.warehouseSearchKeyword = ''
      this.warehouseList = this.allWarehouses
    },
    async fetchGoods() {
      this.loading.goods = true
      try {
        const res = await request.get('/goods/list')
        if (res.code === 200) {
          this.allGoods = res.data || []
          this.goodsList = this.allGoods
        }
      } catch (e) {
        // 静默失败
      } finally {
        this.loading.goods = false
      }
    },
    searchGoods() {
      this.page.goods = 1
      const keyword = this.goodsSearchKeyword.trim()
      if (!keyword) {
        this.goodsList = this.allGoods
        return
      }
      if (this.goodsSearchType === 'goods_code') {
        this.goodsList = this.allGoods.filter(g =>
          g.goods_code && g.goods_code.includes(keyword)
        )
      } else {
        this.goodsList = this.allGoods.filter(g =>
          g.goods_name && g.goods_name.includes(keyword)
        )
      }
    },
    resetGoodsSearch() {
      this.page.goods = 1
      this.goodsSearchKeyword = ''
      this.goodsList = this.allGoods
    },
    async fetchBatches() {
      this.loading.batch = true
      try {
        const res = await request.get('/batch/list')
        if (res.code === 200) {
          this.allBatches = res.data || []
          this.batchList = this.allBatches
          await this.buildBatchGoodsMap()
        }
      } catch (e) {
        // 静默失败
      } finally {
        this.loading.batch = false
      }
    },
    async buildBatchGoodsMap() {
      try {
        const res = await request.get('/goods/list')
        if (res.code === 200) {
          const goodsList = res.data || []
          this.batchGoodsMap = {}
          goodsList.forEach(g => {
            this.batchGoodsMap[g.goods_id] = g.goods_name
          })
        }
      } catch (e) {
        // 静默失败
      }
    },
    getBatchGoodsName(goodsId) {
      return this.batchGoodsMap[goodsId] || '-'
    },
    getBatchStatusClass(status) {
      if (status === '正常') return 'status-normal'
      if (status === '待检') return 'status-pending'
      if (status === '锁定') return 'status-locked'
      if (status === '报废') return 'status-scrap'
      return ''
    },
    searchBatch() {
      this.page.batch = 1
      const keyword = this.batchSearchKeyword.trim()
      if (!keyword) {
        this.batchList = this.allBatches
        return
      }
      this.batchList = this.allBatches.filter(b =>
        b.batch_id && b.batch_id.includes(keyword)
      )
    },
    resetBatchSearch() {
      this.page.batch = 1
      this.batchSearchKeyword = ''
      this.batchList = this.allBatches
    },

    // --- 库存明细 ---
    async loadInventoryData() {
      this.loading.inventory = true
      try {
        const params = {}
        if (this.inventorySearch.batchId) { params.batchId = this.inventorySearch.batchId }
        const res = await request.get('/inventory/listWithDetails', params)
        if (res.code === 200) {
          this.inventoryTableData = res.data || []
          this.inventoryTotal = this.inventoryTableData.length
        }
      } catch (e) {
        this.inventoryTableData = []
        this.inventoryTotal = 0
      } finally {
        this.loading.inventory = false
      }
    },
    invStatusClass(status) {
      if (status === '正常') return 'status-normal'
      if (status === '待入库') return 'status-pending'
      if (status === '待出库') return 'status-locked'
      if (status === '待报废') return 'status-scrap'
      return ''
    },
    searchInventory() { this.page.inventory = 1; this.loadInventoryData() },
    resetInventorySearch() {
      this.page.inventory = 1
      this.inventorySearch = { batchId: '' }
      this.loadInventoryData()
    },

    // --- 操作日志 ---
    async fetchLogs(params = {}) {
      this.loading.log = true
      try {
        const res = await request.get('/operationLog/list', params)
        if (res.code === 200) {
          this.logData = res.data || []
          this.extractLogOperationTypes()
          this.buildOperatorNameMap()
        }
      } catch (e) {
        // 静默失败（登录失效由 request.js 统一提示并跳转）
      } finally {
        this.loading.log = false
      }
    },
    extractLogOperationTypes() {
      const types = new Set()
      this.logData.forEach(log => {
        if (log.operation_type) types.add(log.operation_type)
      })
      this.logOperationTypes = Array.from(types)
    },
    buildOperatorNameMap() {
      this.allPersonnel.forEach(p => {
        this.operatorNameMap[p.user_id] = p.real_name || p.username
      })
    },
    getOperatorName(operatorId) {
      return this.operatorNameMap[operatorId] || operatorId
    },
    searchLogs() {
      this.page.log = 1
      const params = {}
      if (this.logSearch.date) params.date = this.logSearch.date
      if (this.logSearch.operationType) params.operationType = this.logSearch.operationType
      this.fetchLogs(params)
    },
    resetLogSearch() {
      this.page.log = 1
      this.logSearch = { date: '', operationType: '' }
      this.fetchLogs()
    },
    // 去掉操作内容中 ||| 后面的JSON详情，仅显示简洁文本
    trimOperationContent(content) {
      if (!content) return '-'
      const idx = content.indexOf('|||')
      return idx >= 0 ? content.substring(0, idx) : content
    },
    // 兼容新旧数据：JSON详情可能在operation_content（新）或operation_result（旧）
    hasDetailInLog(log) {
      return (log.operation_content && log.operation_content.indexOf('|||{') >= 0)
          || (log.operation_result && log.operation_result.indexOf('|||{') >= 0)
    },
    openDetailFromLog(log) {
      // 优先从 operation_content 取（新格式），再从 operation_result 取（旧格式）
      let source = null
      if (log.operation_content && log.operation_content.indexOf('|||{') >= 0) {
        source = log.operation_content
      } else if (log.operation_result && log.operation_result.indexOf('|||{') >= 0) {
        source = log.operation_result
      }
      if (!source) return
      const idx = source.indexOf('|||{')
      try {
        let jsonStr = source.substring(idx + 3)
        jsonStr = jsonStr.replace(/"diff":\+(\d+)/g, '"diff":$1')
        const json = JSON.parse(jsonStr)
        this.detailDialog.surplus = json.surplus || []
        this.detailDialog.shortage = json.shortage || []
        this.detailDialog.visible = true
      } catch (e) {
        console.error('解析盘点详情失败:', e)
      }
    },

    exportPersonnel() { request.exportExcel('/user/excel', '人员列表.xlsx') },
    exportWarehouse() { request.exportExcel('/warehouse/excel', '仓库列表.xlsx') },
    exportGoods() { request.exportExcel('/goods/excel', '货物列表.xlsx') },
    exportInventory() { request.exportExcel('/inventory/excel', '库存明细.xlsx') },
    exportBatch() { request.exportExcel('/batch/excel', '批次列表.xlsx') },
    exportLogs() { request.exportExcel('/operationLog/excel', '操作日志.xlsx') },

    async openViewDialog(warehouse) {
      this.viewDialog.warehouse = warehouse
      this.viewDialog.selectedZoneId = null
      this.viewDialog.selectedZone = null
      this.viewDialog.locations = []
      this.viewDialog.visible = true

      try {
        const res = await request.get('/zone/list', { warehouseId: warehouse.warehouse_id })
        if (res.code === 200) {
          this.viewDialog.zones = res.data || []
        }
      } catch (e) {
        // 静默失败
      }
    },
    async selectZone(zone) {
      this.viewDialog.selectedZoneId = zone.zone_id
      this.viewDialog.selectedZone = zone
      this.viewDialog.locationInfoMap = {}
      this.tooltipVisible = false
      try {
        const locRes = await request.get('/location/list', { zoneId: zone.zone_id })
        if (locRes.code === 200) {
          this.viewDialog.locations = locRes.data || []
        }
      } catch (e) {
        // 静默失败
      }
      try {
        const [invRes, batchRes] = await Promise.all([
          request.get('/inventory/listWithDetails'),
          request.get('/batch/list')
        ])
        const invList = (invRes.code === 200 ? invRes.data : []) || []
        const batchList = (batchRes.code === 200 ? batchRes.data : []) || []
        const batchMap = {}
        batchList.forEach(b => { batchMap[b.batch_id] = b })
        invList.forEach(inv => {
          if (inv.location_id && inv.zone_id === zone.zone_id) {
            const batch = batchMap[inv.batch_id]
            this.viewDialog.locationInfoMap[inv.location_id] = {
              batchId: inv.batch_id,
              goodsName: inv.goods_name,
              expiryDate: batch ? (batch.expiry_date || '-') : '-'
            }
          }
        })
      } catch (e) {
        // 静默失败
      }
    },
    onLocMouseEnter(event, loc) {
      if (loc.is_occupied !== 1) return
      const rect = event.currentTarget.getBoundingClientRect()
      const info = this.viewDialog.locationInfoMap[loc.location_id] || {}
      this.tooltipData = {
        batchId: info.batchId || '-',
        goodsName: info.goodsName || '-',
        expiryDate: info.expiryDate || '-'
      }
      this.tooltipStyle = {
        left: rect.left + rect.width / 2,
        top: rect.top - 8
      }
      this.tooltipVisible = true
    },
    onLocMouseLeave() {
      this.tooltipVisible = false
    }
  }
}
</script>

<style scoped>
.query-page { display: flex; flex-direction: column; gap: 12px; }

.tab-content {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.search-bar {
  display: flex;
  align-items: center;
  gap: 8px;
}
.search-type {
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md);
  font-size: 13px;
  color: var(--foreground);
  background: var(--card);
  outline: none;
}
.search-input {
  height: 34px;
  width: 180px;
  padding: 0 10px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md);
  font-size: 13px;
  color: var(--foreground);
  outline: none;
  transition: border-color 0.2s;
}
.search-input:focus { border-color: var(--primary); }
.search-input::placeholder { color: var(--foreground-placeholder); }

/* 隐藏 date 输入框空值时的默认格式提示 */
input[type="date"]:invalid::-webkit-datetime-edit {
  color: transparent;
}
input[type="date"]:focus::-webkit-datetime-edit,
input[type="date"]:valid::-webkit-datetime-edit {
  color: var(--foreground);
}

.search-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.search-item label {
  font-size: 12px;
  color: var(--foreground-muted);
}
.search-item input,
.search-item select {
  height: 32px;
  padding: 0 8px;
  border: 1px solid var(--border-color-light);
  border-radius: 4px;
  font-size: 13px;
  color: var(--foreground);
  outline: none;
  background: var(--card);
  min-width: 120px;
}
.search-item input:focus,
.search-item select:focus { border-color: var(--primary-color); }
.search-item select:disabled {
  background: var(--page-bg);
  color: var(--foreground-placeholder);
  cursor: not-allowed;
}

.btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 16px;
  border: none;
  border-radius: 4px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}
.btn-search {
  background: #ecf5ff;
  color: #409eff;
}
.btn-search:hover { background: #d9ecff; }
.btn-cancel {
  background: var(--bg-secondary);
  color: var(--foreground-regular);
}
.btn-cancel:hover { background: var(--bg-secondary-hover); }
.btn-export {
  background: var(--warning-bg);
  color: var(--warning);
}
.btn-export:hover { background: var(--warning-bg); }

.detail-link {
  color: var(--primary);
  cursor: pointer;
  margin-left: 6px;
  font-size: 13px;
  text-decoration: none;
}
.detail-link:hover { color: var(--primary-hover); }

.tab-row {
  display: flex;
  gap: 4px;
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  padding: 4px;
  width: fit-content;
  flex-wrap: wrap;
  box-shadow: var(--shadow-sm);
}
.tab-row button {
  padding: 7px 20px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--foreground-regular);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}
.tab-row button:hover { color: var(--foreground); background: var(--border-light); }
.tab-row button.active {
  background: var(--primary);
  color: var(--text-on-primary);
  box-shadow: var(--shadow-sm);
}

.table-wrapper {
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  overflow: hidden;
  overflow-x: auto;
  box-shadow: var(--shadow-sm);
}
/* 第 3 周 4.12：el-table 主题变量对齐系统 CSS 变量，保证亮/暗色主题下与原有表格风格一致 */
.table-wrapper :deep(.el-table) {
  --el-table-bg-color: var(--card);
  --el-table-tr-bg-color: var(--card);
  --el-table-header-bg-color: var(--page-bg);
  --el-table-row-hover-bg-color: var(--page-bg);
  --el-table-border-color: var(--border-color-light);
  --el-table-text-color: var(--foreground-regular);
  --el-table-header-text-color: var(--foreground);
  background: var(--card);
  font-size: 13px;
}
.table-wrapper :deep(.el-table th.el-table__cell) {
  background: var(--page-bg);
}
.table-wrapper :deep(.el-table__empty-text) {
  color: var(--foreground-muted);
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table thead {
  background: var(--page-bg);
}
.data-table th {
  padding: 10px 14px;
  text-align: left;
  font-weight: 600;
  color: var(--foreground);
  border-bottom: 1px solid var(--border-color-light);
  white-space: nowrap;
}
.data-table td {
  padding: 10px 14px;
  border-bottom: 1px solid var(--border-color-light);
  color: var(--foreground-regular);
}
.data-table tbody tr:hover { background: var(--page-bg); }
.empty-cell { text-align: center; padding: 40px 0; color: var(--foreground-placeholder); }

.status-tag {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
}
.status-tag.启用, .status-tag.status-normal { background: var(--success-bg); color: var(--success); }
.status-tag.禁用, .status-tag.status-scrap { background: var(--danger-bg); color: var(--danger); }
.status-tag.status-pending { background: var(--warning-bg); color: var(--warning); }
.status-tag.status-locked { background: var(--primary-bg); color: var(--primary-color); }

.pagination-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--foreground-muted);
  padding: 10px 0 4px;
  flex-wrap: wrap;
  gap: 8px;
}

.total-info {
  white-space: nowrap;
}

.pagination-controls {
  display: flex;
  align-items: center;
  gap: 4px;
}

.pagination-controls button {
  min-width: 32px;
  height: 30px;
  padding: 0 8px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--card);
  color: var(--foreground-regular);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}

.pagination-controls button:hover:not(:disabled) {
  border-color: var(--primary-color, #409EFF);
  color: var(--primary-color, #409EFF);
}

.pagination-controls button.active {
  background: var(--primary-color, #409EFF);
  border-color: var(--primary-color, #409EFF);
  color: var(--text-on-primary);
}

.pagination-controls button:disabled {
  cursor: not-allowed;
  opacity: 0.4;
}

.page-ellipsis {
  width: 32px;
  text-align: center;
  color: var(--foreground-muted);
}

.btn-action {
  padding: 4px 10px;
  border: none;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}
.btn-action.view { background: var(--success-bg); color: var(--success); }
.btn-action.view:hover { background: var(--success-bg); }

/* 仓库查看弹窗 */
.dialog-overlay {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  background: var(--overlay-bg); z-index: 9999;
  display: flex; align-items: center; justify-content: center;
}
.dialog-box {
  background: var(--card);
  border: 1px solid var(--border-color-light);
  border-radius: 4px;
  width: 460px; max-width: 92vw;
}
.dialog-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 20px; border-bottom: 1px solid var(--border-color-light);
}
.dialog-header h3 { font-size: 15px; font-weight: 600; color: var(--foreground); margin: 0; }
.dialog-close {
  background: none; border: none; color: var(--foreground-placeholder);
  font-size: 20px; cursor: pointer; padding: 0; line-height: 1;
}
.dialog-close:hover { color: var(--foreground); }

.view-dialog-box { width: 900px; }
.view-dialog-body { display: flex; height: 460px; }
.zone-sidebar {
  width: 240px; min-width: 240px;
  border-right: 1px solid var(--border-color-light);
  overflow-y: auto;
  background: var(--bg-secondary);
}
.zone-sidebar-title {
  padding: 12px 14px;
  font-size: 13px; font-weight: 600; color: var(--foreground);
  border-bottom: 1px solid var(--border-color-light);
  background: var(--card);
  position: sticky; top: 0;
}
.zone-item {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 14px;
  cursor: pointer;
  border-bottom: 1px solid var(--bg-secondary);
  transition: background 0.15s;
}
.zone-item:hover { background: var(--primary-bg); }
.zone-item.active { background: var(--primary-bg-hover); }
.zone-dot {
  width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0;
}
.dot-green { background: var(--success); }
.dot-red { background: var(--danger); }
.zone-name {
  flex: 1; font-size: 13px; color: var(--foreground);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.zone-available { font-size: 11px; color: var(--foreground-muted); flex-shrink: 0; }
.zone-empty { padding: 20px; text-align: center; color: var(--foreground-placeholder); font-size: 13px; }

.location-main { flex: 1; display: flex; flex-direction: column; overflow-y: auto; }
.location-main-title {
  padding: 12px 16px;
  font-size: 13px; font-weight: 600; color: var(--foreground);
  border-bottom: 1px solid var(--border-color-light);
  background: var(--card);
  position: sticky; top: 0; z-index: 1;
}
.location-main-placeholder {
  flex: 1; display: flex; align-items: center; justify-content: center;
  color: var(--foreground-placeholder); font-size: 14px;
}
.location-grid {
  display: flex; flex-wrap: wrap; gap: 12px;
  padding: 16px;
  align-content: flex-start;
}
.location-card {
  width: 90px; height: 56px;
  border-radius: 4px;
  display: flex; align-items: center; justify-content: center;
  cursor: default;
  transition: transform 0.15s;
}
.location-card:hover { transform: scale(1.05); }
.loc-tooltip-fixed {
  position: fixed;
  transform: translate(-50%, -100%);
  background: var(--foreground);
  color: var(--text-on-primary);
  padding: 8px 10px;
  border-radius: 4px;
  font-size: 11px;
  line-height: 1.6;
  white-space: nowrap;
  z-index: 99999;
  box-shadow: 0 2px 8px rgba(0,0,0,0.2);
  pointer-events: none;
}
.loc-tooltip-fixed::after {
  content: '';
  position: absolute;
  top: 100%;
  left: 50%;
  transform: translateX(-50%);
  border: 5px solid transparent;
  border-top-color: var(--foreground);
}
.tooltip-row { white-space: nowrap; }
.tooltip-label { color: var(--foreground-placeholder); }
.loc-free { background: var(--success-bg); border: 1px solid var(--success-bg); }
.loc-occupied { background: var(--danger-bg); border: 1px solid var(--danger-bg); }
.loc-locked { background: #fef6e7; border: 1px solid var(--warning-bg); }
.loc-name { font-size: 11px; color: var(--foreground); text-align: center; word-break: break-all; }

@media (max-width: 768px) {
  .tab-row { flex-wrap: wrap; }
  .tab-row button { padding: 5px 12px; font-size: 12px; }
  .data-table { font-size: 12px; }
  .data-table th, .data-table td { padding: 8px; }
  .view-dialog-box { width: 98vw; }
  .view-dialog-body { flex-direction: column; height: auto; max-height: 70vh; }
  .zone-sidebar { width: 100%; min-width: auto; max-height: 150px; border-right: none; border-bottom: 1px solid var(--border-color-light); }
}
</style>
