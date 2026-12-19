package com.neuedu.pmf.vo;

import lombok.Data;

/**
 * POST /kb/{kbId}/chat 响应体（由 ResultData.data 携带）
 * answer/provider/citations 来自 rag-service，graph 为 graph-service 检索结果
 */
@Data
public class KbChatResponse {
    private String answer;
    private String provider;
    private Object citations;
    private Object graph;
    private String mode;
    private String sessionId;
}
