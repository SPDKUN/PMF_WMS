package com.neuedu.pmf.vo;

import lombok.Data;

import java.time.LocalDateTime;

/**
 * 知识库问答历史消息（高级契约 v2）：来自 kb_chat_message。
 */
@Data
public class KbChatMessageVO {
    private Long msgId;
    private Long kbId;
    private String sessionId;
    private String role;
    private String content;
    /** citations 以 JSON 解析后的对象返回（数组）；解析失败时回退为原始字符串 */
    private Object citations;
    private String mode;
    private LocalDateTime createdAt;
}
