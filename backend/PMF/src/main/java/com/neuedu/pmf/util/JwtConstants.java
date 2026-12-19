package com.neuedu.pmf.util;

/**
 * JWT常量类：统一管理JWT配置参数
 *
 * 安全整改说明（课程 4.18）：
 *   签名密钥与过期时间支持通过环境变量覆盖，源码中只保留“本机开发默认值”，生产环境必须外置：
 *     JWT_SECRET       JWT 签名密钥（长度建议 ≥ 32 字节；当前默认值 52 字节，JJWT 会据此选择 HS384）
 *     JWT_EXPIRE_TIME  token 过期时间（单位：秒）
 *   本机直接运行（未设置环境变量）时使用默认值，保证课程演示可用；
 *   docker compose 部署时通过 deploy/.env 注入，不要把生产密钥提交到仓库。
 */
public class JwtConstants {

    /**
     * 开发环境默认密钥（仅本地演示用，生产环境必须通过 JWT_SECRET 环境变量外置）
     * 建议长度≥32位，可使用随机字符串生成
     */
    private static final String DEFAULT_JWT_SECRET = "health-management-backend-2026-jwt-secret-key-123456";

    /**
     * 开发环境默认过期时间（单位：秒），此处设置为2小时（7200秒）
     */
    private static final long DEFAULT_JWT_EXPIRE_TIME = 7200L;

    /**
     * JWT签名密钥：优先读取环境变量 JWT_SECRET，未配置时回退开发默认值
     * 生产环境必须外置（JWT_SECRET），否则所有环境共用同一密钥，存在越权伪造 token 风险
     */
    public static final String JWT_SECRET = resolveJwtSecret();

    /**
     * JWT过期时间（单位：秒）：优先读取环境变量 JWT_EXPIRE_TIME，未配置/非法时回退 7200 秒
     */
    public static final long JWT_EXPIRE_TIME = resolveJwtExpireTime();

    /**
     * JWT请求头名称（前端携带token的请求头）
     */
    public static final String JWT_HEADER = "Authorization";

    /**
     * JWT令牌前缀（前端需拼接：Bearer + 空格 + token）
     */
    public static final String JWT_PREFIX = "Bearer ";

    /**
     * 解析 JWT 签名密钥（环境变量优先）
     * 注意：这里使用 System.getenv 而不是 Spring @Value，是因为 JwtConstants 是纯静态常量类，
     *      在 Spring 容器启动前就可能被 JwtUtil 使用。
     */
    private static String resolveJwtSecret() {
        String secret = System.getenv("JWT_SECRET");
        if (secret != null && !secret.trim().isEmpty()) {
            return secret.trim();
        }
        return DEFAULT_JWT_SECRET;
    }

    /**
     * 解析 JWT 过期时间（环境变量优先，单位秒）
     * 非法配置（非数字 / ≤0）时不抛异常，回退默认 7200 秒，避免因环境变量写错导致启动失败
     */
    private static long resolveJwtExpireTime() {
        String value = System.getenv("JWT_EXPIRE_TIME");
        if (value != null && !value.trim().isEmpty()) {
            try {
                long seconds = Long.parseLong(value.trim());
                if (seconds > 0) {
                    return seconds;
                }
            } catch (NumberFormatException ignored) {
                // 非法数字：下面统一回退默认值（此处不打日志，保持常量类简洁；如需排查可看启动日志中的有效期）
            }
        }
        return DEFAULT_JWT_EXPIRE_TIME;
    }
}
