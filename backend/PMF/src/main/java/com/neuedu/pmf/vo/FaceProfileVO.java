package com.neuedu.pmf.vo;

import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/**
 * 管理端人脸列表 VO（脱敏：不含图片、向量）
 */
@Data
public class FaceProfileVO {
    private Integer userId;
    private String username;
    private String realName;
    private String position;
    private Integer status;
    private Integer templateVersion;
    private BigDecimal qualityScore;
    private LocalDateTime updatedAt;
}
