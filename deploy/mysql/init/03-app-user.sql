-- ==========================================================================
-- 应用数据库账号（最小权限，第 2 周 4.6 读写分离配套）
-- 不用 root：root 带 SUPER 权限会绕过从库 --read-only 限制，导致“写错库也能成功”；
-- 应用账号只有 pmf.* 权限，从库上执行写操作会被 read-only 拦截（验收可演示）
-- 仅在 MySQL 数据卷为空、容器首次启动时自动执行
-- ==========================================================================
CREATE USER IF NOT EXISTS 'wmsapp'@'%' IDENTIFIED WITH mysql_native_password BY 'wmsapp123';
GRANT ALL PRIVILEGES ON pmf.* TO 'wmsapp'@'%';
FLUSH PRIVILEGES;
