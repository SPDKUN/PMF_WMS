-- 人脸登录基础版：档案 + 审计（模板向量由 Python 人脸服务保存）
CREATE TABLE IF NOT EXISTS face_profile (
  user_id          INT          NOT NULL COMMENT '关联 user.user_id',
  status           TINYINT      NOT NULL DEFAULT 1 COMMENT '1启用 0停用',
  algo_version     VARCHAR(32)  NOT NULL DEFAULT 'sface-2021dec',
  template_version INT          NOT NULL DEFAULT 1 COMMENT '每次重新录入+1',
  quality_score    DECIMAL(5,2) DEFAULT NULL,
  created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  CONSTRAINT fk_face_profile_user FOREIGN KEY (user_id) REFERENCES `user` (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='人脸档案（基础版）';

CREATE TABLE IF NOT EXISTS face_audit_log (
  log_id     BIGINT       NOT NULL AUTO_INCREMENT,
  user_id    INT          DEFAULT NULL COMMENT '被操作人',
  actor_id   INT          DEFAULT NULL COMMENT '操作人',
  action     VARCHAR(24)  NOT NULL COMMENT 'REGISTER/LOGIN/UPDATE/DELETE/ADMIN_DELETE',
  result     TINYINT      NOT NULL COMMENT '1成功 0失败',
  fail_code  INT          DEFAULT NULL,
  score      DECIMAL(6,4) DEFAULT NULL,
  ip         VARCHAR(45)  DEFAULT NULL,
  user_agent VARCHAR(255) DEFAULT NULL,
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (log_id),
  KEY idx_face_audit_user_time (user_id, created_at),
  KEY idx_face_audit_action_time (action, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='人脸操作审计（基础版）';
