package com.neuedu.pmf.util;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

/**
 * AES-256-CBC 解密工具
 * 与前端的 crypto.js 配合使用，解密前端加密后的密码。
 *
 * 密文格式：Base64( IV(16字节) + 密文 )
 * 解密时先从 Base64 解码，分离前 16 字节作为 IV，剩余为密文。
 *
 * 安全整改说明（课程 4.18）：
 *   密钥支持通过环境变量 AES_SECRET_KEY 覆盖（长度必须为 16/24/32 字节，对应 AES-128/192/256 密钥），
 *   未配置或长度非法时回退开发默认值并打印告警（不抛异常，避免因环境变量配错导致应用启动失败）。
 *   注意：前端 crypto.js 中内置的密钥必须与后端保持一致，生产环境必须通过环境变量外置。
 */
public class AesUtil {

    /**
     * 日志：显式声明为第一个静态字段，保证静态初始化阶段（解析密钥）打印告警时 logger 已就绪
     */
    private static final Logger log = LoggerFactory.getLogger(AesUtil.class);

    /**
     * 开发环境默认密钥（32 字节 = AES-256，仅本地演示用，生产必须通过 AES_SECRET_KEY 环境变量外置）
     */
    private static final String DEFAULT_AES_KEY = "PMF-WMS-AES-Key-2026!!SecretKey#"; // 32 字节

    /**
     * 实际使用的 AES 密钥：优先环境变量 AES_SECRET_KEY，长度非法/未配置时回退默认密钥
     */
    private static final String AES_KEY = resolveAesKey();

    private static final String ALGORITHM = "AES/CBC/PKCS5Padding";

    /**
     * 解析 AES 密钥（环境变量优先）
     * 注意：AesUtil 是纯静态工具类，被 Controller 直接静态调用，因此这里用 System.getenv 而不是 Spring @Value
     */
    private static String resolveAesKey() {
        String envKey = System.getenv("AES_SECRET_KEY");
        if (envKey != null && !envKey.isEmpty()) {
            // 按 UTF-8 字节数校验，AES 只接受 16/24/32 字节的密钥
            int keyLength = envKey.getBytes(StandardCharsets.UTF_8).length;
            if (keyLength == 16 || keyLength == 24 || keyLength == 32) {
                return envKey;
            }
            log.warn("[AesUtil] 环境变量 AES_SECRET_KEY 长度非法（当前 {} 字节，要求 16/24/32 字节），已回退开发默认密钥；"
                    + "请检查 AES_SECRET_KEY 配置，并与前端 crypto.js 中的密钥保持一致", keyLength);
        }
        return DEFAULT_AES_KEY;
    }

    /**
     * 解密前端传来的 AES 密文
     * @param encryptedBase64 Base64 编码的密文（含 IV）
     * @return 明文密码，解密失败返回 null
     */
    public static String decrypt(String encryptedBase64) {
        if (encryptedBase64 == null || encryptedBase64.isEmpty()) {
            return null;
        }
        try {
            byte[] combined = Base64.getDecoder().decode(encryptedBase64);
            byte[] iv = new byte[16];
            byte[] ciphertext = new byte[combined.length - 16];
            System.arraycopy(combined, 0, iv, 0, 16);
            System.arraycopy(combined, 16, ciphertext, 0, ciphertext.length);

            SecretKeySpec keySpec = new SecretKeySpec(AES_KEY.getBytes(StandardCharsets.UTF_8), "AES");
            IvParameterSpec ivSpec = new IvParameterSpec(iv);
            Cipher cipher = Cipher.getInstance(ALGORITHM);
            cipher.init(Cipher.DECRYPT_MODE, keySpec, ivSpec);
            byte[] plaintext = cipher.doFinal(ciphertext);
            return new String(plaintext, StandardCharsets.UTF_8);
        } catch (Exception e) {
            // 只记录异常原因，不打印密文/明文等敏感信息
            log.warn("[AesUtil] AES 解密失败：{}", e.getMessage());
            return null;
        }
    }
}
