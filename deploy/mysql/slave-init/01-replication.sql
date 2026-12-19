-- ==========================================================================
-- 从库初始化：连接主库并启动复制（GTID 自动定位，第 2 周 4.6）
-- 注意：SOURCE_HOST 使用 compose 服务名 mysql（主库）
-- ==========================================================================
CHANGE REPLICATION SOURCE TO
  SOURCE_HOST = 'mysql',
  SOURCE_PORT = 3306,
  SOURCE_USER = 'repl',
  SOURCE_PASSWORD = 'replpass',
  SOURCE_AUTO_POSITION = 1,
  GET_SOURCE_PUBLIC_KEY = 1;

START REPLICA;
