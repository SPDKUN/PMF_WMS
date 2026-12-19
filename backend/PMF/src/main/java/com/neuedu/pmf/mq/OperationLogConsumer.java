package com.neuedu.pmf.mq;

import com.neuedu.pmf.entity.OperationLog;
import com.neuedu.pmf.mapper.OperationLogMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.AmqpRejectAndDontRequeueException;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.cache.Cache;
import org.springframework.cache.CacheManager;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import java.util.UUID;
import java.util.concurrent.TimeUnit;

/**
 * 操作日志消费者（课程 4.2：消息队列实现异步）。
 *
 * <p><b>职责</b>：监听 wms.log.queue，把生产者发出的操作日志消息异步落库到 operation_log 表，
 * 并在写操作完成后主动清空看板缓存。</p>
 *
 * <p><b>为什么异步</b>：日志落库从主业务事务里挪到消费者线程后，主业务事务更短、响应更快；
 * 日志表写入失败也不会回滚已经成功的出入库/质检业务。两个后端实例（backend-a/backend-b）同时监听同一个队列，
 * 属于"竞争消费"，每条消息只会被其中一个实例消费一次。</p>
 *
 * <p><b>如何保证幂等</b>：MQ 是"至少一次"投递语义，网络抖动、消费者在 ack 前宕机都可能导致同一条消息被重复投递。
 * 生产者给每条消息设置了全局唯一的 messageId（消息头），消费者用 {@code SETNX mq:oplog:{messageId}} 抢占幂等键：
 * 抢占成功 = 第一次消费，正常落库；抢占失败 = 重复消息，打 warn 后直接返回，不重复写库。
 * 幂等键设置 10 分钟 TTL，过期后即使同一 messageId 再次出现也已超出重复投递的正常时间窗口。</p>
 *
 * <p><b>死信队列作用</b>：落库失败时删除幂等键并抛出 AmqpRejectAndDontRequeueException，
 * 监听容器拒绝消息且不重新入队（application.yaml 已配置 default-requeue-rejected=false），
 * broker 会按 wms.log.queue 的死信参数把消息转发到 wms.log.dlq：
 * 既避免同一失败消息无限重试刷屏，又把日志保留下来供人工排查/重放，不丢日志。</p>
 */
@Component
public class OperationLogConsumer {

    private static final Logger log = LoggerFactory.getLogger(OperationLogConsumer.class);

    /** 幂等键前缀，完整 key 形如 mq:oplog:{uuid} */
    private static final String IDEMPOTENT_KEY_PREFIX = "mq:oplog:";

    /** 幂等键过期时间：10 分钟。重复投递基本发生在秒级~分钟级，10 分钟足以覆盖 */
    private static final long IDEMPOTENT_TTL_MINUTES = 10L;

    /** 写操作后需要失效的看板缓存：与 CacheConfig 中的 cache 名逐字一致 */
    private static final String[] DASHBOARD_CACHE_NAMES = {
            "dash:weekly", "dash:goodsQty", "dash:tempHumidity", "dash:capacity"
    };

    /** 操作日志 Mapper：消费者负责最终落库（业务 Service 已不再直接写日志表） */
    @Autowired
    private OperationLogMapper operationLogMapper;

    /** Redis 客户端：用 SETNX 实现消费幂等 */
    @Autowired
    private StringRedisTemplate stringRedisTemplate;

    /** 缓存管理器：写操作完成后清空看板缓存，避免看板在 TTL 内读到旧聚合数据 */
    @Autowired
    private CacheManager cacheManager;

    /**
     * 消费操作日志消息：幂等检查 → 落库 → 清看板缓存；异常时拒绝消息进死信队列。
     *
     * @param operationLog 消息体（JSON 已由 Jackson2JsonMessageConverter 反序列化）
     * @param message      原始 AMQP 消息（用于读取 messageId 消息头）
     */
    @RabbitListener(queues = "wms.log.queue")
    public void onOperationLog(OperationLog operationLog, Message message) {
        // 1. 从消息头取 messageId 作为幂等键；取不到（手工投递/老消息）时退化为随机 UUID，保证消息仍能落库
        String messageId = resolveMessageId(message);

        if (operationLog == null) {
            log.error("操作日志消息体为空，无法落库，转入死信队列：messageId={}", messageId);
            throw new AmqpRejectAndDontRequeueException("操作日志消息体为空");
        }

        // 2. 幂等检查：SETNX 成功说明是第一次消费；失败说明是重复投递，直接返回（不重复写库）
        if (!tryAcquireIdempotentKey(messageId)) {
            log.warn("检测到重复的操作日志消息，已跳过（幂等保护）：messageId={}", messageId);
            return;
        }

        // 3. 落库：原来在业务事务里同步执行的 operation_log INSERT，现在由消费者异步执行
        try {
            operationLogMapper.save(operationLog);
        } catch (Exception e) {
            // 落库失败：删除幂等键，让监听容器（若配置了重试）还能重新落库；
            // 重试耗尽后抛拒绝异常，消息进入死信队列，避免"标记已写、日志被吞"
            releaseIdempotentKey(messageId);
            log.error("操作日志异步落库失败，消息将进入死信队列：messageId={}, type={}",
                    messageId, operationLog.getOperation_type(), e);
            throw new AmqpRejectAndDontRequeueException("操作日志落库失败，转入死信队列", e);
        }

        // 4. 写操作成功后主动清空看板缓存（整组失效）：看板是重聚合查询，TTL 为 60 秒，
        //    若只等 TTL 过期，出入库/质检/盘点完成后看板最长会有 60 秒旧数据；这里主动失效保证尽快看到最新数据
        evictDashboardCaches(messageId);

        log.debug("操作日志已异步落库：messageId={}, type={}, content={}",
                messageId, operationLog.getOperation_type(), operationLog.getOperation_content());
    }

    /**
     * 从消息头解析幂等 ID；缺失时用随机 UUID 兜底（宁可极端情况下多落一条，也不因缺头丢日志）。
     */
    private String resolveMessageId(Message message) {
        MessageProperties properties = message.getMessageProperties();
        // 优先读自定义消息头 messageId（生产端 MessagePostProcessor 写入，消费端幂等依赖它）
        Object headerValue = properties.getHeader("messageId");
        if (headerValue != null && !headerValue.toString().isEmpty()) {
            return headerValue.toString();
        }
        // 兜底读 AMQP 标准属性 message-id（兼容只设置标准属性的消息/手工投递）
        String standardMessageId = properties.getMessageId();
        if (standardMessageId != null && !standardMessageId.isEmpty()) {
            return standardMessageId;
        }
        return UUID.randomUUID().toString();
    }

    /**
     * 尝试抢占幂等键（Redis SETNX + TTL）。
     *
     * @return true=第一次消费，可以落库；false=重复消息，应跳过
     */
    private boolean tryAcquireIdempotentKey(String messageId) {
        try {
            Boolean success = stringRedisTemplate.opsForValue()
                    .setIfAbsent(IDEMPOTENT_KEY_PREFIX + messageId, "1", IDEMPOTENT_TTL_MINUTES, TimeUnit.MINUTES);
            // Redis 返回 null（管道/事务模式等极端情况）按"首次消费"处理，优先保证日志不丢
            return !Boolean.FALSE.equals(success);
        } catch (Exception e) {
            // Redis 故障降级：不能因为幂等组件不可用就把所有日志都拒绝进死信队列，
            // 这里记录 warn 后继续落库（极端情况下可能重复一条日志，由日志表自己的主键/人工核对兜底）
            log.warn("Redis 幂等标记不可用，已降级为直接落库：messageId={}", messageId, e);
            return true;
        }
    }

    /** 释放幂等键：仅在落库失败时调用，保证重试还能再次落库 */
    private void releaseIdempotentKey(String messageId) {
        try {
            stringRedisTemplate.delete(IDEMPOTENT_KEY_PREFIX + messageId);
        } catch (Exception e) {
            log.warn("Redis 幂等标记删除失败（将等待 TTL 自动过期）：messageId={}", messageId, e);
        }
    }

    /**
     * 清空四个看板缓存。
     *
     * <p>注意：这里直接调用 CacheManager 而不是 @CacheEvict 注解，绕过了 CacheConfig 里的 CacheErrorHandler，
     * 所以逐个 try/catch：缓存清理失败只记 warn，等待 60 秒 TTL 自动过期（最终一致），不影响日志落库结果。</p>
     */
    private void evictDashboardCaches(String messageId) {
        for (String cacheName : DASHBOARD_CACHE_NAMES) {
            try {
                Cache cache = cacheManager.getCache(cacheName);
                if (cache != null) {
                    cache.clear();
                }
            } catch (Exception e) {
                log.warn("看板缓存清理失败（等待 TTL 自动过期）：cache={}, messageId={}", cacheName, messageId, e);
            }
        }
    }
}
