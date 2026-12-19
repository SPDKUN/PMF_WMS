package com.neuedu.pmf.entity;

import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/**
 * 人脸档案（基础版：仅存元数据，模板向量由 Python 人脸服务保存）
 */
@Data
public class FaceProfile {
    private Integer userId;
    private Integer status;          // 1启用 0停用
    private String algoVersion;      // sface-2021dec
    private Integer templateVersion; // 每次重新录入 +1
    private BigDecimal qualityScore; // 0-100
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
