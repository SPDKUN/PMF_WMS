package com.neuedu.pmf.vo;

import lombok.Data;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 知识库统计 VO（高级契约 v2）
 * 来源：MySQL 聚合 + rag /v1/stats + graph /v1/stats，服务不可用时自动降级。
 */
@Data
public class KbStatsVO {
    private Long kbId;
    private Long docCount = 0L;
    private Long chunkCount = 0L;
    private Long charCount = 0L;
    private Integer entityCount = 0;
    private Integer relationCount = 0;
    private Integer queryCount = 0;
    private List<Map<String, Object>> docTypes = new ArrayList<>();
    /** rag-service 实际 embedding，如 bge-small-zh-v1.5 / hash-512 */
    private String embedding;
    /** rag-service 实际 LLM，如 local_http / extractive */
    private String llm;
    /** graph-service 后端，如 neo4j */
    private String graph;
}
