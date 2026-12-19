package com.neuedu.pmf.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.cache.Cache;
import org.springframework.cache.annotation.CachingConfigurer;
import org.springframework.cache.annotation.EnableCaching;
import org.springframework.cache.interceptor.CacheErrorHandler;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.redis.cache.RedisCacheConfiguration;
import org.springframework.data.redis.cache.RedisCacheManager;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.data.redis.serializer.GenericJackson2JsonRedisSerializer;
import org.springframework.data.redis.serializer.RedisSerializationContext;
import org.springframework.data.redis.serializer.StringRedisSerializer;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;

/**
 * 缓存配置：把 Spring Cache 抽象落到 Redis 上（对应课程第 4-6 周"缓存机制"）。
 *
 * <p>设计要点（答辩口径）：</p>
 * <ul>
 *   <li><b>读多写少才缓存</b>：仓库/货物字典几乎不变、读取频繁，适合缓存；订单、库存这种频繁变更的流水数据不缓存；
 *       看板是"重聚合查询"，数据实时性要求不高，也适合短缓存。</li>
 *   <li><b>TTL 与一致性的权衡</b>：TTL 越短，脏数据窗口越小，但 DB 压力越大；TTL 越长，命中率高，但数据延迟大。
 *       字典数据 10 分钟足够（写操作还会通过 @CacheEvict 主动失效）；看板只要求"60 秒内最终一致"，所以用 60 秒。</li>
 *   <li><b>缓存降级</b>：Redis 不可用时由 {@link CacheErrorHandler} 记录 warn 后忽略异常，
 *       业务继续查库返回，不会因为缓存故障让接口 500。</li>
 * </ul>
 */
@Configuration
@EnableCaching
public class CacheConfig implements CachingConfigurer {

    private static final Logger log = LoggerFactory.getLogger(CacheConfig.class);

    /** 默认缓存过期时间：10 分钟（字典类数据读多写少） */
    private static final Duration DEFAULT_TTL = Duration.ofMinutes(10);

    /** 看板缓存过期时间：60 秒（重聚合查询，允许短时间延迟） */
    private static final Duration DASHBOARD_TTL = Duration.ofSeconds(60);

    /**
     * RedisCacheManager：统一 key/value 序列化方式，并按 cache 名配置不同的 TTL。
     * 注意：这里的 cache 名必须与各 Service 上 @Cacheable/@CacheEvict 的 cacheNames 逐字一致，
     * 否则会落到默认 TTL（10 分钟）。
     *
     * @param connectionFactory Spring Boot 自动配置的 Lettuce 连接工厂
     */
    @Bean
    public RedisCacheManager cacheManager(RedisConnectionFactory connectionFactory) {
        // 默认配置：未单独列出的 cache 名统一走 10 分钟
        RedisCacheConfiguration defaultCacheConfig = buildCacheConfig(DEFAULT_TTL);

        Map<String, RedisCacheConfiguration> initialCacheConfigurations = new HashMap<>();
        // 字典缓存：仓库/货物数据读多写少，10 分钟；写操作由 Service 上的 @CacheEvict 主动失效
        initialCacheConfigurations.put("dict:warehouse", buildCacheConfig(DEFAULT_TTL));
        initialCacheConfigurations.put("dict:goods", buildCacheConfig(DEFAULT_TTL));
        // 看板缓存：每周出入库、货物数量、温湿度、仓库容量都是重聚合查询，60 秒延迟可接受；
        // 目前写操作不做主动失效，依赖 TTL 自动过期（后续可在出入库/质检等写操作里按需 evict）
        initialCacheConfigurations.put("dash:weekly", buildCacheConfig(DASHBOARD_TTL));
        initialCacheConfigurations.put("dash:goodsQty", buildCacheConfig(DASHBOARD_TTL));
        initialCacheConfigurations.put("dash:tempHumidity", buildCacheConfig(DASHBOARD_TTL));
        initialCacheConfigurations.put("dash:capacity", buildCacheConfig(DASHBOARD_TTL));

        return RedisCacheManager.builder(connectionFactory)
                .cacheDefaults(defaultCacheConfig)
                .withInitialCacheConfigurations(initialCacheConfigurations)
                .build();
    }

    /**
     * 构造带统一序列化方式和指定 TTL 的缓存配置。
     *
     * @param ttl 该 cache 的过期时间
     */
    private RedisCacheConfiguration buildCacheConfig(Duration ttl) {
        return RedisCacheConfiguration.defaultCacheConfig()
                // key 用纯字符串序列化，redis-cli 里可读性好（形如 dict:warehouse::all）
                .serializeKeysWith(RedisSerializationContext.SerializationPair
                        .fromSerializer(new StringRedisSerializer()))
                // value 用 Jackson JSON 序列化，并带 @class 类型信息，能还原 ArrayList、Map 等复杂对象
                .serializeValuesWith(RedisSerializationContext.SerializationPair
                        .fromSerializer(new GenericJackson2JsonRedisSerializer()))
                .entryTtl(ttl)
                // 不缓存 null 值：避免把"查不到"的结果也缓存起来（缓存穿透的兜底之一）
                .disableCachingNullValues();
    }

    /**
     * 缓存异常处理器：实现"缓存降级"。
     *
     * <p>Redis 连接失败、序列化异常等缓存侧故障只记录 warn 日志，不向业务抛异常：
     * @Cacheable 方法回落为查库，@CacheEvict 方法继续执行，保证缓存故障不影响接口可用性。
     * 这也是答辩里"缓存降级/故障隔离"的落点。</p>
     */
    @Override
    public CacheErrorHandler errorHandler() {
        return new CacheErrorHandler() {
            @Override
            public void handleCacheGetError(RuntimeException exception, Cache cache, Object key) {
                log.warn("缓存读取失败，已降级为直接查库：cache={}, key={}, 原因={}",
                        cache.getName(), key, exception.getMessage());
            }

            @Override
            public void handleCachePutError(RuntimeException exception, Cache cache, Object key, Object value) {
                log.warn("缓存写入失败，已忽略：cache={}, key={}, 原因={}",
                        cache.getName(), key, exception.getMessage());
            }

            @Override
            public void handleCacheEvictError(RuntimeException exception, Cache cache, Object key) {
                log.warn("缓存删除失败，已忽略（等待 TTL 自动过期）：cache={}, key={}, 原因={}",
                        cache.getName(), key, exception.getMessage());
            }

            @Override
            public void handleCacheClearError(RuntimeException exception, Cache cache) {
                log.warn("缓存清空失败，已忽略：cache={}, 原因={}",
                        cache.getName(), exception.getMessage());
            }
        };
    }
}
