package com.neuedu.pmf.vo;

import lombok.Data;

/**
 * 当前用户所有知识库聚合概览（高级契约 v2），用于 AI 能力中心首页。
 */
@Data
public class KbOverviewVO {
    private Integer kbCount = 0;
    private Long docCount = 0L;
    private Long chunkCount = 0L;
    private Long charCount = 0L;
    private Integer entityCount = 0;
    private Integer relationCount = 0;
    private Integer queryCount = 0;
}
