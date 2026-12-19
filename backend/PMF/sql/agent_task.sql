-- AI Agent 任务会话（阶段2 个性化功能）
CREATE TABLE IF NOT EXISTS agent_task (
  task_id      BIGINT       NOT NULL AUTO_INCREMENT,
  user_id      INT          NOT NULL COMMENT '发起人',
  action       VARCHAR(32)  NOT NULL COMMENT 'CREATE_BATCH',
  status       VARCHAR(16)  NOT NULL DEFAULT 'collecting' COMMENT 'collecting/ready/executed/cancelled',
  title        VARCHAR(100) DEFAULT NULL,
  slots_json   TEXT         DEFAULT NULL COMMENT '已收集槽位 JSON',
  messages_json MEDIUMTEXT  DEFAULT NULL COMMENT '对话消息 JSON',
  result_json  TEXT         DEFAULT NULL COMMENT '执行结果 JSON',
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (task_id),
  KEY idx_agent_user (user_id, created_at),
  CONSTRAINT fk_agent_user FOREIGN KEY (user_id) REFERENCES `user` (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='AI Agent 任务会话';
