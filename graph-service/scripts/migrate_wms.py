#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""4.8 MySQL → Neo4j 关系数据迁移（第 2 步：写入 compose 的 Neo4j）。

数据来源：deploy/neo4j/export-mysql.sh 从 MySQL 主库导出的
         deploy/neo4j/data/{warehouse,zone,location,goods,batch,inventory}.json
目标图库：bolt://127.0.0.1:7687（docker compose 的 neo4j 服务，本地关闭认证）

图模型（全部使用 Wms 前缀标签，避免与 graph-service 原有 KbEntity/KbDocument 等数据冲突）：
    节点：
        (:WmsWarehouse {id, name, total_slots, available_slots, status})
        (:WmsZone      {id, name, warehouse_id})
        (:WmsLocation  {id, name, zone_id})
        (:WmsGoods     {id, name, quantity})
        (:WmsBatch     {id, goods_id, status, remaining_quantity})
    关系：
        (:WmsWarehouse)-[:HAS_ZONE]->(:WmsZone)                 # 来自 zone.warehouse_id
        (:WmsZone)-[:HAS_LOCATION]->(:WmsLocation)              # 来自 location.zone_id
        (:WmsGoods)-[:HAS_BATCH]->(:WmsBatch)                   # 来自 batch.goods_id
        (:WmsBatch)-[:STORED_AT {quantity, inventory_status}]->(:WmsLocation)
        (:WmsGoods)-[:STORED_IN {quantity}]->(:WmsWarehouse)    # 由 inventory 按 goods+warehouse 聚合
    - 幂等：所有节点/关系都用 MERGE + SET，重复执行不会产生重复数据；
    - 约束/索引：按标签 id 唯一（Neo4j 5 的 CREATE CONSTRAINT ... IF NOT EXISTS 语法），
      另给外键属性加普通索引，方便 1~2 跳查询；
    - --clear-wms：只删除带 Wms* 标签的节点及其关系（先 count 再 DETACH DELETE），
      绝不触碰 Neo4j 中其他项目的非 Wms 标签数据；
    - inventory 中「待入库」行（warehouse_id / zone_id / location_id 均为 NULL，本数据集共 7 行）
      无法连到库位/仓库节点：不创建 STORED_AT / STORED_IN 关系，只在输出中统计并在
      wms_graph.py 的接口里通过「无 STORED_AT 的批次」单独体现（pendingBatches）。

用法（在项目根目录执行；使用 graph-service 的虚拟环境）：
    graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py
    graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py --clear-wms
    graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py --dry-run
    graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py --data-dir deploy/neo4j/data

退出码：0 成功；2 数据/参数错误；3 Neo4j 连接或写入失败。
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent  # graph-service/scripts -> graph-service -> 项目根目录
DEFAULT_DATA_DIR = PROJECT_ROOT / "deploy" / "neo4j" / "data"

DEFAULT_URI = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
DEFAULT_USER = os.getenv("NEO4J_USER", "")
DEFAULT_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
DEFAULT_DATABASE = os.getenv("NEO4J_DATABASE", "")

# 节点标签 / 关系类型（与 app/wms_graph.py 中的查询保持一致）
NODE_LABELS = ["WmsWarehouse", "WmsZone", "WmsLocation", "WmsGoods", "WmsBatch"]
REL_TYPES = ["HAS_ZONE", "HAS_LOCATION", "HAS_BATCH", "STORED_AT", "STORED_IN"]

# 课程数据集参考基线（仅用于最后核对打印，数据变化时只提示不报错）
EXPECTED_NODE_BASELINE = {
    "WmsWarehouse": 3,
    "WmsZone": 28,
    "WmsLocation": 224,
    "WmsGoods": 4,
    "WmsBatch": 15,
}
EXPECTED_INVENTORY_RELATIONS = 40  # 33 STORED_AT + 7 STORED_IN

# 表 → 必需字段（与 export-mysql.sh / SHOW COLUMNS 对齐）
TABLE_COLUMNS = {
    "warehouse": ["warehouse_id", "warehouse_name", "total_slots", "available_slots", "status"],
    "zone": ["zone_id", "zone_name", "warehouse_id"],
    "location": ["location_id", "location_name", "zone_id"],
    "goods": ["goods_id", "goods_name", "quantity"],
    "batch": ["batch_id", "goods_id", "batch_status", "remaining_quantity"],
    "inventory": ["goods_id", "batch_id", "warehouse_id", "zone_id", "location_id", "quantity", "inventory_status"],
}

# Neo4j 5 约束/索引语句：均带 IF NOT EXISTS，可重复执行
SCHEMA_STATEMENTS = [
    "CREATE CONSTRAINT wms_warehouse_id_unique IF NOT EXISTS FOR (n:WmsWarehouse) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT wms_zone_id_unique IF NOT EXISTS FOR (n:WmsZone) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT wms_location_id_unique IF NOT EXISTS FOR (n:WmsLocation) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT wms_goods_id_unique IF NOT EXISTS FOR (n:WmsGoods) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT wms_batch_id_unique IF NOT EXISTS FOR (n:WmsBatch) REQUIRE n.id IS UNIQUE",
    "CREATE INDEX wms_zone_warehouse IF NOT EXISTS FOR (n:WmsZone) ON (n.warehouse_id)",
    "CREATE INDEX wms_location_zone IF NOT EXISTS FOR (n:WmsLocation) ON (n.zone_id)",
    "CREATE INDEX wms_batch_goods IF NOT EXISTS FOR (n:WmsBatch) ON (n.goods_id)",
]


class MigrationError(Exception):
    """数据或参数错误（退出码 2）。"""


def _bootstrap_stdout() -> None:
    """Windows 控制台/重定向时尽量用 UTF-8 输出中文，避免 GBK 编码错误。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def log(message: str) -> None:
    print("[migrate-wms] " + message, flush=True)


def warn(message: str) -> None:
    print("[migrate-wms][WARN] " + message, flush=True)


# --------------------------------------------------------------------------- #
# 1. 读取与校验 JSON Lines
# --------------------------------------------------------------------------- #
def load_table(data_dir: Path, table: str) -> List[Dict[str, Any]]:
    """读取 deploy/neo4j/data/<table>.json（每行一个 JSON 对象），校验必需字段。"""
    path = data_dir / (table + ".json")
    required = TABLE_COLUMNS[table]
    if not path.is_file():
        raise MigrationError(
            "缺少导出文件 %s：请先在项目根目录执行 WSL 导出脚本："
            "wsl.exe -d Ubuntu -u root -- bash deploy/neo4j/export-mysql.sh" % path
        )
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as fh:
        for lineno, line in enumerate(fh, 1):
            text = line.strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except Exception as exc:
                raise MigrationError("%s 第 %d 行不是合法 JSON：%s" % (path.name, lineno, exc))
            if not isinstance(obj, dict):
                raise MigrationError("%s 第 %d 行不是 JSON 对象" % (path.name, lineno))
            missing = [col for col in required if col not in obj]
            if missing:
                raise MigrationError(
                    "%s 第 %d 行缺少字段 %s（实际字段：%s）"
                    % (path.name, lineno, ",".join(missing), ",".join(sorted(obj.keys())))
                )
            rows.append(obj)
    return rows


def _to_int(value: Any, ctx: str, required: bool = True) -> Optional[int]:
    """把 JSON 数字/数字字符串转成 int；required=False 时允许 None。"""
    if value is None:
        if required:
            raise MigrationError("%s 不能为空" % ctx)
        return None
    if isinstance(value, bool):
        raise MigrationError("%s 不是整数：%r" % (ctx, value))
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            if required:
                raise MigrationError("%s 不能为空字符串" % ctx)
            return None
        try:
            return int(text)
        except ValueError:
            pass
    raise MigrationError("%s 不是合法整数：%r" % (ctx, value))


def _to_str(value: Any, ctx: str, required: bool = True, strip: bool = True) -> Optional[str]:
    if value is None:
        if required:
            raise MigrationError("%s 不能为空" % ctx)
        return None
    text = str(value)
    if strip:
        text = text.strip()
    if required and text == "":
        raise MigrationError("%s 不能为空字符串" % ctx)
    return text


# --------------------------------------------------------------------------- #
# 2. 数据整理：节点行 + 关系行 + 待入库统计
# --------------------------------------------------------------------------- #
def build_graph_rows(raw: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """把 6 张表的原始行整理成可 UNWIND 写入的节点/关系行，并汇总待入库情况。"""
    warnings: List[str] = []

    # ----- 节点 -----
    warehouses: List[Dict[str, Any]] = []
    for i, row in enumerate(raw["warehouse"], 1):
        ctx = "warehouse 第 %d 行" % i
        warehouses.append({
            "id": _to_int(row["warehouse_id"], ctx + " warehouse_id"),
            "name": _to_str(row["warehouse_name"], ctx + " warehouse_name"),
            "total_slots": _to_int(row["total_slots"], ctx + " total_slots"),
            "available_slots": _to_int(row["available_slots"], ctx + " available_slots"),
            "status": _to_str(row["status"], ctx + " status"),
        })

    zones: List[Dict[str, Any]] = []
    for i, row in enumerate(raw["zone"], 1):
        ctx = "zone 第 %d 行" % i
        zones.append({
            "id": _to_int(row["zone_id"], ctx + " zone_id"),
            "name": _to_str(row["zone_name"], ctx + " zone_name"),
            "warehouse_id": _to_int(row["warehouse_id"], ctx + " warehouse_id"),
        })

    locations: List[Dict[str, Any]] = []
    for i, row in enumerate(raw["location"], 1):
        ctx = "location 第 %d 行" % i
        locations.append({
            "id": _to_int(row["location_id"], ctx + " location_id"),
            "name": _to_str(row["location_name"], ctx + " location_name"),
            "zone_id": _to_int(row["zone_id"], ctx + " zone_id"),
        })

    goods: List[Dict[str, Any]] = []
    for i, row in enumerate(raw["goods"], 1):
        ctx = "goods 第 %d 行" % i
        goods.append({
            "id": _to_int(row["goods_id"], ctx + " goods_id"),
            "name": _to_str(row["goods_name"], ctx + " goods_name"),
            "quantity": _to_int(row["quantity"], ctx + " quantity"),
        })

    batches: List[Dict[str, Any]] = []
    for i, row in enumerate(raw["batch"], 1):
        ctx = "batch 第 %d 行" % i
        batches.append({
            # batch.batch_id 是 varchar（如 B20260715001），图里保持字符串，不做整数转换
            "id": _to_str(row["batch_id"], ctx + " batch_id"),
            "goods_id": _to_int(row["goods_id"], ctx + " goods_id"),
            "status": _to_str(row["batch_status"], ctx + " batch_status"),
            "remaining_quantity": _to_int(row["remaining_quantity"], ctx + " remaining_quantity"),
        })

    warehouse_ids: Set[int] = {w["id"] for w in warehouses}
    zone_ids: Set[int] = {z["id"] for z in zones}
    location_ids: Set[int] = {l["id"] for l in locations}
    goods_ids: Set[int] = {g["id"] for g in goods}
    batch_goods: Dict[str, int] = {b["id"]: b["goods_id"] for b in batches}

    # ----- 层级关系（只保留两端节点都存在的行） -----
    has_zone_rows: List[Dict[str, Any]] = []
    for z in zones:
        if z["warehouse_id"] in warehouse_ids:
            has_zone_rows.append({"zone_id": z["id"], "warehouse_id": z["warehouse_id"]})
        else:
            warnings.append("zone_id=%s 的 warehouse_id=%s 在 warehouse 表中不存在，跳过 HAS_ZONE" % (z["id"], z["warehouse_id"]))

    has_location_rows: List[Dict[str, Any]] = []
    for l in locations:
        if l["zone_id"] in zone_ids:
            has_location_rows.append({"location_id": l["id"], "zone_id": l["zone_id"]})
        else:
            warnings.append("location_id=%s 的 zone_id=%s 在 zone 表中不存在，跳过 HAS_LOCATION" % (l["id"], l["zone_id"]))

    has_batch_rows: List[Dict[str, Any]] = []
    for b in batches:
        if b["goods_id"] in goods_ids:
            has_batch_rows.append({"batch_id": b["id"], "goods_id": b["goods_id"]})
        else:
            warnings.append("batch_id=%s 的 goods_id=%s 在 goods 表中不存在，跳过 HAS_BATCH" % (b["id"], b["goods_id"]))

    # ----- inventory 聚合 -----
    # STORED_AT：按 (batch_id, location_id) 聚合；location_id 为 NULL 的待入库行不建关系；
    #           同一 (batch, location) 若有多行，quantity 求和、inventory_status 用 / 连接（本数据集无重复）。
    stored_at: Dict[Tuple[str, int], Dict[str, Any]] = {}
    # STORED_IN：按 (goods_id, warehouse_id) 聚合；warehouse_id 为 NULL 的待入库行不建关系。
    stored_in: Dict[Tuple[int, int], int] = {}
    unlocated_rows = 0
    unlocated_quantity = 0
    unassigned_wh_rows = 0
    unassigned_wh_quantity = 0
    skipped_rows = 0
    goods_mismatch = 0
    inventory_total_quantity = 0

    for i, row in enumerate(raw["inventory"], 1):
        ctx = "inventory 第 %d 行" % i
        goods_id = _to_int(row["goods_id"], ctx + " goods_id")
        batch_id = _to_str(row["batch_id"], ctx + " batch_id")
        warehouse_id = _to_int(row["warehouse_id"], ctx + " warehouse_id", required=False)
        zone_id = _to_int(row["zone_id"], ctx + " zone_id", required=False)
        location_id = _to_int(row["location_id"], ctx + " location_id", required=False)
        quantity = _to_int(row["quantity"], ctx + " quantity")
        status = _to_str(row["inventory_status"], ctx + " inventory_status")
        inventory_total_quantity += quantity

        # 以 batch.goods_id 为准核对 inventory.goods_id（两者不一致时只告警，STORED_IN 用 inventory.goods_id）
        batch_goods_id = batch_goods.get(batch_id)
        if batch_goods_id is not None and batch_goods_id != goods_id:
            goods_mismatch += 1
            warnings.append(
                "inventory_id 行 %d：inventory.goods_id=%s 与 batch %s 的 goods_id=%s 不一致（STORED_IN 以 inventory.goods_id 为准）"
                % (i, goods_id, batch_id, batch_goods_id)
            )

        # ---- STORED_AT（需要 batch + location 都存在） ----
        if location_id is None:
            unlocated_rows += 1
            unlocated_quantity += quantity
        elif location_id not in location_ids:
            skipped_rows += 1
            warnings.append("inventory 第 %d 行：location_id=%s 不存在，跳过 STORED_AT" % (i, location_id))
        elif batch_id not in batch_goods:
            skipped_rows += 1
            warnings.append("inventory 第 %d 行：batch_id=%s 不存在，跳过 STORED_AT" % (i, batch_id))
        else:
            key = (batch_id, location_id)
            item = stored_at.get(key)
            if item is None:
                item = {"batch_id": batch_id, "location_id": location_id, "quantity": 0, "statuses": set()}
                stored_at[key] = item
            item["quantity"] += quantity
            item["statuses"].add(status)

        # ---- STORED_IN（需要 goods + warehouse 都存在） ----
        if warehouse_id is None:
            unassigned_wh_rows += 1
            unassigned_wh_quantity += quantity
        elif warehouse_id not in warehouse_ids:
            skipped_rows += 1
            warnings.append("inventory 第 %d 行：warehouse_id=%s 不存在，跳过 STORED_IN" % (i, warehouse_id))
        elif goods_id not in goods_ids:
            skipped_rows += 1
            warnings.append("inventory 第 %d 行：goods_id=%s 不存在，跳过 STORED_IN" % (i, goods_id))
        else:
            key2 = (goods_id, warehouse_id)
            stored_in[key2] = stored_in.get(key2, 0) + quantity

    stored_at_rows: List[Dict[str, Any]] = []
    for (batch_id, location_id), item in sorted(stored_at.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        statuses = sorted(item["statuses"])
        stored_at_rows.append({
            "batch_id": batch_id,
            "location_id": location_id,
            "quantity": item["quantity"],
            "inventory_status": "/".join(statuses) if statuses else "",
        })

    stored_in_rows: List[Dict[str, Any]] = [
        {"goods_id": goods_id, "warehouse_id": warehouse_id, "quantity": quantity}
        for (goods_id, warehouse_id), quantity in sorted(stored_in.items())
    ]

    # ----- 待入库批次（不建 STORED_AT 的批次，用于接口 pendingBatches） -----
    located_batch_ids = {row["batch_id"] for row in stored_at_rows}
    pending_batches = [
        {
            "batch_id": b["id"],
            "goods_id": b["goods_id"],
            "quantity": b["remaining_quantity"],
            "status": b["status"],
        }
        for b in batches
        if b["id"] not in located_batch_ids and b["goods_id"] in goods_ids
    ]
    pending_batches.sort(key=lambda item: item["batch_id"])
    pending_batch_quantity = sum(int(item["quantity"] or 0) for item in pending_batches)
    pending_inventory_quantity = sum(
        _to_int(row["quantity"], "inventory quantity")
        for row in raw["inventory"]
        if row.get("location_id") is None
    )

    return {
        "warehouses": warehouses,
        "zones": zones,
        "locations": locations,
        "goods": goods,
        "batches": batches,
        "has_zone_rows": has_zone_rows,
        "has_location_rows": has_location_rows,
        "has_batch_rows": has_batch_rows,
        "stored_at_rows": stored_at_rows,
        "stored_in_rows": stored_in_rows,
        "warnings": warnings,
        "stats": {
            "inventoryRows": len(raw["inventory"]),
            "inventoryTotalQuantity": inventory_total_quantity,
            "inventoryLocatedRows": len(raw["inventory"]) - unlocated_rows,
            "inventoryLocatedQuantity": inventory_total_quantity - unlocated_quantity,
            "unlocatedRows": unlocated_rows,
            "unlocatedQuantity": unlocated_quantity,
            "unassignedWarehouseRows": unassigned_wh_rows,
            "unassignedWarehouseQuantity": unassigned_wh_quantity,
            "skippedRows": skipped_rows,
            "goodsMismatchRows": goods_mismatch,
            "pendingBatchCount": len(pending_batches),
            "pendingBatchQuantity": pending_batch_quantity,
            "pendingInventoryQuantity": pending_inventory_quantity,
        },
        "pending_batches": pending_batches,
    }


def print_data_summary(graph: Dict[str, Any]) -> None:
    """打印数据整理结果（--dry-run 与正式迁移共用）。"""
    stats = graph["stats"]
    log("数据整理结果：")
    log("  节点行：WmsWarehouse=%d, WmsZone=%d, WmsLocation=%d, WmsGoods=%d, WmsBatch=%d"
        % (len(graph["warehouses"]), len(graph["zones"]), len(graph["locations"]),
           len(graph["goods"]), len(graph["batches"])))
    log("  关系行：HAS_ZONE=%d, HAS_LOCATION=%d, HAS_BATCH=%d, STORED_AT=%d, STORED_IN=%d"
        % (len(graph["has_zone_rows"]), len(graph["has_location_rows"]), len(graph["has_batch_rows"]),
           len(graph["stored_at_rows"]), len(graph["stored_in_rows"])))
    log("  inventory：共 %d 行、数量合计 %d；有库位可建 STORED_AT 的 %d 行（数量 %d）；"
        "有仓库可建 STORED_IN 的 %d 行"
        % (stats["inventoryRows"], stats["inventoryTotalQuantity"], stats["inventoryLocatedRows"],
           stats["inventoryLocatedQuantity"], stats["inventoryRows"] - stats["unassignedWarehouseRows"]))
    log("  待入库行（location_id / warehouse_id 为 NULL）：%d 行、数量 %d —— 不建库位/仓库关系"
        % (stats["unlocatedRows"], stats["unlocatedQuantity"]))
    log("  待入库批次（无 STORED_AT 的批次）：%d 个、remaining_quantity 合计 %d（与待入库库存数量%s）"
        % (stats["pendingBatchCount"], stats["pendingBatchQuantity"],
           "一致" if stats["pendingBatchQuantity"] == stats["pendingInventoryQuantity"] else "不一致，请检查数据"))
    for item in graph["pending_batches"]:
        log("    - 待入库批次 %s（goods_id=%s，数量 %s，批次状态 %s）"
            % (item["batch_id"], item["goods_id"], item["quantity"], item["status"]))
    if graph["warnings"]:
        warn("整理阶段产生 %d 条告警：" % len(graph["warnings"]))
        for item in graph["warnings"][:20]:
            warn("  - " + item)
        if len(graph["warnings"]) > 20:
            warn("  ... 其余 %d 条略" % (len(graph["warnings"]) - 20))


# --------------------------------------------------------------------------- #
# 3. 写入 Neo4j
# --------------------------------------------------------------------------- #
def neo4j_driver(uri: str, auth, connect_timeout: float, retries: int):
    """创建并验证 Neo4j 连接；不可用时重试，最终抛出 RuntimeError。"""
    try:
        from neo4j import GraphDatabase
    except Exception as exc:  # pragma: no cover - 依赖缺失
        raise RuntimeError("未安装 neo4j Python 驱动（请用 graph-service/.venv 的 python 运行）：%s" % exc)
    last_error: Optional[BaseException] = None
    for attempt in range(1, max(1, retries) + 1):
        driver = None
        try:
            driver = GraphDatabase.driver(
                uri,
                auth=auth,
                connection_timeout=float(connect_timeout),
                max_connection_lifetime=1800,
                max_connection_pool_size=10,
                # 关闭「标签/关系类型尚未创建」等客户端通知，避免首次迁移刷屏（不影响错误）
                notifications_min_severity="OFF",
                # 单次事务遇到瞬时错误时的重试窗口；外层还有整轮重试，适配 Neo4j 容器重启
                max_transaction_retry_time=5.0,
            )
            driver.verify_connectivity()
            return driver
        except Exception as exc:
            last_error = exc
            if driver is not None:
                try:
                    driver.close()
                except Exception:
                    pass
            if attempt < retries:
                warn("连接 Neo4j 失败（第 %d/%d 次）：%s；2 秒后重试..." % (attempt, retries, exc))
                time.sleep(2)
    raise RuntimeError(
        "无法连接 Neo4j（%s）：%s。请确认 compose 的 neo4j 容器已启动（WSL 内 docker compose ps），稍后重试"
        % (uri, last_error)
    )


def _session(driver, database: str):
    return driver.session(database=database) if database else driver.session()


def run_schema(session) -> List[str]:
    """创建约束与索引；单条失败只记录告警，不中断迁移。"""
    messages: List[str] = []
    for statement in SCHEMA_STATEMENTS:
        try:
            session.run(statement).consume()
        except Exception as exc:
            messages.append("schema 语句失败（忽略）：%s -> %s" % (statement, exc))
    return messages


def _write_step(session, cypher: str, rows: List[Dict[str, Any]], batch_size: int = 500) -> Dict[str, int]:
    """在一个写事务里分批 UNWIND 执行，返回驱动 counters 的累加值。"""
    totals = {"nodes_created": 0, "relationships_created": 0, "properties_set": 0}
    for start in range(0, len(rows), batch_size):
        chunk = rows[start:start + batch_size]

        def work(tx, payload=chunk):
            result = tx.run(cypher, rows=payload)
            summary = result.consume()
            counters = summary.counters
            return (
                int(getattr(counters, "nodes_created", 0) or 0),
                int(getattr(counters, "relationships_created", 0) or 0),
                int(getattr(counters, "properties_set", 0) or 0),
            )

        nodes_created, rels_created, props_set = session.execute_write(work)
        totals["nodes_created"] += nodes_created
        totals["relationships_created"] += rels_created
        totals["properties_set"] += props_set
    return totals


def read_counts(session) -> Tuple[Dict[str, int], Dict[str, int]]:
    """只统计 Wms* 节点与 5 类 Wms 关系，返回 (节点计数, 关系计数)。"""
    nodes: Dict[str, int] = {}
    for label in NODE_LABELS:
        record = session.run("MATCH (n:" + label + ") RETURN count(n) AS c").single()
        nodes[label] = int(record["c"]) if record else 0
    rels: Dict[str, int] = {}
    for rel in REL_TYPES:
        record = session.run("MATCH ()-[r:" + rel + "]->() RETURN count(r) AS c").single()
        rels[rel] = int(record["c"]) if record else 0
    return nodes, rels


def count_non_wms_nodes(session) -> int:
    """统计不带 Wms* 标签的节点数：用于证明本次迁移未动其他项目的数据。"""
    record = session.run(
        "MATCH (n) WHERE NOT any(l IN labels(n) WHERE l STARTS WITH 'Wms') RETURN count(n) AS c"
    ).single()
    return int(record["c"]) if record else 0


def clear_wms(session) -> int:
    """只删除带 Wms* 标签的节点（DETACH DELETE 同时清理其 Wms 关系），返回删除节点数。"""
    record = session.run(
        "MATCH (n) WHERE any(l IN labels(n) WHERE l STARTS WITH 'Wms') RETURN count(n) AS c"
    ).single()
    total = int(record["c"]) if record else 0
    if total:
        session.run(
            "MATCH (n) WHERE any(l IN labels(n) WHERE l STARTS WITH 'Wms') DETACH DELETE n"
        ).consume()
    return total


def migrate(data: Dict[str, Any], args, driver) -> int:
    """执行迁移；返回进程退出码（0 成功，3 失败）。"""
    # 写入语句（全部 MERGE 幂等；关系 MERGE 后再 SET 属性，重复执行只更新不重复建边）
    NODE_STEPS = [
        ("WmsWarehouse", "warehouses", (
            "UNWIND $rows AS row "
            "MERGE (n:WmsWarehouse {id: row.id}) "
            "SET n.name = row.name, n.total_slots = row.total_slots, "
            "n.available_slots = row.available_slots, n.status = row.status"
        )),
        ("WmsZone", "zones", (
            "UNWIND $rows AS row "
            "MERGE (n:WmsZone {id: row.id}) "
            "SET n.name = row.name, n.warehouse_id = row.warehouse_id"
        )),
        ("WmsLocation", "locations", (
            "UNWIND $rows AS row "
            "MERGE (n:WmsLocation {id: row.id}) "
            "SET n.name = row.name, n.zone_id = row.zone_id"
        )),
        ("WmsGoods", "goods", (
            "UNWIND $rows AS row "
            "MERGE (n:WmsGoods {id: row.id}) "
            "SET n.name = row.name, n.quantity = row.quantity"
        )),
        ("WmsBatch", "batches", (
            "UNWIND $rows AS row "
            "MERGE (n:WmsBatch {id: row.id}) "
            "SET n.goods_id = row.goods_id, n.status = row.status, "
            "n.remaining_quantity = row.remaining_quantity"
        )),
    ]

    REL_STEPS = [
        ("HAS_ZONE", "has_zone_rows", (
            "UNWIND $rows AS row "
            "MATCH (w:WmsWarehouse {id: row.warehouse_id}) "
            "MATCH (z:WmsZone {id: row.zone_id}) "
            "MERGE (w)-[:HAS_ZONE]->(z)"
        )),
        ("HAS_LOCATION", "has_location_rows", (
            "UNWIND $rows AS row "
            "MATCH (z:WmsZone {id: row.zone_id}) "
            "MATCH (l:WmsLocation {id: row.location_id}) "
            "MERGE (z)-[:HAS_LOCATION]->(l)"
        )),
        ("HAS_BATCH", "has_batch_rows", (
            "UNWIND $rows AS row "
            "MATCH (g:WmsGoods {id: row.goods_id}) "
            "MATCH (b:WmsBatch {id: row.batch_id}) "
            "MERGE (g)-[:HAS_BATCH]->(b)"
        )),
        ("STORED_AT", "stored_at_rows", (
            "UNWIND $rows AS row "
            "MATCH (b:WmsBatch {id: row.batch_id}) "
            "MATCH (l:WmsLocation {id: row.location_id}) "
            "MERGE (b)-[r:STORED_AT]->(l) "
            "SET r.quantity = row.quantity, r.inventory_status = row.inventory_status"
        )),
        ("STORED_IN", "stored_in_rows", (
            "UNWIND $rows AS row "
            "MATCH (g:WmsGoods {id: row.goods_id}) "
            "MATCH (w:WmsWarehouse {id: row.warehouse_id}) "
            "MERGE (g)-[r:STORED_IN]->(w) "
            "SET r.quantity = row.quantity"
        )),
    ]


    started = time.perf_counter()
    try:
        with _session(driver, args.database) as session:
            # ---- 迁移前快照（证明未动非 Wms 数据） ----
            before_non_wms = count_non_wms_nodes(session)
            before_nodes, before_rels = read_counts(session)
            log("迁移前：Wms 节点 %d 个，Wms 关系 %d 条，非 Wms 节点 %d 个（迁移前后应保持不变）"
                % (sum(before_nodes.values()), sum(before_rels.values()), before_non_wms))

            # ---- 可选：只清理 Wms* 节点 ----
            if args.clear_wms:
                deleted = clear_wms(session)
                log("--clear-wms：已删除 Wms* 节点 %d 个（其 Wms 关系随 DETACH DELETE 一并删除，非 Wms 数据不受影响）" % deleted)

            # ---- 约束与索引 ----
            schema_messages = run_schema(session)
            log("约束/索引：已确保 %d 条 CREATE CONSTRAINT/INDEX IF NOT EXISTS 语句执行" % len(SCHEMA_STATEMENTS))
            for msg in schema_messages:
                warn("  - " + msg)

            # ---- 写节点 ----
            for label, key, cypher in NODE_STEPS:
                rows = data[key]
                if not rows:
                    log("节点 %-12s 0 行（跳过）" % label)
                    continue
                step_started = time.perf_counter()
                counters = _write_step(session, cypher, rows)
                log("节点 %-12s 处理 %3d 行（新建 %d，属性写入 %d） %.1fms"
                    % (label, len(rows), counters["nodes_created"], counters["properties_set"],
                       (time.perf_counter() - step_started) * 1000))

            # ---- 写关系 ----
            for rel, key, cypher in REL_STEPS:
                rows = data[key]
                if not rows:
                    log("关系 %-12s 0 行（跳过）" % rel)
                    continue
                step_started = time.perf_counter()
                counters = _write_step(session, cypher, rows)
                log("关系 %-12s 处理 %3d 行（新建 %d，属性写入 %d） %.1fms"
                    % (rel, len(rows), counters["relationships_created"], counters["properties_set"],
                       (time.perf_counter() - step_started) * 1000))

            # ---- 迁移后核对 ----
            after_non_wms = count_non_wms_nodes(session)
            nodes, rels = read_counts(session)

        elapsed_ms = (time.perf_counter() - started) * 1000
        log("迁移完成，耗时 %.1fms" % elapsed_ms)
        log("节点数量：%s（Wms 节点合计 %d）"
            % ("，".join("%s=%d" % (k, nodes[k]) for k in NODE_LABELS), sum(nodes.values())))
        log("关系数量：%s（Wms 关系合计 %d）"
            % ("，".join("%s=%d" % (k, rels[k]) for k in REL_TYPES), sum(rels.values())))
        log("inventory 派生关系：STORED_AT=%d（有库位的库存行聚合）+ STORED_IN=%d（goods+warehouse 聚合）= %d 条"
            % (rels["STORED_AT"], rels["STORED_IN"], rels["STORED_AT"] + rels["STORED_IN"]))
        log("待入库（未上图）：%d 行、数量 %d；对应 %d 个无 STORED_AT 的批次（接口 /v1/wms/goods/{id}/locations 的 pendingBatches 可查）"
            % (data["stats"]["unlocatedRows"], data["stats"]["unlocatedQuantity"], data["stats"]["pendingBatchCount"]))

        # ---- 参考基线核对（本课程数据集） ----
        mismatches = []
        for label, expected in EXPECTED_NODE_BASELINE.items():
            if nodes.get(label) != expected:
                mismatches.append("%s=%d（基线 %d）" % (label, nodes.get(label, 0), expected))
        inv_rel_total = rels["STORED_AT"] + rels["STORED_IN"]
        if inv_rel_total != EXPECTED_INVENTORY_RELATIONS:
            mismatches.append("inventory 派生关系=%d（基线 %d）" % (inv_rel_total, EXPECTED_INVENTORY_RELATIONS))
        if mismatches:
            warn("参考基线核对不一致（若业务数据已变化属正常）：" + "；".join(mismatches))
        else:
            log("参考基线核对通过：warehouse=3, zone=28, location=224, goods=4, batch=15, inventory 派生关系=40（33+7）")

        # ---- 非 Wms 数据未被改动 ----
        if after_non_wms == before_non_wms:
            log("非 Wms 节点数：迁移前 %d → 迁移后 %d（不变，未触碰其他项目数据）" % (before_non_wms, after_non_wms))
        else:
            warn("非 Wms 节点数由 %d 变为 %d：可能有其他服务并发写入，请确认迁移过程未删除非 Wms 数据"
                 % (before_non_wms, after_non_wms))

        log("下一步验证接口：GET http://127.0.0.1:8003/v1/wms/summary（请求头 X-Internal-Token: dev-graph-token）")
        return 0
    except Exception as exc:
        print("[migrate-wms][ERROR] 写入 Neo4j 失败：%s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 3


# --------------------------------------------------------------------------- #
# 4. 命令行入口
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="4.8 MySQL→Neo4j 迁移：读取 deploy/neo4j/data/*.json 写入 Wms* 标签图数据（幂等 MERGE）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py\n"
            "  graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py --clear-wms\n"
            "  graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py --dry-run\n"
        ),
    )
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR),
                        help="导出的 JSON 目录（默认：项目根目录/deploy/neo4j/data）")
    parser.add_argument("--uri", default=DEFAULT_URI, help="Neo4j Bolt 地址（默认 %s）" % DEFAULT_URI)
    parser.add_argument("--user", default=DEFAULT_USER, help="Neo4j 用户名（默认空，本地无认证）")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="Neo4j 密码（默认空，本地无认证）")
    parser.add_argument("--database", default=DEFAULT_DATABASE, help="Neo4j 数据库名（默认库；留空用默认库）")
    parser.add_argument("--clear-wms", action="store_true",
                        help="迁移前先只删除带 Wms* 标签的节点及其关系（不影响非 Wms 数据）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只读取/校验/聚合 JSON 并打印统计，不连接 Neo4j，不写任何数据")
    parser.add_argument("--connect-timeout", type=float, default=5.0, help="Neo4j 连接超时秒数（默认 5）")
    parser.add_argument("--retries", type=int, default=4, help="Neo4j 连接失败重试次数（默认 4）")
    parser.add_argument("--attempts", type=int, default=5,
                        help="整轮迁移的最大尝试次数（默认 5；Neo4j 容器重启期间自动重试，MERGE 幂等可安全重跑）")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    _bootstrap_stdout()
    args = parse_args(argv)
    data_dir = Path(args.data_dir).expanduser()
    if not data_dir.is_absolute():
        # 相对路径按项目根目录解析（便于从任意目录运行）
        data_dir = (PROJECT_ROOT / data_dir).resolve()
    log("数据目录：%s" % data_dir)

    # 1) 读取 + 整理（先做，不依赖 Neo4j）
    try:
        raw = {table: load_table(data_dir, table) for table in TABLE_COLUMNS}
        graph = build_graph_rows(raw)
    except MigrationError as exc:
        print("[migrate-wms][ERROR] %s" % exc, file=sys.stderr)
        return 2
    print_data_summary(graph)

    if args.dry_run:
        log("--dry-run：仅完成数据读取/校验/聚合，未连接 Neo4j、未写入任何数据")
        return 0

    # 2) 连接 Neo4j（失败重试）
    auth = (args.user, args.password) if (args.user or args.password) else None
    try:
        driver = neo4j_driver(args.uri, auth, args.connect_timeout, args.retries)
    except Exception as exc:
        print("[migrate-wms][ERROR] %s" % exc, file=sys.stderr)
        return 3

    # 3) 写入 + 核对（Outer retry：Neo4j 容器重启/瞬时不可用时重跑整轮，MERGE 幂等）
    attempts = max(1, int(getattr(args, "attempts", 1)))
    rc = 3
    try:
        for attempt in range(1, attempts + 1):
            if attempt > 1:
                log("重试第 %d/%d 轮迁移（上次失败，Neo4j 可能正在重启；MERGE 幂等，可安全重跑）..." % (attempt, attempts))
            try:
                rc = migrate(graph, args, driver)
            except Exception as exc:  # pragma: no cover - 兜底
                print("[migrate-wms][ERROR] 迁移异常：%s: %s" % (type(exc).__name__, exc), file=sys.stderr)
                rc = 3
            if rc == 0:
                break
            if attempt < attempts:
                log("本轮迁移未完成，5 秒后重试...")
                time.sleep(5)
        return rc
    finally:
        try:
            driver.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
