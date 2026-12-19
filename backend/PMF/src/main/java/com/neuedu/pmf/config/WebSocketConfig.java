package com.neuedu.pmf.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.service.ScreenService;
import com.neuedu.pmf.websocket.DashboardWebSocket;
import jakarta.annotation.PostConstruct;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.web.socket.server.standard.ServerEndpointExporter;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * WebSocket 配置 + 大屏数据定时推送（实训 4-3 第 3 周：课程 4.10）。
 *
 * <p>为什么推送定时器放在这个独立 Spring Bean 里，而不是写进 @ServerEndpoint 端点：</p>
 * <ul>
 *   <li>{@code @ServerEndpoint} 标注的端点实例由 Tomcat 为每个 WebSocket 连接单独创建，不受 Spring 管理，
 *       在端点里 {@code @Autowired} 拿不到 ScreenService / ObjectMapper（会是 null）；</li>
 *   <li>因此把"取数据 + 组装消息 + 广播"放到 Spring 管理的 {@link DashboardPushTask}（构造器注入依赖），
 *       再通过 {@link DashboardWebSocket#broadcast(String)} 静态方法广播，既保证注入可用，也保证端点无状态；</li>
 *   <li>启动时 {@link DashboardPushTask} 把"生成当前载荷"的供给器注册给 DashboardWebSocket，
 *       供 @OnOpen 在连接建立瞬间立即发送首帧。</li>
 * </ul>
 *
 * <p>推送频率 3000ms 的依据：比前端 5 秒降级轮询更快、演示上"实时感"明显；同时大屏里
 * 周出入库/温湿度/仓库容量 3 块重统计复用 DashboardService 的 Redis 60 秒缓存，3 秒推送时正常情况下命中缓存，
 * 不会把重查询持续打到数据库；没有在线大屏连接时定时任务直接跳过，不查库、不序列化。</p>
 */
@Configuration
@EnableScheduling
public class WebSocketConfig {

    /**
     * 注册 ServerEndpointExporter：把 @ServerEndpoint("/ws/dashboard") 端点注册到内嵌 Tomcat 的 WebSocket 容器。
     *
     * <p>注意：使用 Spring Boot 内嵌容器时该 Bean 必须存在，否则 @ServerEndpoint 不会被注册，
     * 前端连接 /ws/dashboard 会握手失败（404）。</p>
     */
    @Bean
    public ServerEndpointExporter serverEndpointExporter() {
        return new ServerEndpointExporter();
    }

    /**
     * 大屏推送定时任务 Bean。
     *
     * <p>做成 @Bean（而不是依赖组件扫描的 @Component），保证一定被注册，并通过方法参数完成
     * ScreenService / ObjectMapper 的构造器注入。@Scheduled 与 @PostConstruct 同样会被 Spring 处理。</p>
     */
    @Bean
    public DashboardPushTask dashboardPushTask(ScreenService screenService, ObjectMapper objectMapper) {
        return new DashboardPushTask(screenService, objectMapper);
    }

    /**
     * 大屏数据定时推送任务：每 3 秒组装 {"type":"screen","ts":<epochMs>,"data":{...}} 并广播给所有大屏连接。
     *
     * <p>做成静态内部类便于与 WebSocket 配置放在同一文件维护；它本身是普通 Spring Bean（由上面的 @Bean 创建）。</p>
     */
    public static class DashboardPushTask {

        private static final Logger log = LoggerFactory.getLogger(DashboardPushTask.class);

        /** 推送周期（毫秒）：3 秒一帧；前端断线后降级为 5 秒轮询 GET /dashboard/screen */
        private static final long PUSH_INTERVAL_MS = 3000L;

        private final ScreenService screenService;

        private final ObjectMapper objectMapper;

        public DashboardPushTask(ScreenService screenService, ObjectMapper objectMapper) {
            this.screenService = screenService;
            this.objectMapper = objectMapper;
        }

        /**
         * 启动时把载荷生成器注册给 WebSocket 端点，使新连接可以立即收到首帧。
         */
        @PostConstruct
        public void registerPayloadSupplier() {
            DashboardWebSocket.setPayloadSupplier(this::buildScreenPayload);
            log.info("大屏 WebSocket 推送任务已初始化：端点=/ws/dashboard，推送周期={}ms", PUSH_INTERVAL_MS);
        }

        /**
         * 定时广播大屏数据：fixedRate 表示按固定频率调度（上次执行开始后 3 秒再次执行）。
         * 无在线连接时直接返回，不触发查询与序列化。
         */
        @Scheduled(fixedRate = PUSH_INTERVAL_MS)
        public void pushScreenData() {
            if (!DashboardWebSocket.hasSessions()) {
                return;
            }
            String payload = buildScreenPayload();
            if (payload != null) {
                DashboardWebSocket.broadcast(payload);
            }
        }

        /**
         * 组装一帧大屏推送消息：{"type":"screen","ts":<epochMs>,"data":<ScreenService 数据>}。
         *
         * @return JSON 字符串；查询或序列化失败时返回 null（记录告警，下一周期自动重试，不中断 WebSocket 连接）
         */
        public String buildScreenPayload() {
            try {
                Map<String, Object> message = new LinkedHashMap<>();
                message.put("type", "screen");
                // ts：服务端毫秒时间戳，前端可用于判断推送新鲜度 / 计算端到端延迟
                message.put("ts", System.currentTimeMillis());
                message.put("data", screenService.getScreenData());
                return objectMapper.writeValueAsString(message);
            } catch (Exception e) {
                // 数据库/Redis 偶发故障时只告警不抛出：定时任务继续按周期重试
                log.warn("构造大屏推送数据失败，本轮跳过：{}", e.getMessage());
                return null;
            }
        }
    }
}
