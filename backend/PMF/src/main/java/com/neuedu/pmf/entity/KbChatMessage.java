package com.neuedu.pmf.entity;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

/**
 * 知识库问答记录（阶段2 任务2/3）
 * 对应表 kb_chat_message，citations 以 JSON 字符串存储
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
public class KbChatMessage {
    private Long msgId;
    private Integer userId;
    private Long kbId;
    private String sessionId;
    private String role;
    private String content;
    private String citations;
    private String mode;
    private LocalDateTime createdAt;
}
