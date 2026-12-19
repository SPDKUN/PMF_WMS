package com.neuedu.pmf.entity;

import lombok.Data;
import java.time.LocalDateTime;

/**
 * AI Agent 任务会话。
 * 一条记录对应一次"用户向AI布置任务"的对话；slots/messages/result 用 JSON 保存。
 */
@Data
public class AgentTask {
    private Long taskId;
    private Integer userId;
    private String action;      // CREATE_BATCH
    private String status;      // collecting / ready / executed / cancelled
    private String title;
    private String slotsJson;
    private String messagesJson;
    private String resultJson;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
