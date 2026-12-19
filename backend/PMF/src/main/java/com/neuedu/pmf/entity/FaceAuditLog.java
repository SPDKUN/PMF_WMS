package com.neuedu.pmf.entity;

import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/**
 * 人脸操作审计日志（只追加，不记录图片/向量/密码）
 */
@Data
public class FaceAuditLog {
    private Long logId;
    private Integer userId;     // 被操作人
    private Integer actorId;    // 操作人
    private String action;      // REGISTER/LOGIN/UPDATE/DELETE/ADMIN_DELETE
    private Integer result;     // 1成功 0失败
    private Integer failCode;
    private BigDecimal score;
    private String ip;
    private String userAgent;
    private LocalDateTime createdAt;
}
