-- 阶段2 任务2/3：RAG 与 GraphRAG 知识库
CREATE TABLE IF NOT EXISTS kb_knowledge_base (
  kb_id       BIGINT       NOT NULL AUTO_INCREMENT,
  user_id     INT          NOT NULL COMMENT '所属用户，隔离用',
  name        VARCHAR(100) NOT NULL,
  description VARCHAR(500) DEFAULT NULL,
  is_system   TINYINT      NOT NULL DEFAULT 0 COMMENT '1=系统公共知识库',
  doc_count   INT          NOT NULL DEFAULT 0,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (kb_id),
  UNIQUE KEY uk_kb_user_name (user_id, name),
  KEY idx_kb_user (user_id),
  CONSTRAINT fk_kb_user FOREIGN KEY (user_id) REFERENCES `user` (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='知识库';

CREATE TABLE IF NOT EXISTS kb_document (
  doc_id       BIGINT       NOT NULL AUTO_INCREMENT,
  kb_id        BIGINT       NOT NULL,
  user_id      INT          NOT NULL,
  filename     VARCHAR(255) NOT NULL,
  file_type    VARCHAR(20)  DEFAULT NULL,
  file_size    BIGINT       NOT NULL DEFAULT 0,
  storage_path VARCHAR(500) NOT NULL COMMENT '非公开目录相对路径',
  sha256       CHAR(64)     DEFAULT NULL,
  status       TINYINT      NOT NULL DEFAULT 0 COMMENT '0处理中 1可用 2失败',
  chunk_count  INT          NOT NULL DEFAULT 0,
  char_count   INT          NOT NULL DEFAULT 0,
  graph_status TINYINT      NOT NULL DEFAULT 0 COMMENT '0处理中 1成功 2失败',
  error_msg    VARCHAR(500) DEFAULT NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (doc_id),
  KEY idx_doc_kb (kb_id),
  KEY idx_doc_user (user_id),
  CONSTRAINT fk_doc_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (kb_id) ON DELETE CASCADE,
  CONSTRAINT fk_doc_user FOREIGN KEY (user_id) REFERENCES `user` (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='知识库文档';

CREATE TABLE IF NOT EXISTS kb_chat_message (
  msg_id     BIGINT      NOT NULL AUTO_INCREMENT,
  user_id    INT         NOT NULL,
  kb_id      BIGINT      DEFAULT NULL,
  session_id VARCHAR(64) DEFAULT NULL,
  role       VARCHAR(16) NOT NULL COMMENT 'user/assistant',
  content    MEDIUMTEXT  NOT NULL,
  citations  JSON        DEFAULT NULL,
  mode       VARCHAR(16) DEFAULT 'rag',
  created_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (msg_id),
  KEY idx_msg_user_time (user_id, created_at),
  KEY idx_msg_kb (kb_id),
  CONSTRAINT fk_msg_user FOREIGN KEY (user_id) REFERENCES `user` (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='知识库问答记录';
