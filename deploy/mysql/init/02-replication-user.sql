-- ==========================================================================
-- 主库初始化：创建主从复制账号（GTID 模式，第 2 周 4.6）
-- 仅在 MySQL 数据卷为空、容器首次启动时由 /docker-entrypoint-initdb.d 自动执行
-- ==========================================================================
CREATE USER IF NOT EXISTS 'repl'@'%' IDENTIFIED WITH mysql_native_password BY 'replpass';
GRANT REPLICATION SLAVE, REPLICATION CLIENT, SELECT ON *.* TO 'repl'@'%';
FLUSH PRIVILEGES;
