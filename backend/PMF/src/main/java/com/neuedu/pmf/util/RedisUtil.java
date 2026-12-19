package com.neuedu.pmf.util;

import cn.hutool.core.util.StrUtil;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.stereotype.Component;


import java.util.concurrent.TimeUnit;

/**
 * Redis通用工具类：封装String类型的核心操作（基础版，后续可扩展Hash/List等）
 * @Component：标识为Spring组件，自动扫描注入
 */
@Slf4j
@Component
public class RedisUtil {
    @Autowired
    private ObjectMapper objectMapper;
    /**
     * 注入自定义配置的RedisTemplate
     */
    @Autowired
    private RedisTemplate<String, Object> redisTemplate;

    // ==================== String类型操作 ====================

    /**
     * 设置缓存（无过期时间）
     * @param key 缓存键（不可为空）
     * @param value 缓存值（可序列化对象）
     */
    public void set(String key, Object value) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        ValueOperations<String, Object> operations = redisTemplate.opsForValue();
        operations.set(key, value);
    }

    /**
     * 设置缓存（带过期时间）
     * @param key 缓存键
     * @param value 缓存值
     * @param timeout 过期时间
     * @param unit 时间单位（如TimeUnit.MINUTES）
     */
    public void set(String key, Object value, long timeout, TimeUnit unit) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        if (timeout < 0) {
            throw new IllegalArgumentException("过期时间不能为负数");
        }
        ValueOperations<String, Object> operations = redisTemplate.opsForValue();
        operations.set(key, value, timeout, unit);
    }

    /**
     * 设置缓存（带过期时间）
     * @param key 缓存键
     * @param value 缓存值
     * @param timeout 过期时间
     */
    public void set(String key, Object value, long timeout) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        if (timeout < 0) {
            throw new IllegalArgumentException("过期时间不能为负数");
        }
        ValueOperations<String, Object> operations = redisTemplate.opsForValue();
        operations.set(key, value, timeout, TimeUnit.SECONDS);
    }

    /**
     * 获取缓存
     * @param key 缓存键
     * @return 缓存值（返回Object，需自行强转）
     */
    public Object get(String key) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        ValueOperations<String, Object> operations = redisTemplate.opsForValue();
        return operations.get(key);
    }

    /**
     * 获取缓存并转换为指定类型（兼容两种 Redis value 序列化方式）
     *
     * <p>本项目 RedisConfig 使用 Jackson2JsonRedisSerializer + default typing，
     * 取出的值可能已经是目标类型对象（而非 JSON 字符串）；若继续按 String 强转会抛
     * ClassCastException，因此这里先判断是否已是目标类型，再兼容 JSON 字符串与 Map 转换。</p>
     *
     * @param key   缓存键
     * @param clazz 期望类型
     * @return 转换后的对象；键不存在、类型无法转换或 Redis 异常时返回 null（由调用方降级查库）
     */
    public <T> T get(String key, Class<T> clazz) {
        if (StrUtil.isBlank(key) || clazz == null) {
            return null;
        }
        try {
            ValueOperations<String, Object> operations = redisTemplate.opsForValue();
            Object value = operations.get(key);
            if (value == null) {
                return null;
            }

            // 情况1：序列化器已按类型还原为对象，直接返回
            if (clazz.isInstance(value)) {
                return clazz.cast(value);
            }
            // 情况2：值以 JSON 字符串存储，按 Jackson 反序列化
            if (value instanceof String) {
                String json = (String) value;
                if (StrUtil.isBlank(json)) {
                    return null;
                }
                return objectMapper.readValue(json, clazz);
            }
            // 情况3：其它可转换结构（如 LinkedHashMap），交给 Jackson 做类型转换
            return objectMapper.convertValue(value, clazz);

        } catch (Exception e) {
            // 缓存读取/反序列化失败只记录告警，返回 null 让调用方回源查库（缓存降级）
            log.warn("缓存读取失败，key={}，目标类型={}，原因={}", key, clazz.getSimpleName(), e.getMessage());
            return null;
        }
    }


    /**
     * 删除缓存
     * @param key 缓存键
     * @return 是否删除成功
     */
    public boolean delete(String key) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        return Boolean.TRUE.equals(redisTemplate.delete(key));
    }

    /**
     * 判断缓存是否存在
     * @param key 缓存键
     * @return true=存在，false=不存在
     */
    public boolean exists(String key) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        return Boolean.TRUE.equals(redisTemplate.hasKey(key));
    }

    /**
     * 设置缓存过期时间
     * @param key 缓存键
     * @param timeout 过期时间
     * @param unit 时间单位
     * @return 是否设置成功
     */
    public boolean expire(String key, long timeout, TimeUnit unit) {
        if (key == null || key.isEmpty()) {
            throw new IllegalArgumentException("Redis缓存键不能为空");
        }
        if (timeout < 0) {
            throw new IllegalArgumentException("过期时间不能为负数");
        }
        return Boolean.TRUE.equals(redisTemplate.expire(key, timeout, unit));
    }

    /**
     * 构建缓存key
     * @param prefix 前缀
     * @param id ID
     * @return 完整key
     */
    public static String buildKey(String prefix, Long id) {
        return StrUtil.format("pmf:{}:{}", prefix, id);
    }
}