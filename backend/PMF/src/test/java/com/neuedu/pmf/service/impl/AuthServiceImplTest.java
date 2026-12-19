package com.neuedu.pmf.service.impl;

import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.mapper.UserMapper;
import com.neuedu.pmf.util.RedisUtil;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;

import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/**
 * AuthServiceImpl 单元测试（新系统 PMF_WMS 版本：BCrypt 密码校验 + Redis 缓存降级）
 *
 * 覆盖准则：方法覆盖 / 语句覆盖 / 分支覆盖 / 条件覆盖 / 异常覆盖
 * 被测方法：login(String username, String password)
 *
 * 被测代码的关键判定（见 AuthServiceImpl.java 第 26 行）：
 *   if (user != null && encoder.matches(password, user.getPassword()))
 * 这是一个“短路与”复合条件，需要 3 组用例才能覆盖完整：
 *   1) user == null                      -> 条件 1 为假（短路，不执行条件 2）-> 返回 null
 *   2) user != null 且密码不匹配          -> 条件 1 为真、条件 2 为假      -> 返回 null
 *   3) user != null 且密码匹配            -> 条件 1、2 均为真              -> 返回 user
 *      3.1) Redis 写入成功（正常）
 *      3.2) Redis 抛异常（catch 降级，登录不受影响）-> 仍返回 user
 *
 * 说明：UserMapper、RedisUtil 均用 Mockito mock，测试不依赖真实 MySQL / Redis；
 *      BCryptPasswordEncoder 使用真实实现，保证密码匹配逻辑与生产一致。
 */
@ExtendWith(MockitoExtension.class)
class AuthServiceImplTest {

    @Mock
    private UserMapper userMapper;

    @Mock
    private RedisUtil redisUtil;

    @InjectMocks
    private AuthServiceImpl authService;

    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();
    private User mockUser;

    @BeforeEach
    void setUp() {
        mockUser = new User();
        mockUser.setUser_id(1);
        mockUser.setUsername("admin");
        // 数据库中存的是 BCrypt 密文，这里生成与明文 "123456" 对应的密文
        mockUser.setPassword(encoder.encode("123456"));
    }

    // ---------- 分支 3.1：用户存在 + 密码正确 + Redis 正常 ----------
    @Test
    @DisplayName("用户名密码正确时应返回用户，并写入 Redis 缓存")
    void loginShouldReturnUserAndCacheWhenCredentialsValid() {
        when(userMapper.findByUsername("admin")).thenReturn(mockUser);

        User result = authService.login("admin", "123456");

        assertNotNull(result);
        assertEquals("admin", result.getUsername());
        // 验证缓存写入：key=username_admin，30 分钟过期
        verify(redisUtil).set(eq("username_admin"), eq(mockUser), eq(30L), eq(TimeUnit.MINUTES));
    }

    // ---------- 分支 1：用户不存在（条件 1 为假，短路） ----------
    @Test
    @DisplayName("用户不存在时应返回 null，且不写缓存")
    void loginShouldReturnNullWhenUserNotFound() {
        when(userMapper.findByUsername("nobody")).thenReturn(null);

        assertNull(authService.login("nobody", "123456"));
        verify(redisUtil, never()).set(anyString(), any(), anyLong(), any(TimeUnit.class));
    }

    // ---------- 分支 2：用户存在但密码错误（条件 2 为假） ----------
    @Test
    @DisplayName("密码错误时应返回 null，且不写缓存")
    void loginShouldReturnNullWhenPasswordMismatch() {
        when(userMapper.findByUsername("admin")).thenReturn(mockUser);

        assertNull(authService.login("admin", "wrong-password"));
        verify(redisUtil, never()).set(anyString(), any(), anyLong(), any(TimeUnit.class));
    }

    // ---------- 分支 3.2：Redis 抛异常 -> 降级，不影响登录 ----------
    @Test
    @DisplayName("Redis 异常时应降级返回用户（不影响登录）")
    void loginShouldReturnUserEvenWhenRedisFails() {
        when(userMapper.findByUsername("admin")).thenReturn(mockUser);
        doThrow(new RuntimeException("redis down")).when(redisUtil)
                .set(anyString(), any(), anyLong(), any(TimeUnit.class));

        User result = authService.login("admin", "123456");

        assertNotNull(result);
        assertEquals("admin", result.getUsername());
    }
}
