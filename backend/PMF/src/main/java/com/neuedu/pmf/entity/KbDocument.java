package com.neuedu.pmf.entity;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

/**
 * 知识库文档（阶段2 任务2/3-RAG/GraphRAG）
 * 对应表 kb_document
 * status: 0处理中 1可用 2失败；graph_status: 0处理中 1成功 2失败
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
public class KbDocument {
    private Long docId;
    private Long kbId;
    private Integer userId;
    private String filename;
    private String fileType;
    private Long fileSize;
    private String storagePath;
    private String sha256;
    private Integer status;
    private Integer chunkCount;
    private Integer charCount;
    private Integer graphStatus;
    private String errorMsg;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
