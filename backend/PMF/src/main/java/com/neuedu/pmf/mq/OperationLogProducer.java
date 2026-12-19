package com.neuedu.pmf.mq;

import com.neuedu.pmf.entity.OperationLog;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.MessagePostProcessor;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.util.UUID;

/**
 * 操作日志生产者（课程 4.2：消息队列实现异步）。
 *
 * <p><b>为什么异步</b>：原来 Inbound/Outbound/Adjustment/InventoryCheck/QualityCheck/Defective 六个 Service
 * 在业务事务里直接同步写 operation_log 表，日志表写入失败会连累主业务事务回滚，
 * 主业务也会被日志写入耗时拖慢。改成"业务事务提交后发一条 MQ 消息、由消费者异步落库"：
 * 主业务只承担发消息的极小开销，日志落库失败也不影响已经成功的业务。</p>
 *
 * <p><b>为什么要等事务提交后再发（afterCommit）</b>：本类的 send() 基本都在 @Transactional 方法里调用，
 * 如果发消息时事务还没提交，而之后业务代码抛异常导致事务回滚，就会出现"业务没成功、日志却记了一条成功"的脏数据。
 * 因此检测到事务同步激活时注册 afterCommit 回调，只有事务真正提交成功后才把消息发出去；
 * 事务回滚时消息不会发出，与原来"日志和业务同一个事务"的语义保持一致。</p>
 *
 * <p><b>发送失败的处理</b>：日志是旁路逻辑，rabbitTemplate 发送失败（RabbitMQ 临时不可用等）只记录 error 日志，
 * 不向业务抛异常，保证接口可用性（失败不阻断主业务，属于"消息队列故障降级"）。</p>
 */
@Component
public class OperationLogProducer {

    private static final Logger log = LoggerFactory.getLogger(OperationLogProducer.class);

    /** 日志交换机（必须与 RabbitMqConfig 中的声明逐字一致） */
    private static final String LOG_EXCHANGE = "wms.log.exchange";

    /** 日志 routingKey（必须与 RabbitMqConfig 中的绑定逐字一致） */
    private static final String LOG_ROUTING_KEY = "log.operation";

    @Autowired
    private RabbitTemplate rabbitTemplate;

    /**
     * 异步发送一条操作日志消息。
     *
     * <p>流程：生成全局唯一 messageId → 包装 MessagePostProcessor（把 messageId 写进消息头，供消费端幂等）
     * → 有事务则注册 afterCommit 回调里发送，无事务则直接发送。</p>
     *
     * @param operationLog 已组装好的操作日志对象（业务层原有组装代码保持不变）
     */
    public void send(OperationLog operationLog) {
        if (operationLog == null) {
            return;
        }
        // 每条消息生成唯一 ID：消费端用它做幂等键，同一条消息被重复投递时只落库一次
        final String messageId = UUID.randomUUID().toString();
        // MessagePostProcessor 在消息转换完成后、真正发送前执行：把 messageId 写入消息
        final MessagePostProcessor messagePostProcessor = message -> {
            // 1) 写入 AMQP 标准属性 message-id（RabbitMQ 控制台可见，方便排查消息）
            message.getMessageProperties().setMessageId(messageId);
            // 2) 同时写入自定义消息头 messageId：消费端 MessageProperties.getHeader("messageId")
            //    只读 headers 表、读不到标准属性，所以必须额外写一份，否则幂等键取不到会退化成随机 UUID
            message.getMessageProperties().setHeader("messageId", messageId);
            return message;
        };

        try {
            if (TransactionSynchronizationManager.isSynchronizationActive()) {
                // 当前处于事务中：注册 afterCommit 回调，等主业务事务提交成功后再发消息，
                // 避免"事务回滚了但消息已经发出去"造成日志与业务不一致
                TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                    @Override
                    public void afterCommit() {
                        doSend(operationLog, messagePostProcessor, messageId);
                    }
                });
            } else {
                // 没有事务上下文（理论上当前写日志的 Service 方法都带 @Transactional）时直接发送
                doSend(operationLog, messagePostProcessor, messageId);
            }
        } catch (Exception e) {
            // 注册回调/发送准备阶段出错同样不能影响主业务，只记录 error
            log.error("操作日志消息发送准备失败，已忽略（不影响主业务）：messageId={}, type={}",
                    messageId, operationLog.getOperation_type(), e);
        }
    }

    /**
     * 真正执行消息发送。
     *
     * <p>注意：本方法在事务 afterCommit 回调里执行，抛出异常会沿提交链路传回业务调用方，
     * 因此这里自行吞掉异常，只记录 error，保证"消息发送失败不影响主业务返回"。</p>
     *
     * @param operationLog         日志消息体
     * @param messagePostProcessor 消息后处理器（设置 messageId 消息头）
     * @param messageId            消息唯一 ID（仅用于日志排查）
     */
    private void doSend(OperationLog operationLog, MessagePostProcessor messagePostProcessor, String messageId) {
        try {
            rabbitTemplate.convertAndSend(LOG_EXCHANGE, LOG_ROUTING_KEY, operationLog, messagePostProcessor);
            log.debug("操作日志消息已发送：messageId={}, type={}", messageId, operationLog.getOperation_type());
        } catch (Exception e) {
            log.error("操作日志消息发送失败，已忽略（不影响主业务）：messageId={}, type={}",
                    messageId, operationLog.getOperation_type(), e);
        }
    }
}
