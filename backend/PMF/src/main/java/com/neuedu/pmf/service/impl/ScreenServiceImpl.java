package com.neuedu.pmf.service.impl;

import com.neuedu.pmf.annotation.ReadOnly;
import com.neuedu.pmf.entity.Goods;
import com.neuedu.pmf.entity.Inventory;
import com.neuedu.pmf.entity.OperationLog;
import com.neuedu.pmf.entity.Warehouse;
import com.neuedu.pmf.entity.WorkTask;
import com.neuedu.pmf.mapper.GoodsMapper;
import com.neuedu.pmf.mapper.InventoryMapper;
import com.neuedu.pmf.mapper.OperationLogMapper;
import com.neuedu.pmf.mapper.WarehouseMapper;
import com.neuedu.pmf.mapper.WorkTaskMapper;
import com.neuedu.pmf.service.DashboardService;
import com.neuedu.pmf.service.ScreenService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 实时数据大屏聚合服务实现（课程 4.9 大屏数据 + 4.10 WebSocket 推送）。
 *
 * <p>数据来源与设计取舍（答辩口径）：</p>
 * <ol>
 *   <li><b>复用已有看板统计</b>：周出入库、温湿度、仓库容量 3 块直接调用 {@link DashboardService} 的现有方法，
 *       不重复写 SQL；这些方法带 {@code @ReadOnly} + Redis 60 秒缓存，属于"重聚合查询"，
 *       大屏 3 秒推送时正常情况下命中缓存，不会把重查询持续打到数据库。</li>
 *   <li><b>补 4 块大屏专属数据</b>：货物 TOP10、任务完成情况、最新操作日志、仓库地图坐标（库存汇总）。
 *       这 4 块是轻量查询（货物/仓库字典、任务表、日志表、库存表），按课程要求每次取最新值；
 *       其中操作日志只取前 5 条、货物只取前 10 条，避免把整表数据返回给前端。</li>
 *   <li><b>只读走从库</b>：整个聚合方法标注 {@code @ReadOnly}，与看板接口口径一致，
 *       大屏查询（含复用的看板重统计）落到 MySQL 从库，主库专注业务写入（课程 4.6 读写分离）。</li>
 *   <li><b>推送时机</b>：WebSocket 定时任务只在"存在已连接会话"时才调用本方法，
 *       无人看大屏时不会产生任何额外查询；同一套聚合逻辑同时服务 REST 首屏与 WebSocket 推送。</li>
 * </ol>
 *
 * <p>注意：当前 {@code OperationLogMapper.list()} / {@code WorkTaskMapper.list()} 会查全表后在内存截取/统计；
 * 当前演示数据量下开销很小，后续数据量增大时可改为 Mapper 新增带 LIMIT / COUNT 的专用查询，
 * 本次改造按"只改分配文件"约束未改动 Mapper。</p>
 */
@Service
public class ScreenServiceImpl implements ScreenService {

    private static final Logger log = LoggerFactory.getLogger(ScreenServiceImpl.class);

    /** 时间统一格式：与大屏、操作日志的展示格式保持一致 */
    private static final DateTimeFormatter DATE_TIME_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    /** 货物库存 TOP 榜条数 */
    private static final int GOODS_TOP_LIMIT = 10;

    /** 最新操作日志条数 */
    private static final int LATEST_LOG_LIMIT = 5;

    /**
     * 仓库演示坐标（lng, lat）：warehouse 表只存仓库名称/地址、没有经纬度字段，
     * 大屏地图撒点使用固定演示坐标（前端用静态 china.json 做 geo 撒点，不依赖高德/百度在线服务，现场无外网也能展示）。
     * 坐标按仓库 id 固定映射，便于演示时"仓库位置"稳定可复现：1 -> 青岛、2 -> 济南、3 -> 潍坊。
     */
    private static final Map<Integer, List<Double>> WAREHOUSE_COORDS = Map.of(
            1, List.of(120.3826, 36.0671),
            2, List.of(117.0009, 36.6758),
            3, List.of(119.1618, 36.7069)
    );

    /** 未知仓库 id 的兜底坐标（中国地理中心），避免前端地图撒点拿到 null 报错 */
    private static final List<Double> DEFAULT_COORD = List.of(104.1954, 35.8617);

    @Autowired
    private DashboardService dashboardService;

    @Autowired
    private GoodsMapper goodsMapper;

    @Autowired
    private WorkTaskMapper workTaskMapper;

    @Autowired
    private OperationLogMapper operationLogMapper;

    @Autowired
    private WarehouseMapper warehouseMapper;

    @Autowired
    private InventoryMapper inventoryMapper;

    @Override
    @ReadOnly
    public Map<String, Object> getScreenData() {
        if (log.isDebugEnabled()) {
            log.debug("开始聚合大屏数据（REST 首屏 / WebSocket 推送共用）");
        }
        // 用 LinkedHashMap 固定字段顺序，方便前端联调时直接对照接口文档；JSON 字段名与前端约定保持一致
        Map<String, Object> data = new LinkedHashMap<>();

        // 1. 服务器时间：让大屏显式使用后端时间，避免各客户端本机时间不一致导致"时钟跳变"
        data.put("serverTime", LocalDateTime.now().format(DATE_TIME_FORMATTER));

        // 2. 近 7 天出入库趋势（复用 DashboardService：@ReadOnly + Redis 60s 缓存）
        data.put("weeklyInboundOutbound", dashboardService.getWeeklyInboundOutbound());

        // 3. 货物库存 TOP10（按 goods.quantity 降序）
        data.put("goodsTop", buildGoodsTop());

        // 4. 各仓库最新温湿度（复用 DashboardService）
        data.put("tempHumidity", dashboardService.getWarehouseTempHumidity());

        // 5. 仓库容量 / 库位占用率（复用 DashboardService）
        data.put("warehouseCapacity", dashboardService.getWarehouseCapacity());

        // 6. 任务完成情况统计
        data.put("taskStats", buildTaskStats());

        // 7. 最新 5 条操作日志
        data.put("latestLogs", buildLatestLogs());

        // 8. 仓库地图撒点数据（库存总数量按仓库汇总）
        data.put("warehouseGeo", buildWarehouseGeo());

        return data;
    }

    /**
     * 货物库存 TOP10：按 goods.quantity 降序取前 10，元素字段为 name / quantity。
     *
     * <p>数量为 null 的货物按 0 参与排序；数量为 0 的货物不过滤（按需求"按 quantity 降序前 10"原样保留），
     * 若前端希望隐藏 0 库存可在渲染层过滤。</p>
     */
    private List<Map<String, Object>> buildGoodsTop() {
        List<Goods> goodsList = goodsMapper.list();
        List<Goods> sorted = new ArrayList<>();
        if (goodsList != null) {
            sorted.addAll(goodsList);
        }
        // 降序：数量相同则保持原列表顺序（List.sort 是稳定排序）
        sorted.sort(Comparator.comparingInt((Goods g) -> g.getQuantity() == null ? 0 : g.getQuantity()).reversed());

        List<Map<String, Object>> goodsTop = new ArrayList<>();
        for (int i = 0; i < sorted.size() && i < GOODS_TOP_LIMIT; i++) {
            Goods goods = sorted.get(i);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("name", goods.getGoods_name() == null ? "" : goods.getGoods_name());
            item.put("quantity", goods.getQuantity() == null ? 0 : goods.getQuantity());
            goodsTop.add(item);
        }
        return goodsTop;
    }

    /**
     * 任务统计：work_task 列表总数、已完成数（completed_time 非空）、待处理数（total - completed）。
     */
    private Map<String, Object> buildTaskStats() {
        List<WorkTask> tasks = workTaskMapper.list();
        int total = tasks == null ? 0 : tasks.size();
        int completed = 0;
        if (tasks != null) {
            for (WorkTask task : tasks) {
                // 约定：completed_time 非空即视为已完成（与 QualityCheckServiceImpl 完成任务时写入 completed_time 的逻辑一致）
                if (task != null && task.getCompleted_time() != null) {
                    completed++;
                }
            }
        }
        Map<String, Object> taskStats = new LinkedHashMap<>();
        taskStats.put("total", total);
        taskStats.put("completed", completed);
        taskStats.put("pending", total - completed);
        return taskStats;
    }

    /**
     * 最新操作日志：按 operation_time 倒序取前 5 条。
     *
     * <p>OperationLogMapper.list() 的 SQL 本身已按 operation_time DESC 排序；这里再做一次内存排序兜底，
     * 这样"按时间倒序"的接口契约不依赖 Mapper 的排序实现（即使后续有人调整 SQL 也不会破坏大屏顺序）。
     * 元素只返回大屏需要的 3 个字段：operationType / operationContent / operationTime（格式化字符串）。</p>
     */
    private List<Map<String, Object>> buildLatestLogs() {
        List<OperationLog> logs = operationLogMapper.list();
        List<Map<String, Object>> latestLogs = new ArrayList<>();
        if (logs == null || logs.isEmpty()) {
            return latestLogs;
        }
        List<OperationLog> sorted = new ArrayList<>(logs);
        // 倒序：operation_time 为 null 的排最后（避免空值排序不确定）；List.sort 稳定，相同时间保持原顺序
        sorted.sort(Comparator.comparing(OperationLog::getOperation_time,
                Comparator.nullsLast(Comparator.<LocalDateTime>reverseOrder())));
        for (int i = 0; i < sorted.size() && i < LATEST_LOG_LIMIT; i++) {
            OperationLog operationLog = sorted.get(i);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("operationType", operationLog.getOperation_type());
            item.put("operationContent", operationLog.getOperation_content());
            item.put("operationTime", operationLog.getOperation_time() == null
                    ? "" : operationLog.getOperation_time().format(DATE_TIME_FORMATTER));
            latestLogs.add(item);
        }
        return latestLogs;
    }

    /**
     * 仓库地图数据：每个仓库返回 name / value / coord。
     * <ul>
     *   <li>name：仓库名称（warehouse.warehouse_name）；</li>
     *   <li>value：该仓库库存总数量，用 InventoryMapper.findInventoryByWarehouseId 查出库内库存后汇总 quantity
     *       （SQL 已过滤 quantity > 0，只统计有效库存）；</li>
     *   <li>coord：[经度, 纬度]，使用演示坐标（见 WAREHOUSE_COORDS）。</li>
     * </ul>
     */
    private List<Map<String, Object>> buildWarehouseGeo() {
        List<Warehouse> warehouses = warehouseMapper.list();
        List<Map<String, Object>> warehouseGeo = new ArrayList<>();
        if (warehouses == null) {
            return warehouseGeo;
        }
        for (Warehouse warehouse : warehouses) {
            if (warehouse == null || warehouse.getWarehouse_id() == null) {
                continue;
            }
            Integer warehouseId = warehouse.getWarehouse_id();

            // 汇总该仓库库存数量（findInventoryByWarehouseId 已过滤 quantity > 0）
            int totalQuantity = 0;
            List<Inventory> inventories = inventoryMapper.findInventoryByWarehouseId(warehouseId);
            if (inventories != null) {
                for (Inventory inventory : inventories) {
                    if (inventory != null && inventory.getQuantity() != null) {
                        totalQuantity += inventory.getQuantity();
                    }
                }
            }

            Map<String, Object> item = new LinkedHashMap<>();
            item.put("name", warehouse.getWarehouse_name() == null ? "" : warehouse.getWarehouse_name());
            item.put("value", totalQuantity);
            item.put("coord", WAREHOUSE_COORDS.getOrDefault(warehouseId, DEFAULT_COORD));
            warehouseGeo.add(item);
        }
        return warehouseGeo;
    }
}
