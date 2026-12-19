package com.neuedu.pmf.config;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.support.converter.Jackson2JsonMessageConverter;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * RabbitMQ 配置类（课程 4.2：用消息队列实现异步）。
 *
 * <p><b>为什么把操作日志改成异步（答辩口径）</b>：</p>
 * <ol>
 *   <li><b>解耦</b>：出入库、质检、盘点等主业务只负责"产生一条日志消息"，不需要关心日志最终写到哪里；
 *       以后日志要做检索、审计、推送看板等扩展，只需要改消费者，业务代码不用动。</li>
 *   <li><b>提速/削峰</b>：原来操作日志 INSERT 和主业务在同一个数据库事务里同步执行，日志表数据量变大后会拖慢主业务；
 *       改成消息队列后，写日志的耗时从主链路挪到消费者线程，主业务事务更短、接口响应更快。</li>
 *   <li><b>失败隔离</b>：日志落库是"旁路"逻辑，失败不应该回滚已经成功的出入库/质检业务；
 *       落库失败的消息进入死信队列，可人工排查后重放，主业务不受影响。</li>
 * </ol>
 *
 * <p><b>拓扑结构</b>：</p>
 * <pre>
 *   Producer ──(routingKey=log.operation)──▶ wms.log.exchange ──▶ wms.log.queue ──▶ Consumer
 *                                                                        │
 *                                                                        │ 消费失败被拒绝(requeue=false)
 *                                                                        ▼
 *                                             wms.dlx.exchange ──▶ wms.log.dlq（死信队列）
 * </pre>
 *
 * <p><b>死信队列的作用</b>：消费者落库失败（数据库瞬时不可用、数据格式异常等）时，消息会被拒绝且不重新入队
 * （application.yaml 中 {@code spring.rabbitmq.listener.simple.default-requeue-rejected=false}），
 * 此时 broker 按队列参数 x-dead-letter-exchange / x-dead-letter-routing-key 把消息路由到 wms.log.dlq 保存下来，
 * 既不会无限重试刷屏，也不会直接丢消息；后续可人工排查、修复后重放，保证"异步化"不牺牲日志可靠性。</p>
 */
@Configuration
public class RabbitMqConfig {

    /** 操作日志交换机：direct 类型，按 routingKey 精确路由（不广播到无关队列） */
    public static final String LOG_EXCHANGE = "wms.log.exchange";

    /** 操作日志队列：durable=true，broker 重启后队列仍在，消息不丢 */
    public static final String LOG_QUEUE = "wms.log.queue";

    /** 操作日志 routingKey */
    public static final String LOG_ROUTING_KEY = "log.operation";

    /** 死信交换机：接收被消费者拒绝/过期/超长的日志消息 */
    public static final String DLX_EXCHANGE = "wms.dlx.exchange";

    /** 死信队列：保存消费失败的操作日志，供人工排查/重放 */
    public static final String LOG_DLQ = "wms.log.dlq";

    /** 死信 routingKey（与队列 x-dead-letter-routing-key 参数保持一致） */
    public static final String DLQ_ROUTING_KEY = "log.dead";

    /**
     * 日志交换机（direct）。
     *
     * <p>参数说明：durable=true 表示交换机持久化（broker 重启后仍在）；autoDelete=false 表示不自动删除。</p>
     */
    @Bean
    public DirectExchange logExchange() {
        return new DirectExchange(LOG_EXCHANGE, true, false);
    }

    /**
     * 操作日志队列：持久化队列 + 死信参数。
     *
     * <p>队列参数 x-dead-letter-exchange / x-dead-letter-routing-key 声明了"消息被拒绝去哪里"：
     * 消费者抛出 AmqpRejectAndDontRequeueException（或 nack 且 requeue=false）时，
     * broker 自动把消息转发到 wms.dlx.exchange，最终路由到 wms.log.dlq。</p>
     */
    @Bean
    public Queue logQueue() {
        return QueueBuilder.durable(LOG_QUEUE)
                .withArgument("x-dead-letter-exchange", DLX_EXCHANGE)
                .withArgument("x-dead-letter-routing-key", DLQ_ROUTING_KEY)
                .build();
    }

    /** 绑定：wms.log.queue 按 routingKey=log.operation 绑定到 wms.log.exchange */
    @Bean
    public Binding logBinding(@Qualifier("logQueue") Queue logQueue,
                              @Qualifier("logExchange") DirectExchange logExchange) {
        return BindingBuilder.bind(logQueue).to(logExchange).with(LOG_ROUTING_KEY);
    }

    /** 死信交换机（direct）：接收被拒绝的日志消息 */
    @Bean
    public DirectExchange dlxExchange() {
        return new DirectExchange(DLX_EXCHANGE, true, false);
    }

    /** 死信队列：持久化保存消费失败的操作日志，避免"消费失败即丢日志" */
    @Bean
    public Queue logDlq() {
        return QueueBuilder.durable(LOG_DLQ).build();
    }

    /** 绑定：wms.log.dlq 按 log.dead 绑定到 wms.dlx.exchange（与队列死信参数保持一致） */
    @Bean
    public Binding logDlqBinding(@Qualifier("logDlq") Queue logDlq,
                                 @Qualifier("dlxExchange") DirectExchange dlxExchange) {
        return BindingBuilder.bind(logDlq).to(dlxExchange).with(DLQ_ROUTING_KEY);
    }

    /**
     * JSON 消息转换器：生产者和消费者统一用 JSON 传输 OperationLog。
     *
     * <p>为什么要自定义 ObjectMapper：OperationLog 里有 {@code LocalDateTime operation_time} 字段，
     * Jackson 默认没有注册 JavaTimeModule 时序列化会抛
     * "Java 8 date/time type java.time.LocalDateTime not supported by default"；
     * 这里显式注册 JavaTimeModule，并禁用 {@code WRITE_DATES_AS_TIMESTAMPS}，
     * 让时间以 ISO-8601 字符串传输（方便在 RabbitMQ 控制台/日志里排查），生产端、消费端、死信重放都能正确反序列化。</p>
     *
     * <p>声明成 Bean 后，Spring Boot 自动配置会把它装配给 RabbitTemplate 和 @RabbitListener 的容器工厂，
     * 不需要在生产者/消费者里手工设置转换器，保证收发两端序列化格式一致。</p>
     */
    @Bean
    public Jackson2JsonMessageConverter jackson2JsonMessageConverter() {
        ObjectMapper objectMapper = new ObjectMapper();
        // 支持 LocalDateTime / LocalDate 等 java.time 类型（OperationLog.operation_time 需要）
        objectMapper.registerModule(new JavaTimeModule());
        // 时间序列化为 ISO-8601 字符串（如 2026-12-14T10:00:00），而不是 [2026,12,14,...] 数字数组
        objectMapper.disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
        // 容忍未知字段：以后给 OperationLog 加字段时，旧消息仍能反序列化，不会因字段对不上而进死信
        objectMapper.disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES);
        return new Jackson2JsonMessageConverter(objectMapper);
    }
}
