package com.neuedu.pmf.util;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuedu.pmf.entity.User;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/**
 * RedisUtil 单元测试（基于 Mockito 隔离 RedisTemplate / ObjectMapper）
 * 覆盖准则：方法、语句、分支、条件覆盖
 * 重点覆盖：参数校验抛异常分支、get 反序列化成功/失败/空值降级分支、buildKey 静态方法
 */
@ExtendWith(MockitoExtension.class)
class RedisUtilTest {

    @Mock
    private RedisTemplate<String, Object> redisTemplate;

    @Mock
    private ValueOperations<String, Object> valueOperations;

    @Mock
    private ObjectMapper objectMapper;

    @InjectMocks
    private RedisUtil redisUtil;

    @BeforeEach
    void setUp() {
        // 部分用例在参数校验处提前抛异常，不会用到 opsForValue，
        // 用 lenient 避免 Mockito 严格模式报 UnnecessaryStubbingException
        lenient().when(redisTemplate.opsForValue()).thenReturn(valueOperations);
    }

    // ========== set(String, Object) ==========

    @Test
    void set_shouldThrowWhenKeyNull() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.set(null, "v"));
    }

    @Test
    void set_shouldThrowWhenKeyEmpty() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.set("", "v"));
    }

    @Test
    void set_shouldCallTemplateWhenKeyValid() {
        redisUtil.set("k", "v");
        verify(valueOperations).set("k", "v");
    }

    // ========== set(String, Object, long, TimeUnit) ==========

    @Test
    void setWithTimeoutUnit_shouldThrowWhenKeyNull() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.set(null, "v", 10, TimeUnit.SECONDS));
    }

    // 分支覆盖：timeout < 0 抛异常（条件覆盖的 false 分支）
    @Test
    void setWithTimeoutUnit_shouldThrowWhenTimeoutNegative() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.set("k", "v", -1, TimeUnit.SECONDS));
    }

    @Test
    void setWithTimeoutUnit_shouldCallTemplateWhenValid() {
        redisUtil.set("k", "v", 30, TimeUnit.MINUTES);
        verify(valueOperations).set("k", "v", 30, TimeUnit.MINUTES);
    }

    // ========== set(String, Object, long) ==========

    @Test
    void setWithTimeoutSeconds_shouldThrowWhenKeyEmpty() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.set("", "v", 30));
    }

    @Test
    void setWithTimeoutSeconds_shouldThrowWhenNegative() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.set("k", "v", -5));
    }

    @Test
    void setWithTimeoutSeconds_shouldDefaultToSeconds() {
        redisUtil.set("k", "v", 60);
        verify(valueOperations).set("k", "v", 60, TimeUnit.SECONDS);
    }

    // ========== get(String) ==========

    @Test
    void get_shouldThrowWhenKeyNull() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.get(null));
    }

    @Test
    void get_shouldThrowWhenKeyEmpty() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.get(""));
    }

    @Test
    void get_shouldReturnValue() {
        when(valueOperations.get("k")).thenReturn("hello");
        assertEquals("hello", redisUtil.get("k"));
    }

    // ========== get(String, Class<T>) 泛型 ==========

    // 条件覆盖：key 为 null -> StrUtil.isBlank 为真 -> 返回 null（覆盖第一行 if）
    @Test
    void getTyped_shouldReturnNullWhenKeyNull() {
        assertNull(redisUtil.get(null, String.class));
    }

    // 条件覆盖：key 为空白字符串 -> 返回 null
    @Test
    void getTyped_shouldReturnNullWhenKeyBlank() {
        assertNull(redisUtil.get("   ", String.class));
    }

    // 分支覆盖：key 合法但 redis 中无值（json 为空）-> 返回 null（第二个 if）
    @Test
    void getTyped_shouldReturnNullWhenJsonBlank() {
        when(valueOperations.get("k")).thenReturn("");
        assertNull(redisUtil.get("k", String.class));
    }

    // 正常分支：json 反序列化成功返回对象
    @Test
    void getTyped_shouldReturnDeserializedObject() throws Exception {
        when(valueOperations.get("k")).thenReturn("{\"name\":\"x\"}");
        // 使用 doReturn 形式，避免内联调用 readValue 触发受检异常处理检查
        doReturn(new User()).when(objectMapper).readValue("{\"name\":\"x\"}", User.class);
        assertNotNull(redisUtil.get("k", User.class));
    }

    // 异常覆盖：readValue 抛 JsonProcessingException（Jackson 在反序列化失败时抛出的未受检异常，
    // 其父类链为 RuntimeException -> Exception，故被第二个 catch(Exception) 捕获）-> 返回 null。
    // 说明：被测代码第一个 catch(IOException) 在本项目使用的 Jackson 2.x 下不可达，
    // 因为 ObjectMapper.readValue 自 Jackson 2.9 起已不再 throws 受检 IOException，
    // 而是抛出未受检的 JsonProcessingException（RuntimeException 子类）。该 catch 为防御性代码。
    @Test
    void getTyped_shouldReturnNullOnJsonProcessingException() throws Exception {
        when(valueOperations.get("k")).thenReturn("bad");
        RuntimeException jacksonEx = new RuntimeException("boom (simulated Jackson JsonProcessingException)");
        doThrow(jacksonEx).when(objectMapper).readValue("bad", User.class);
        assertNull(redisUtil.get("k", User.class));
    }

    // 异常覆盖：readValue 抛其他 RuntimeException -> 命中第二个 catch(Exception) -> 返回 null
    @Test
    void getTyped_shouldReturnNullOnOtherException() throws Exception {
        when(valueOperations.get("k")).thenReturn("bad");
        doThrow(new RuntimeException("type error")).when(objectMapper).readValue("bad", User.class);
        assertNull(redisUtil.get("k", User.class));
    }

    // ========== delete ==========

    @Test
    void delete_shouldThrowWhenKeyNull() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.delete(null));
    }

    @Test
    void delete_shouldReturnTrueWhenDeleted() {
        when(redisTemplate.delete("k")).thenReturn(true);
        assertTrue(redisUtil.delete("k"));
    }

    // 分支覆盖：redisTemplate.delete 返回 false -> Boolean.TRUE.equals -> false
    @Test
    void delete_shouldReturnFalseWhenNotDeleted() {
        when(redisTemplate.delete("k")).thenReturn(false);
        assertFalse(redisUtil.delete("k"));
    }

    // 分支覆盖：redisTemplate.delete 返回 null -> Boolean.TRUE.equals -> false
    @Test
    void delete_shouldReturnFalseWhenNull() {
        when(redisTemplate.delete("k")).thenReturn(null);
        assertFalse(redisUtil.delete("k"));
    }

    // ========== exists ==========

    @Test
    void exists_shouldThrowWhenKeyEmpty() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.exists(""));
    }

    @Test
    void exists_shouldReturnTrueWhenHasKey() {
        when(redisTemplate.hasKey("k")).thenReturn(true);
        assertTrue(redisUtil.exists("k"));
    }

    @Test
    void exists_shouldReturnFalseWhenNoKey() {
        when(redisTemplate.hasKey("k")).thenReturn(false);
        assertFalse(redisUtil.exists("k"));
    }

    // ========== expire ==========

    @Test
    void expire_shouldThrowWhenKeyNull() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.expire(null, 10, TimeUnit.SECONDS));
    }

    @Test
    void expire_shouldThrowWhenTimeoutNegative() {
        assertThrows(IllegalArgumentException.class, () -> redisUtil.expire("k", -1, TimeUnit.SECONDS));
    }

    @Test
    void expire_shouldReturnTrue() {
        when(redisTemplate.expire("k", 10, TimeUnit.SECONDS)).thenReturn(true);
        assertTrue(redisUtil.expire("k", 10, TimeUnit.SECONDS));
    }

    @Test
    void expire_shouldReturnFalseWhenNull() {
        when(redisTemplate.expire("k", 10, TimeUnit.SECONDS)).thenReturn(null);
        assertFalse(redisUtil.expire("k", 10, TimeUnit.SECONDS));
    }

    // ========== buildKey 静态方法 ==========

    @Test
    void buildKey_shouldFormatWithPrefixAndId() {
        assertEquals("pmf:user:1", RedisUtil.buildKey("user", 1L));
    }

    @Test
    void buildKey_shouldFormatWithNullId() {
        assertEquals("pmf:order:null", RedisUtil.buildKey("order", null));
    }
}
