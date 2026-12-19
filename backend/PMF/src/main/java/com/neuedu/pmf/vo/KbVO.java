package com.neuedu.pmf.vo;

import lombok.Data;

import java.time.LocalDateTime;

/**
 * 知识库列表/详情 VO（字段名与前端约定一致：camelCase）
 */
@Data
public class KbVO {
    private Long kbId;
    private Integer userId;
    private String name;
    private String description;
    private Integer isSystem;
    private Integer docCount;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
