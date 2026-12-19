package com.neuedu.pmf.util;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

import static org.junit.jupiter.api.Assertions.*;

/**
 * AesUtil 单元测试（新系统 PMF_WMS 新增的核心安全模块）
 *
 * 覆盖准则：方法覆盖 / 语句覆盖 / 分支覆盖 / 条件覆盖 / 异常覆盖
 * 被测方法：AesUtil.decrypt(String)
 *
 * 被测代码分支（见 AesUtil.java）：
 *   1) encryptedBase64 == null              -> 直接返回 null
 *   2) encryptedBase64 为空串 ""            -> 直接返回 null
 *   3) 合法密文 Base64(IV + ciphertext)     -> 解密成功，返回明文
 *   4) 非法 Base64 字符串                   -> 解码抛 IllegalArgumentException -> catch -> null
 *   5) 解码后长度不足 16 字节（无 IV）      -> 数组运算抛异常 -> catch -> null
 *   6) 密文/IV 被篡改（填充校验失败）        -> doFinal 抛 BadPaddingException -> catch -> null
 *
 * 说明：AesUtil 与前端 crypto.js 约定密文格式为 Base64(IV(16字节) + 密文)，
 *      因此测试中先用同样的密钥和固定 IV 构造密文，再调用 decrypt 验证。
 */
class AesUtilTest {

    /** 与 AesUtil 中保持一致的 32 字节密钥 */
    private static final String AES_KEY = "PMF-WMS-AES-Key-2026!!SecretKey#";
    private static final String ALGORITHM = "AES/CBC/PKCS5Padding";
    /** 固定 IV，保证每次构造的密文可复现（真实环境中 IV 是随机的） */
    private static final byte[] FIXED_IV = "0123456789abcdef".getBytes(StandardCharsets.UTF_8);

    /**
     * 测试辅助：按 AesUtil 约定的格式构造合法的 Base64(IV + 密文)
     * 使用固定 IV + 与 AesUtil 相同的密钥，等价于前端 crypto.js 的加密过程
     */
    private String encryptLikeFrontend(String plainText) throws Exception {
        Cipher cipher = Cipher.getInstance(ALGORITHM);
        SecretKeySpec keySpec = new SecretKeySpec(AES_KEY.getBytes(StandardCharsets.UTF_8), "AES");
        cipher.init(Cipher.ENCRYPT_MODE, keySpec, new IvParameterSpec(FIXED_IV));
        byte[] ciphertext = cipher.doFinal(plainText.getBytes(StandardCharsets.UTF_8));

        byte[] combined = new byte[FIXED_IV.length + ciphertext.length];
        System.arraycopy(FIXED_IV, 0, combined, 0, FIXED_IV.length);
        System.arraycopy(ciphertext, 0, combined, FIXED_IV.length, ciphertext.length);
        return Base64.getEncoder().encodeToString(combined);
    }

    // ---------- 分支 1：入参为 null ----------
    @Test
    @DisplayName("decrypt(null) 应返回 null")
    void decryptShouldReturnNullWhenInputNull() {
        assertNull(AesUtil.decrypt(null));
    }

    // ---------- 分支 2：入参为空串 ----------
    @Test
    @DisplayName("decrypt(\"\") 应返回 null")
    void decryptShouldReturnNullWhenInputEmpty() {
        assertNull(AesUtil.decrypt(""));
    }

    // ---------- 分支 3：正常路径（正向用例） ----------
    @Test
    @DisplayName("合法密文应能正确解密出明文")
    void decryptShouldReturnPlainTextWhenCiphertextValid() throws Exception {
        String plain = "123456";
        String encrypted = encryptLikeFrontend(plain);

        assertEquals(plain, AesUtil.decrypt(encrypted));
    }

    // 条件覆盖补充：中文/特殊字符同样应能正确往返
    @Test
    @DisplayName("含中文的密码应能正确往返解密")
    void decryptShouldSupportNonAsciiPlainText() throws Exception {
        String plain = "密码Abc@2026";
        assertEquals(plain, AesUtil.decrypt(encryptLikeFrontend(plain)));
    }

    // ---------- 分支 4：非法 Base64 ----------
    @Test
    @DisplayName("非法 Base64 字符串应返回 null（不抛异常）")
    void decryptShouldReturnNullWhenNotBase64() {
        assertNull(AesUtil.decrypt("###not-base64###"));
    }

    // ---------- 分支 5：长度不足 16 字节（缺少 IV） ----------
    @Test
    @DisplayName("密文长度不足 16 字节应返回 null（缺少 IV）")
    void decryptShouldReturnNullWhenTooShort() {
        String shortCipher = Base64.getEncoder().encodeToString(new byte[8]);
        assertNull(AesUtil.decrypt(shortCipher));
    }

    // ---------- 分支 6：密文被篡改 / 密钥不匹配 ----------
    @Test
    @DisplayName("密文被篡改应返回 null（填充校验失败）")
    void decryptShouldReturnNullWhenCiphertextTampered() {
        // 构造 Base64(IV + 16 字节全 0 的假密文)：IV 正确但密文不合法 -> BadPaddingException
        byte[] fake = new byte[FIXED_IV.length + 16];
        System.arraycopy(FIXED_IV, 0, fake, 0, FIXED_IV.length);
        String fakeCipher = Base64.getEncoder().encodeToString(fake);

        assertNull(AesUtil.decrypt(fakeCipher));
    }
}
