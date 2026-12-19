package com.neuedu.pmf.service;

import java.util.Map;

/**
 * 实时数据大屏聚合服务（实训 4-3 第 3 周：课程 4.9 大屏数据 + 4.10 WebSocket 推送）
 *
 * <p>把大屏需要的 8 块数据一次性聚合返回，供两处复用：</p>
 * <ul>
 *   <li>{@code GET /dashboard/screen}：大屏首屏加载、WebSocket 断线降级轮询；</li>
 *   <li>{@code DashboardWebSocket} 定时推送：每 3 秒把同一结构的数据快照广播给已连接的大屏客户端。</li>
 * </ul>
 *
 * <p>返回的 Map 结构（与前端大屏约定，字段名不可随意改动）：</p>
 * <pre>
 * {
 *   "serverTime": "yyyy-MM-dd HH:mm:ss",
 *   "weeklyInboundOutbound": {dates, inbound, outbound},
 *   "goodsTop": [{name, quantity}],
 *   "tempHumidity": {names, temperatures, humidities},
 *   "warehouseCapacity": {warehouses: [{warehouseName, totalSlots, usedSlots, availableSlots, saturation}]},
 *   "taskStats": {total, completed, pending},
 *   "latestLogs": [{operationType, operationContent, operationTime}],
 *   "warehouseGeo": [{name, value, coord: [lng, lat]}]
 * }
 * </pre>
 */
public interface ScreenService {

    /**
     * 聚合大屏当前数据。
     *
     * @return 大屏数据（字段见接口注释），每次调用都会重新读取最新数据
     */
    Map<String, Object> getScreenData();
}
