package com.neuedu.pmf.service.impl;

import com.neuedu.pmf.entity.User;
import com.neuedu.pmf.mapper.UserMapper;
import com.neuedu.pmf.service.AuthService;
import com.neuedu.pmf.util.RedisUtil;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Service;

import java.util.concurrent.TimeUnit;

@Slf4j
@Service
public class AuthServiceImpl implements AuthService {

    /** 登录用户缓存 key 前缀：完整 key 形如 username_admin */
    private static final String LOGIN_CACHE_PREFIX = "username_";

    /** 登录用户缓存有效期（分钟）：30 分钟后过期，下次登录重新查库 */
    private static final long LOGIN_CACHE_TIMEOUT_MINUTES = 30L;

    @Autowired
    private UserMapper userMapper;

    @Autowired
    private RedisUtil redisUtil;

    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();

    @Override
    public User login(String username, String password) {
        String redisKey = LOGIN_CACHE_PREFIX + username;

        // 第一步：先读缓存。命中且 BCrypt 校验通过，直接返回缓存用户，不再查库
        // （把高频的"重复登录/会话读取"挡在 DB 之外，这是缓存的核心价值）
        User cachedUser = getCachedUser(redisKey);
        if (cachedUser != null && encoder.matches(password, cachedUser.getPassword())) {
            return cachedUser;
        }

        // 第二步：缓存未命中（或缓存里的密码已改导致校验失败）时回源查库
        User user = userMapper.findByUsername(username);
        if (user != null && encoder.matches(password, user.getPassword())) {
            // 第三步：校验通过后写缓存，保留原有 30 分钟 TTL。
            // 缓存写入失败只打印日志，不影响本次登录（缓存降级：缓存不可用不能拖垮登录主流程）
            try {
                redisUtil.set(redisKey, user, LOGIN_CACHE_TIMEOUT_MINUTES, TimeUnit.MINUTES);
            } catch (Exception e) {
                log.warn("Redis cache write failed (does not affect login): {}", e.getMessage());
            }
            return user;
        }
        return null;
    }

    /**
     * 从 Redis 读取登录用户；Redis 不可用、数据损坏时返回 null，由调用方降级为查库。
     *
     * <p>读取分两步，兼容本项目现有的两种 value 序列化方式：</p>
     * <ol>
     *   <li>先按 User 类型反序列化（{@code redisUtil.get(key, User.class)}，适用于值以 JSON 字符串存储的情况）；</li>
     *   <li>读不到时再按 Object 读取并做类型判断（RedisConfig 里的 Jackson2JsonRedisSerializer 开启了
     *       default typing，值会直接反序列化成 User 对象）。</li>
     * </ol>
     * 两种方式都读不到视为缓存未命中；整个过程抛出的异常都在这里吞掉，不影响登录。
     */
    private User getCachedUser(String redisKey) {
        try {
            User cached = redisUtil.get(redisKey, User.class);
            if (cached != null) {
                return cached;
            }
            Object raw = redisUtil.get(redisKey);
            if (raw instanceof User) {
                return (User) raw;
            }
        } catch (Exception e) {
            log.warn("Redis cache read failed (does not affect login): {}", e.getMessage());
        }
        return null;
    }
}
