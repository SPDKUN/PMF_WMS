package com.neuedu.pmf.websocket;

import jakarta.websocket.OnClose;
import jakarta.websocket.OnError;
import jakarta.websocket.OnMessage;
import jakarta.websocket.OnOpen;
import jakarta.websocket.Session;
import jakarta.websocket.server.ServerEndpoint;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;

/**
 * 大屏 WebSocket 推送端点（实训 4-3 第 3 周：课程 4.10 实时数据大屏）。
 *
 * <p>协议约定：</p>
 * <ul>
 *   <li>连接地址：{@code ws://<host>:<port>/ws/dashboard}（经 Nginx 时走 {@code /ws/} 转发，保持原路径）；</li>
 *   <li>服务端推送：{@code {"type":"screen","ts":<服务端毫秒时间戳>,"data":{...}}}，
 *       data 结构与 {@code GET /dashboard/screen} 的 data 完全一致；</li>
 *   <li>推送周期：由 {@link com.neuedu.pmf.config.WebSocketConfig.DashboardPushTask} 每 3 秒广播一次；
 *       新连接建立时本类会立即补发一帧，避免首屏空白等待；</li>
 *   <li>客户端可选发送文本 {@code ping} 做应用层心跳，服务端回 {@code {"type":"pong","ts":...}}；
 *       不发送也不影响（服务端每 3 秒的 screen 帧本身就是活跃心跳）。</li>
 * </ul>
 *
 * <p>关键实现说明（答辩口径）：</p>
 * <ol>
 *   <li><b>为什么会话集合和数据供给器都是 static</b>：{@code @ServerEndpoint} 标注的端点实例由 Tomcat
 *       WebSocket 容器按连接创建，<b>不是 Spring 单例</b>，在实例字段里写 {@code @Autowired} 不会生效；
 *       所以在线会话用静态 {@link ConcurrentHashMap#newKeySet()} 保存，跨连接共享；</li>
 *   <li><b>数据从哪来</b>：端点本身不查库，由 WebSocketConfig 中的 Spring 定时任务（可正常注入
 *       ScreenService / ObjectMapper）生成 JSON 后调用 {@link #broadcast(String)}；
 *       启动时定时任务通过 {@link #setPayloadSupplier(Supplier)} 注册载荷生成器，供 @OnOpen 首帧使用；</li>
 *   <li><b>并发安全</b>：会话集合用 ConcurrentHashMap.newKeySet()，支持遍历时并发增删；
 *       同一会话可能同时收到定时广播与首帧发送，{@code BasicRemote.sendText} 不允许并发写，
 *       因此发送时以 Session 对象为锁串行化；发送异常立即移除会话，避免坏连接反复报错、越积越多。</li>
 * </ol>
 */
@ServerEndpoint("/ws/dashboard")
@Component
public class DashboardWebSocket {

    private static final Logger log = LoggerFactory.getLogger(DashboardWebSocket.class);

    /** 在线会话集合：ConcurrentHashMap.newKeySet() 并发安全，适合广播遍历 + 连接/断开时增删 */
    private static final Set<Session> SESSIONS = ConcurrentHashMap.newKeySet();

    /**
     * 当前大屏数据 JSON 载荷生成器：由 WebSocketConfig 的推送任务在启动时注入。
     * 端点实例不受 Spring 管理，无法直接注入 ScreenService / ObjectMapper，故通过静态供给器解耦。
     */
    private static volatile Supplier<String> payloadSupplier;

    /** 最近一次广播的载荷：当载荷生成器不可用（或临时失败）时，新连接用它兜底实现"连接即可见" */
    private static volatile String lastPayload;

    /**
     * 注册大屏数据载荷生成器（由 WebSocketConfig 中的 DashboardPushTask 启动时调用）。
     *
     * @param supplier 生成一帧 {"type":"screen",...} JSON 的供给器
     */
    public static void setPayloadSupplier(Supplier<String> supplier) {
        payloadSupplier = supplier;
    }

    /**
     * 连接建立：加入会话集合，记录连接数，并立即发送一帧当前数据。
     */
    @OnOpen
    public void onOpen(Session session) {
        SESSIONS.add(session);
        log.info("大屏 WebSocket 已连接：sessionId={}，当前连接数={}", session.getId(), SESSIONS.size());

        // 首帧：连接建立后立即推一次当前数据，前端无需等满 3 秒定时周期
        String payload = buildLatestPayload();
        if (payload != null && !sendText(session, payload)) {
            // sendText 内部已移除失败会话；这里只补一条告警，保证连接数与实际一致
            SESSIONS.remove(session);
            log.warn("大屏 WebSocket 首帧发送失败，已移除会话：sessionId={}，当前连接数={}",
                    session.getId(), SESSIONS.size());
        }
    }

    /**
     * 连接关闭：移除会话并记录剩余连接数。
     */
    @OnClose
    public void onClose(Session session) {
        SESSIONS.remove(session);
        log.info("大屏 WebSocket 已断开：sessionId={}，当前连接数={}", session.getId(), SESSIONS.size());
    }

    /**
     * 连接异常：移除会话，避免向已损坏的连接继续广播；连接的物理关闭由容器负责。
     */
    @OnError
    public void onError(Session session, Throwable error) {
        if (session != null) {
            SESSIONS.remove(session);
        }
        log.warn("大屏 WebSocket 连接异常：sessionId={}，当前连接数={}，原因={}",
                session == null ? "null" : session.getId(), SESSIONS.size(),
                error == null ? "unknown" : error.getMessage());
    }

    /**
     * 接收客户端消息：大屏以服务端单向推送为主，这里仅兼容可选的应用层心跳（ping -> pong），其他消息忽略。
     */
    @OnMessage
    public void onMessage(String message, Session session) {
        if (message == null) {
            return;
        }
        String text = message.trim();
        if ("ping".equalsIgnoreCase(text) || text.contains("\"ping\"")) {
            sendText(session, "{\"type\":\"pong\",\"ts\":" + System.currentTimeMillis() + "}");
        }
    }

    /**
     * 是否有在线大屏连接：定时任务据此决定是否查库/序列化，无人观看时零开销。
     */
    public static boolean hasSessions() {
        return !SESSIONS.isEmpty();
    }

    /**
     * 当前在线连接数（供日志/监控/验收观察使用）。
     */
    public static int getSessionCount() {
        return SESSIONS.size();
    }

    /**
     * 向所有在线大屏连接广播一帧 JSON（逐个 sendText；发送异常的会话会被移除）。
     *
     * @param json 待广播的 JSON 字符串，为空时直接忽略
     */
    public static void broadcast(String json) {
        if (json == null || json.isEmpty()) {
            return;
        }
        // 记录最近一帧：@OnOpen 在载荷生成器不可用时用它兜底
        lastPayload = json;
        if (SESSIONS.isEmpty()) {
            return;
        }

        int sent = 0;
        int failed = 0;
        for (Session session : SESSIONS) {
            // 连接可能已处于关闭中，先剔除，避免无谓发送
            if (!session.isOpen()) {
                SESSIONS.remove(session);
                continue;
            }
            if (sendText(session, json)) {
                sent++;
            } else {
                failed++;
            }
        }
        if (log.isDebugEnabled()) {
            log.debug("大屏 WebSocket 广播完成：成功={}，失败={}，当前连接数={}", sent, failed, SESSIONS.size());
        }
    }

    /**
     * 生成新连接首帧：优先实时生成（数据最新），生成失败时退回最近一次广播的载荷。
     */
    private static String buildLatestPayload() {
        Supplier<String> supplier = payloadSupplier;
        if (supplier != null) {
            try {
                String payload = supplier.get();
                if (payload != null && !payload.isEmpty()) {
                    return payload;
                }
            } catch (Exception e) {
                log.warn("大屏 WebSocket 首帧数据生成失败，回退最近一帧缓存：{}", e.getMessage());
            }
        }
        return lastPayload;
    }

    /**
     * 向单个会话发送文本，成功返回 true；失败时移除会话并返回 false。
     *
     * <p>以 Session 对象为锁：Tomcat 的 BasicRemote 不允许同一会话并发写（会抛 TEXT_FULL_WRITING），
     * 而定时广播线程与 onOpen 首帧线程可能同时写同一个会话，因此这里串行化发送。</p>
     */
    private static boolean sendText(Session session, String json) {
        if (session == null || !session.isOpen()) {
            return false;
        }
        synchronized (session) {
            try {
                session.getBasicRemote().sendText(json);
                return true;
            } catch (IOException | RuntimeException e) {
                // 浏览器关闭、网络中断等发送失败：直接移除会话，后续广播不再尝试
                SESSIONS.remove(session);
                log.debug("大屏 WebSocket 消息发送失败，已移除会话：sessionId={}，原因={}",
                        session.getId(), e.getMessage());
                return false;
            }
        }
    }
}
