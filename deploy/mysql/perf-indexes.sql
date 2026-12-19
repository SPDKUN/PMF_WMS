-- ==========================================================================
-- 4.15 性能瓶颈分析与优化：MySQL 索引补充脚本（pmf 库）
-- --------------------------------------------------------------------------
-- 背景：
--   看板周趋势、任务统计、质检状态筛选、温湿度最新值等查询缺少排序/范围过滤索引，
--   数据量增大后会退化为全表扫描。本脚本补齐 6 条缺失索引，并给出 EXPLAIN 验证 SQL。
--
-- 执行方式（WSL Ubuntu，项目根目录 <PROJECT_ROOT>）：
--   DB_PASSWORD=$(grep -E '^DB_PASSWORD=' .env | cut -d= -f2- | tr -d '\r')
--   docker compose exec -T -e MYSQL_PWD="$DB_PASSWORD" mysql mysql -uroot --force < deploy/mysql/perf-indexes.sql
--   说明：--force 让「索引已存在」的错误不中断后续语句；也可去掉 --force 逐条执行。
--
-- 注意事项：
--   1) 本脚本只执行 ALTER TABLE ... ADD INDEX，不改表结构、不改业务数据，可回滚（见文末 DROP INDEX 列表）；
--   2) MySQL 8.0 不支持 ADD INDEX IF NOT EXISTS：若某索引已存在，会报
--        ERROR 1061 (42000): Duplicate key name 'idx_xxx'
--      属于正常现象，可忽略（脚本里的注释已标明每条索引名）；
--   3) 已核对现有索引，本脚本不重复创建：
--        operation_log(idx_log_time, idx_log_operator)、inventory(goods/batch/warehouse/zone/location 单列)、
--        batch(idx_batch_goods)、work_task(assignee_id, goods_id, source_location_id, target_location_id)、
--        quality_check_head(idx_quality_head_inspector)、
--        temperature_humidity_record(idx_thr_time, idx_thr_warehouse)、
--        inbound_order_head(idx_inbound_head_operator)、outbound_order_head(idx_outbound_head_operator)；
--   4) 加索引会短暂占用表（本数据集为 3~224 行的小表，毫秒级）；生产环境请在低峰执行；
--   5) 看板 SQL 的过滤列上写了函数（如 DATE(operation_time) = ? / GROUP BY DATE(inbound_time)），
--      这类写法无法直接利用索引做范围过滤，EXPLAIN 示例 3 会说明；索引只能救「范围/排序」这一半。
-- ==========================================================================
USE pmf;

-- --------------------------------------------------------------------------
-- 一、新增索引（每条都注明针对的查询 / 接口 / Mapper）
-- --------------------------------------------------------------------------

-- 1) 看板「近 7 天入库趋势」
--    接口：GET /dashboard/weeklyInboundOutbound（DashboardServiceImpl -> DashboardMapper.weeklyInbound）
--    SQL ：SELECT DATE(h.inbound_time), SUM(d.quantity) FROM inbound_order_head h
--          JOIN inbound_order_detail d ON h.inbound_no = d.inbound_no
--          WHERE h.inbound_time >= #{startDate} GROUP BY DATE(h.inbound_time)
--    现状：inbound_order_head 只有主键 inbound_no 与 idx_inbound_head_operator(operator_id)，
--          inbound_time 过滤只能全表扫描（type=ALL）。
--    收益：WHERE inbound_time >= ? 可走 idx_inbound_time 的 range 扫描；
--          二级索引叶子自带主键 inbound_no，连接明细表时直接命中 idx_inbound_detail_head(inbound_no)。
ALTER TABLE inbound_order_head ADD INDEX idx_inbound_time (inbound_time);

-- 2) 看板「近 7 天出库趋势」
--    接口：GET /dashboard/weeklyInboundOutbound（DashboardMapper.weeklyOutbound）
--    SQL ：... FROM outbound_order_head h JOIN outbound_order_detail d ON h.outbound_no = d.outbound_no
--          WHERE h.outbound_time >= #{startDate} GROUP BY DATE(h.outbound_time)
ALTER TABLE outbound_order_head ADD INDEX idx_outbound_time (outbound_time);

-- 3) 任务统计 / 按创建时间筛选（大屏「任务完成率」、任务列表统计报表）
--    典型：SELECT task_type, COUNT(*) FROM work_task WHERE created_time >= ? GROUP BY task_type;
--    现状：work_task 现有 assignee_id/goods_id/source_location_id/target_location_id 单列索引，
--          created_time 无索引，按时间范围统计只能全表扫描。
ALTER TABLE work_task ADD INDEX idx_task_created_time (created_time);

-- 4) 已完成任务 / 完成率 / 按完成时间范围统计
--    典型：SELECT COUNT(*) FROM work_task WHERE completed_time IS NOT NULL AND completed_time >= ?;
--          SELECT task_type, COUNT(*) FROM work_task WHERE completed_time >= ? GROUP BY task_type;
--    说明：GET /workTask/myTasks 的 WHERE assignee_id = ? AND completed_time IS NULL 已由
--          idx_task_assignee(assignee_id) 支撑，本索引用于「按完成时间范围」的统计/报表查询。
ALTER TABLE work_task ADD INDEX idx_task_completed_time (completed_time);

-- 5) 质检单按状态筛选（待检/质检中/已完成）
--    接口：GET /qualityCheckHead/list（支持 orderStatus 过滤）、首页/大屏待办统计
--    典型：SELECT * FROM quality_check_head WHERE order_status = '待检';
--    说明：order_status 只有 3 个枚举值，区分度低；若后续按状态 + 时间筛选，建议扩展为
--          (order_status, inspection_time) 复合索引（当前按验收要求先建单列）。
ALTER TABLE quality_check_head ADD INDEX idx_quality_head_status (order_status);

-- 6) 温湿度看板「每个仓库最新一条记录」
--    接口：GET /dashboard/warehouseTempHumidity（DashboardMapper.latestTempHumidityPerWarehouse）
--    SQL ：WHERE t.recorded_time = (
--              SELECT MAX(t2.recorded_time) FROM temperature_humidity_record t2
--              WHERE t2.warehouse_id = t.warehouse_id)
--    现状：已有 idx_thr_warehouse(warehouse_id) 与 idx_thr_time(recorded_time) 两个单列索引；
--          复合索引 (warehouse_id, recorded_time) 能让「按仓库取最新时间 / 按仓库+时间范围」走一个索引
--          完成等值定位 + 有序取最大，不必回表排序或做两个单列索引的 index merge。
--    说明：本表当前数据量很小（3 行），收益有限，属于规范补齐；建完后 idx_thr_warehouse 是最左前缀
--          冗余索引，可在评估后保留或删除（本脚本不删除现有索引，避免影响其它查询）。
ALTER TABLE temperature_humidity_record ADD INDEX idx_thr_wh_time (warehouse_id, recorded_time);


-- --------------------------------------------------------------------------
-- 二、验证：查看本次新增的 6 个索引是否生效
-- --------------------------------------------------------------------------
SELECT table_name, index_name, GROUP_CONCAT(column_name ORDER BY seq_in_index) AS columns
FROM information_schema.statistics
WHERE table_schema = 'pmf'
  AND index_name IN ('idx_inbound_time', 'idx_outbound_time', 'idx_task_created_time',
                     'idx_task_completed_time', 'idx_quality_head_status', 'idx_thr_wh_time')
GROUP BY table_name, index_name
ORDER BY table_name, index_name;


-- ==========================================================================
-- 三、EXPLAIN 示例（3 个必选：dashboard 周趋势 / work_task 统计 / operation_log 列表）
--
-- 说明：
--   * 下面的「优化前/后」对比是 2026-12-19 在克隆库 pmf_perf_check（同结构、同数据）上实测的结果；
--     正式库执行 ALTER 后，请按同样 SQL 再跑一次留证；
--   * 关注列：type（ALL=全表扫描；index=全索引扫描；range=索引范围扫描；ref/eq_ref=索引查找）、
--     key（实际使用索引）、rows（预估扫描行数）、Extra（Using index=覆盖索引 / filesort / temporary）；
--   * 本数据集很小（inbound 14 行 / outbound 15 行 / work_task 76 行 / operation_log 209 行），
--     优化器按成本可能仍选 ALL 或调整 join 顺序；因此部分示例额外给出 FORCE INDEX 验证索引可用性，
--     数据量增长或时间范围收窄后，优化器会自动选用索引。
-- ==========================================================================

-- ---------- 示例 1：dashboard 周趋势（入库；对应 DashboardMapper.weeklyInbound） ----------
-- 实测（克隆库）：
--   优化前：h type=ALL（全表扫描）；
--   优化后：h type=index, key=idx_inbound_time, Extra=Using index（覆盖索引扫描，不回表）；
--   原因：WHERE inbound_time >= '2026-07-13' 命中几乎全部数据，优化器选择索引全扫描而不是 range；
--         若范围更窄（见 1c，>= 2026-07-18），实测 h type=range, key=idx_inbound_time, rows=2；
--   明细表 d 通过 idx_inbound_detail_head(inbound_no) 关联（ref/eq_ref）。
EXPLAIN
SELECT DATE(h.inbound_time) AS record_date, COALESCE(SUM(d.quantity), 0) AS total_quantity
FROM inbound_order_head h
JOIN inbound_order_detail d ON h.inbound_no = d.inbound_no
WHERE h.inbound_time >= '2026-07-13 00:00:00'
GROUP BY DATE(h.inbound_time)
ORDER BY record_date;

-- 1b) 验证索引可用性：强制走 idx_inbound_time（实测 type=index / Using index）
EXPLAIN
SELECT DATE(h.inbound_time) AS record_date, COALESCE(SUM(d.quantity), 0) AS total_quantity
FROM inbound_order_head h FORCE INDEX (idx_inbound_time)
JOIN inbound_order_detail d ON h.inbound_no = d.inbound_no
WHERE h.inbound_time >= '2026-07-13 00:00:00'
GROUP BY DATE(h.inbound_time)
ORDER BY record_date;

-- 1c) 窄时间范围：实测 h type=range, key=idx_inbound_time, rows=2（更贴近日常近 7 天查询的选择性）
EXPLAIN
SELECT DATE(h.inbound_time) AS record_date, COALESCE(SUM(d.quantity), 0) AS total_quantity
FROM inbound_order_head h
JOIN inbound_order_detail d ON h.inbound_no = d.inbound_no
WHERE h.inbound_time >= '2026-07-18 00:00:00'
GROUP BY DATE(h.inbound_time)
ORDER BY record_date;

-- ---------- 示例 2：work_task 统计（大屏任务完成率 / 任务统计报表） ----------
-- 实测（克隆库）：
--   加索引前/后（不加 FORCE INDEX）均为 type=ALL, rows=76：
--   因为 2026-07-16 之后的数据有 45 行（created_time，约 59%）/ 43 行（completed_time，约 56%），
--   全表扫描成本反而更低；时间范围收窄（如只看 1 天）后优化器会自然改用 range。
--   用 FORCE INDEX 实测验证索引可用：
--     created_time   -> type=range, key=idx_task_created_time,   rows=45, Using index condition
--     completed_time -> type=range, key=idx_task_completed_time, rows=43, Using index condition
EXPLAIN
SELECT task_type, COUNT(*) AS total,
       SUM(CASE WHEN completed_time IS NOT NULL THEN 1 ELSE 0 END) AS completed
FROM work_task
WHERE created_time >= '2026-07-16 00:00:00'
GROUP BY task_type;

-- 2b) 按完成时间范围统计（实测同 2：小表仍选 ALL；索引可用性见 2d）
EXPLAIN
SELECT task_type, COUNT(*) AS completed
FROM work_task
WHERE completed_time IS NOT NULL AND completed_time >= '2026-07-16 00:00:00'
GROUP BY task_type;

-- 2c) FORCE INDEX 验证 idx_task_created_time：type=range, rows=45
EXPLAIN
SELECT task_type, COUNT(*) AS total,
       SUM(CASE WHEN completed_time IS NOT NULL THEN 1 ELSE 0 END) AS completed
FROM work_task FORCE INDEX (idx_task_created_time)
WHERE created_time >= '2026-07-16 00:00:00'
GROUP BY task_type;

-- 2d) FORCE INDEX 验证 idx_task_completed_time：type=range, rows=43
EXPLAIN
SELECT task_type, COUNT(*) AS completed
FROM work_task FORCE INDEX (idx_task_completed_time)
WHERE completed_time IS NOT NULL AND completed_time >= '2026-07-16 00:00:00'
GROUP BY task_type;

-- ---------- 示例 3：operation_log 列表（对应 OperationLogMapper.listWithFilter） ----------
-- 现状 SQL：WHERE DATE(operation_time) = #{date} AND operation_type = #{operationType}
--           ORDER BY operation_time DESC
-- 实测（克隆库；本脚本未给 operation_log 新增索引，已有 idx_log_time / idx_log_operator）：
--   现状写法：type=index, key=idx_log_time, rows=20, Extra=Using where; Backward index scan
--     —— 列上套 DATE() 使 idx_log_time 无法做日期范围裁剪，只能沿索引倒序逐行算 DATE() 过滤；
--        rows=20 是 LIMIT 20 的估算，仅因很快凑够 20 条而提前结束；若当天无数据会扫完整索引。
--   改写后（3b）：type=range, key=idx_log_time, rows=58, Extra=Using index condition; Using where; Backward index scan
--     —— 半开区间可裁剪日期范围；ORDER BY operation_time DESC 借索引倒序，无 filesort；
--        operation_type 仍需回表过滤；若按类型筛选很频繁，可再加 (operation_type, operation_time) 复合索引（见 3c）。
-- 结论：优先把 DATE() 改成半开区间 [当天 00:00:00, 次日 00:00:00)；本脚本不为 operation_log 建索引。
EXPLAIN
SELECT * FROM operation_log
WHERE DATE(operation_time) = '2026-07-17' AND operation_type = '入库'
ORDER BY operation_time DESC
LIMIT 20;

-- 3b) 改写后的等价 SQL：走 idx_log_time 范围 + 倒序，避免扫描无关日期
EXPLAIN
SELECT * FROM operation_log
WHERE operation_time >= '2026-07-17 00:00:00'
  AND operation_time <  '2026-07-18 00:00:00'
  AND operation_type = '入库'
ORDER BY operation_time DESC
LIMIT 20;

-- 3c) 可选复合索引（默认注释，不执行）：operation_type 等值 + operation_time 范围/倒序
--     若后续把 SQL 改写为半开区间，且按类型查询频繁，再评估执行下面这条：
-- ALTER TABLE operation_log ADD INDEX idx_log_type_time (operation_type, operation_time);


-- ==========================================================================
-- 四、附加 EXPLAIN（可选：其余新增索引对应的查询）
-- ==========================================================================

-- A. 出库周趋势（DashboardMapper.weeklyOutbound）
--    实测（克隆库）：加索引后优化器仍选择先扫明细表 d（type=ALL, rows=30，数据量小）
--    再按主键 eq_ref 回查 h（type=eq_ref, key=PRIMARY），没有选 idx_outbound_time；
--    FORCE INDEX 实测：h type=index, key=idx_outbound_time, rows=15, Using index；
--    数据量增大后会自然改用 idx_outbound_time。
EXPLAIN
SELECT DATE(h.outbound_time) AS record_date, COALESCE(SUM(d.quantity), 0) AS total_quantity
FROM outbound_order_head h
JOIN outbound_order_detail d ON h.outbound_no = d.outbound_no
WHERE h.outbound_time >= '2026-07-13 00:00:00'
GROUP BY DATE(h.outbound_time)
ORDER BY record_date;

-- A2) FORCE INDEX 验证 idx_outbound_time：type=index, key=idx_outbound_time, rows=15
EXPLAIN
SELECT DATE(h.outbound_time) AS record_date, COALESCE(SUM(d.quantity), 0) AS total_quantity
FROM outbound_order_head h FORCE INDEX (idx_outbound_time)
JOIN outbound_order_detail d ON h.outbound_no = d.outbound_no
WHERE h.outbound_time >= '2026-07-13 00:00:00'
GROUP BY DATE(h.outbound_time)
ORDER BY record_date;

-- B. 质检单按状态筛选：实测优化前 type=ALL, rows=27；
--    优化后 type=ref, key=idx_quality_head_status, rows=2, Using index condition（新索引明确生效）。
EXPLAIN
SELECT * FROM quality_check_head WHERE order_status = '待检';

-- C. 每仓库最新温湿度：实测优化前子查询 t2 type=ALL, rows=3；
--    优化后 t2 type=ref, key=idx_thr_wh_time, rows=1, Using index（复合索引明确生效）；
--    外层 t 仍为 ALL（表仅 3 行，小表全扫更划算）。
EXPLAIN
SELECT w.warehouse_name, t.temperature, t.humidity, t.recorded_time
FROM temperature_humidity_record t
JOIN warehouse w ON t.warehouse_id = w.warehouse_id
WHERE t.recorded_time = (
    SELECT MAX(t2.recorded_time)
    FROM temperature_humidity_record t2
    WHERE t2.warehouse_id = t.warehouse_id
)
ORDER BY w.warehouse_name;


-- ==========================================================================
-- 五、慢 SQL 采集（4.15 演示用；默认注释，需要时手动执行）
-- ==========================================================================
-- SET GLOBAL slow_query_log = ON;
-- SET GLOBAL long_query_time = 0.5;
-- SET GLOBAL log_output = 'TABLE';
-- 复现/压测一段时间后查看：
-- SELECT start_time, query_time, rows_examined, db, sql_text FROM mysql.slow_log ORDER BY start_time DESC LIMIT 10;
-- 关闭：SET GLOBAL slow_query_log = OFF;


-- ==========================================================================
-- 六、回滚（需要撤销本次索引时，逐条执行）
-- ==========================================================================
-- ALTER TABLE inbound_order_head DROP INDEX idx_inbound_time;
-- ALTER TABLE outbound_order_head DROP INDEX idx_outbound_time;
-- ALTER TABLE work_task DROP INDEX idx_task_created_time;
-- ALTER TABLE work_task DROP INDEX idx_task_completed_time;
-- ALTER TABLE quality_check_head DROP INDEX idx_quality_head_status;
-- ALTER TABLE temperature_humidity_record DROP INDEX idx_thr_wh_time;
