package com.neuedu.pmf.vo;

import lombok.Data;

import java.util.List;
import java.util.Map;

/**
 * POST /kb/{kbId}/chat 请求体
 */
@Data
public class KbChatRequest {
    private String question;
    /** rag | graph，默认 rag */
    private String mode;
    /** [{"role":"user","content":"..."}] */
    private List<Map<String, Object>> history;
    /** 可选，前端会话标识；为空时服务端生成 */
    private String sessionId;
}
