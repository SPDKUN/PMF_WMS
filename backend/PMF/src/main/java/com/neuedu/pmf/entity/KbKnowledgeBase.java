package com.neuedu.pmf.entity;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

/**
 * 知识库（阶段2 任务2/3-RAG/GraphRAG）
 * 对应表 kb_knowledge_base
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
public class KbKnowledgeBase {
    private Long kbId;
    private Integer userId;
    private String name;
    private String description;
    private Integer isSystem;
    private Integer docCount;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
