package com.neuedu.pmf.vo;

import lombok.Data;

import java.time.LocalDateTime;

/**
 * 知识库文档 VO（字段名与前端约定一致：camelCase）
 */
@Data
public class KbDocumentVO {
    private Long docId;
    private Long kbId;
    private Integer userId;
    private String filename;
    private String fileType;
    private Long fileSize;
    private Integer status;
    private Integer chunkCount;
    private Integer charCount;
    private Integer graphStatus;
    private String errorMsg;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
    /** 相对接口前缀的下载地址，前端 request.get 时自动加 /api */
    private String downloadUrl;
}
