#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""4.8 混合查询：WMS 关系数据（MySQL → Neo4j）的图查询接口。

由 app/main.py 末尾 include_router(wms_router) 挂载到 graph-service（默认 127.0.0.1:8003）：

    GET /v1/wms/summary                              Wms* 标签/关系计数（迁移结果核对）
    GET /v1/wms/goods/{goods_id}/locations           货物经「批次→库位→库区→仓库」的分布（1~2 跳）
    GET /v1/wms/warehouses/{warehouse_id}/stock      某仓库内的货物与库位分布

约定：
    * 鉴权沿用 main.py 的 X-Internal-Token（等于 GRAPH_INTERNAL_TOKEN，默认 dev-graph-token）；
      本模块独立实现同款依赖，避免 from .main import 造成循环导入；
    * 只读 Wms* 标签（WmsWarehouse/WmsZone/WmsLocation/WmsGoods/WmsBatch），不写任何数据；
    * Neo4j 不可用、连接失败或查询抛错时统一抛 StoreUnavailable，
      由 main.py 的 GraphError 异常处理器返回 503：
      {"ok": false, "code": "GRAPH_UNAVAILABLE", "message": "..."}；
    * 数据来自 graph-service/scripts/migrate_wms.py；inventory 中 7 行「待入库」
      （warehouse_id/location_id 为 NULL）没有库位/仓库关系，因此在货物分布接口中：
        - locations / totalQuantity / warehouseCount 只统计已上架（有库位）的库存；
        - 无 STORED_AT 的批次作为 pendingBatches / pendingQuantity 单独返回，
          inventoryTotalQuantity = totalQuantity + pendingQuantity（= MySQL inventory 数量合计）。
"""
import atexit
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Header

from . import config
from .errors import GraphError, StoreUnavailable

try:
    from neo4j import GraphDatabase
except Exception:  # pragma: no cover - 缺少依赖时接口统一返回 503
    GraphDatabase = None

logger = logging.getLogger("graph-service.wms")

# 与 scripts/migrate_wms.py 保持一致
NODE_LABELS = ["WmsWarehouse", "WmsZone", "WmsLocation", "WmsGoods", "WmsBatch"]
REL_TYPES = ["HAS_ZONE", "HAS_LOCATION", "HAS_BATCH", "STORED_AT", "STORED_IN"]

MIGRATE_HINT = (
    "请确认 compose 的 neo4j 容器已启动（WSL 内执行 docker compose ps），"
    "并已执行 graph-service/scripts/migrate_wms.py 完成 Wms* 数据迁移"
)


# --------------------------------------------------------------------------- #
# 内部鉴权：与 main.py 的 require_internal_token 等价（避免循环导入）
# --------------------------------------------------------------------------- #
def require_internal_token(
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token")
) -> None:
    expected = (config.INTERNAL_TOKEN or "").strip()
    if not expected:
        return
    if (x_internal_token or "").strip() != expected:
        raise GraphError(
            401,
            "UNAUTHORIZED",
            "内部 token 校验失败：请求头 X-Internal-Token 缺失或错误",
        )


# --------------------------------------------------------------------------- #
# Neo4j 驱动：懒加载单例 + 失败后失效重建（Neo4j 容器重启后可自动恢复）
# --------------------------------------------------------------------------- #
_driver = None
_driver_error: str = ""
_driver_lock = threading.Lock()


def _neo4j_auth():
    if config.NEO4J_USER or config.NEO4J_PASSWORD:
        return (config.NEO4J_USER, config.NEO4J_PASSWORD)
    return None


def _neo4j_session_kwargs() -> Dict[str, Any]:
    return {"database": config.NEO4J_DATABASE} if config.NEO4J_DATABASE else {}


def _invalidate_driver() -> None:
    global _driver
    with _driver_lock:
        if _driver is not None:
            try:
                _driver.close()
            except Exception:
                pass
        _driver = None


@atexit.register
def _close_driver() -> None:
    _invalidate_driver()


def _get_driver():
    """返回可用 Neo4j 驱动；不可用时抛 StoreUnavailable（503）。"""
    global _driver, _driver_error
    if _driver is not None:
        return _driver
    with _driver_lock:
        if _driver is not None:
            return _driver
        if GraphDatabase is None:
            _driver_error = "未安装 neo4j Python 驱动（请在 graph-service/.venv 中安装 requirements.txt）"
            raise StoreUnavailable("Neo4j 图数据库不可用：%s；%s" % (_driver_error, MIGRATE_HINT))
        try:
            driver = GraphDatabase.driver(
                config.NEO4J_URI,
                auth=_neo4j_auth(),
                connection_timeout=float(config.NEO4J_CONNECT_TIMEOUT),
                max_connection_lifetime=1800,
                max_connection_pool_size=20,
                # 关闭「标签/关系类型尚未创建」等通知；Neo4j 重启时读事务短暂重试后由外层转 503
                notifications_min_severity="OFF",
                max_transaction_retry_time=3.0,
            )
            driver.verify_connectivity()
        except Exception as exc:
            _driver_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("Neo4j 连接失败（%s）：%s", config.NEO4J_URI, exc)
            raise StoreUnavailable(
                "Neo4j 图数据库不可用（%s）：%s；%s" % (config.NEO4J_URI, _driver_error, MIGRATE_HINT)
            )
        _driver = driver
        _driver_error = ""
        logger.info("WMS 图查询已连接 Neo4j：%s", config.NEO4J_URI)
        return _driver


def _read(query: str, **params: Any) -> List[Dict[str, Any]]:
    """执行只读 Cypher 并返回 dict 列表；连接/查询失败统一转 503。"""
    driver = _get_driver()
    started = time.perf_counter()
    try:
        with driver.session(**_neo4j_session_kwargs()) as session:
            rows = session.execute_read(
                lambda tx: [dict(record) for record in tx.run(query, **params)]
            )
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.debug("wms cypher ok rows=%d %.1fms query=%s", len(rows), elapsed_ms, " ".join(query.split())[:160])
        return rows
    except StoreUnavailable:
        raise
    except Exception as exc:
        logger.warning("WMS 图查询失败：%s: %s", type(exc).__name__, exc)
        _invalidate_driver()
        raise StoreUnavailable(
            "Neo4j 图数据库查询失败：%s: %s；%s" % (type(exc).__name__, exc, MIGRATE_HINT)
        )


# --------------------------------------------------------------------------- #
# 路由
# --------------------------------------------------------------------------- #
router = APIRouter(dependencies=[Depends(require_internal_token)])


def _ensure_positive(value: int, name: str) -> int:
    try:
        number = int(value)
    except Exception:
        raise GraphError(400, "BAD_REQUEST", "%s 必须为正整数" % name)
    if number <= 0:
        raise GraphError(400, "BAD_REQUEST", "%s 必须为正整数" % name)
    return number


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


@router.get("/v1/wms/summary")
def wms_summary() -> Dict[str, Any]:
    """Wms* 各标签/关系计数 + 待入库批次统计（迁移结果核对用）。"""
    started = time.perf_counter()
    # 一次 Cypher 用 COUNT { ... } 子查询统计全部标签/关系（比 10 次独立 round-trip 快一个量级）
    count_query = (
        "RETURN "
        + ", ".join("COUNT { MATCH (n:%s) } AS %s" % (label, label) for label in NODE_LABELS)
        + ", "
        + ", ".join("COUNT { MATCH ()-[r:%s]->() } AS %s" % (rel, rel) for rel in REL_TYPES)
    )
    count_rows = _read(count_query)
    raw_counts = count_rows[0] if count_rows else {}
    nodes: Dict[str, int] = {label: int(raw_counts.get(label, 0) or 0) for label in NODE_LABELS}
    relationships: Dict[str, int] = {rel: int(raw_counts.get(rel, 0) or 0) for rel in REL_TYPES}
    pending_rows = _read(
        "MATCH (b:WmsBatch) WHERE NOT (b)-[:STORED_AT]->(:WmsLocation) "
        "RETURN count(b) AS pendingBatches, coalesce(sum(b.remaining_quantity), 0) AS pendingQuantity"
    )
    pending_batches = int(pending_rows[0]["pendingBatches"]) if pending_rows else 0
    pending_quantity = int(pending_rows[0]["pendingQuantity"]) if pending_rows else 0
    node_total = sum(nodes.values())
    rel_total = sum(relationships.values())
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "wms summary nodes=%s rels=%s pendingBatches=%s %.1fms", node_total, rel_total, pending_batches, elapsed_ms
    )
    return {
        "ok": True,
        "backend": "neo4j",
        "migrated": node_total > 0,
        "nodes": nodes,
        "nodeTotal": node_total,
        "relationships": relationships,
        "relationshipTotal": rel_total,
        "inventory": {
            "storedAtRelations": relationships["STORED_AT"],
            "storedInRelations": relationships["STORED_IN"],
            "derivedRelationTotal": relationships["STORED_AT"] + relationships["STORED_IN"],
            "pendingBatches": pending_batches,
            "pendingQuantity": pending_quantity,
        },
        "elapsedMs": elapsed_ms,
    }


@router.get("/v1/wms/goods/{goods_id}/locations")
def wms_goods_locations(goods_id: int) -> Dict[str, Any]:
    """货物分布（1~2 跳）：WmsGoods → WmsBatch → WmsLocation ← WmsZone ← WmsWarehouse。

    返回：
        goodsName、locations[{warehouse, zone, location, batch, quantity, inventoryStatus}]、
        totalQuantity（已上架库位数量合计）、warehouseCount（涉及的仓库数）；
        另附 pendingBatches / pendingQuantity / inventoryTotalQuantity 便于和 MySQL inventory 对数。
    """
    goods_id = _ensure_positive(goods_id, "goods_id")
    started = time.perf_counter()
    rows = _read(
        "MATCH (g:WmsGoods {id: $goods_id}) "
        "OPTIONAL MATCH (g)-[:HAS_BATCH]->(b:WmsBatch) "
        "OPTIONAL MATCH (b)-[r:STORED_AT]->(l:WmsLocation) "
        "OPTIONAL MATCH (l)<-[:HAS_LOCATION]-(z:WmsZone) "
        "OPTIONAL MATCH (z)<-[:HAS_ZONE]-(w:WmsWarehouse) "
        "RETURN g.id AS goodsId, g.name AS goodsName, g.quantity AS goodsQuantity, "
        "b.id AS batchId, b.status AS batchStatus, b.remaining_quantity AS remainingQuantity, "
        "r.quantity AS quantity, r.inventory_status AS inventoryStatus, "
        "l.id AS locationId, l.name AS locationName, "
        "z.id AS zoneId, z.name AS zoneName, "
        "w.id AS warehouseId, w.name AS warehouseName",
        goods_id=goods_id,
    )
    if not rows:
        raise GraphError(
            404,
            "NOT_FOUND",
            "图库中不存在 goods_id=%d 的 WmsGoods 节点；%s" % (goods_id, MIGRATE_HINT),
        )

    goods_name = rows[0].get("goodsName") or ""
    goods_quantity = rows[0].get("goodsQuantity")

    locations: List[Dict[str, Any]] = []
    located_batches = set()
    pending_map: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        batch_id = row.get("batchId")
        if batch_id is None:
            continue
        # 有 STORED_AT 关系 ⇒ 已上架库位；否则该批次计入待入库（pendingBatches）
        if row.get("locationId") is not None and row.get("quantity") is not None:
            located_batches.add(batch_id)
            locations.append({
                "warehouse": row.get("warehouseName"),
                "zone": row.get("zoneName"),
                "location": row.get("locationName"),
                "batch": batch_id,
                "quantity": int(row.get("quantity") or 0),
                "inventoryStatus": row.get("inventoryStatus") or "",
            })
        else:
            pending_map.setdefault(batch_id, {
                "batch": batch_id,
                "quantity": int(row.get("remainingQuantity") or 0),
                "batchStatus": row.get("batchStatus") or "",
            })
    # 若一个批次既有已上架又有待入库库存（本数据集没有），已上架部分优先，不再列为待入库
    pending_batches = [
        item for batch_id, item in sorted(pending_map.items()) if batch_id not in located_batches
    ]

    locations.sort(key=lambda item: (
        str(item.get("warehouse") or ""),
        str(item.get("zone") or ""),
        str(item.get("location") or ""),
        str(item.get("batch") or ""),
    ))
    total_quantity = sum(item["quantity"] for item in locations)
    warehouse_names = {item["warehouse"] for item in locations if item["warehouse"]}
    pending_quantity = sum(item["quantity"] for item in pending_batches)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "wms goods locations goods_id=%s name=%s located=%d pending=%d total=%d warehouses=%d %.1fms",
        goods_id, goods_name, len(locations), len(pending_batches), total_quantity, len(warehouse_names), elapsed_ms,
    )
    return {
        "ok": True,
        "goodsId": goods_id,
        "goodsName": goods_name,
        "goodsQuantity": goods_quantity,
        "locations": locations,
        "totalQuantity": total_quantity,
        "warehouseCount": len(warehouse_names),
        "batchCount": len({item["batch"] for item in locations} | {item["batch"] for item in pending_batches}),
        "pendingBatches": pending_batches,
        "pendingQuantity": pending_quantity,
        "inventoryTotalQuantity": total_quantity + pending_quantity,
        "note": (
            "totalQuantity 只统计有库位的已上架库存（= sum(locations.quantity)）；"
            "待入库批次没有 STORED_AT 库位关系，单独列在 pendingBatches；"
            "inventoryTotalQuantity = totalQuantity + pendingQuantity"
        ),
        "backend": "neo4j",
        "elapsedMs": elapsed_ms,
    }


@router.get("/v1/wms/warehouses/{warehouse_id}/stock")
def wms_warehouse_stock(warehouse_id: int) -> Dict[str, Any]:
    """某仓库的货物与库位分布：WmsWarehouse → WmsZone → WmsLocation ← WmsBatch ← WmsGoods。"""
    warehouse_id = _ensure_positive(warehouse_id, "warehouse_id")
    started = time.perf_counter()
    rows = _read(
        "MATCH (w:WmsWarehouse {id: $warehouse_id}) "
        "OPTIONAL MATCH (w)-[:HAS_ZONE]->(z:WmsZone) "
        "OPTIONAL MATCH (z)-[:HAS_LOCATION]->(l:WmsLocation) "
        "OPTIONAL MATCH (b:WmsBatch)-[r:STORED_AT]->(l) "
        "OPTIONAL MATCH (g:WmsGoods)-[:HAS_BATCH]->(b) "
        "RETURN w.id AS warehouseId, w.name AS warehouseName, "
        "w.total_slots AS totalSlots, w.available_slots AS availableSlots, w.status AS status, "
        "z.id AS zoneId, z.name AS zoneName, "
        "l.id AS locationId, l.name AS locationName, "
        "g.id AS goodsId, g.name AS goodsName, "
        "b.id AS batchId, r.quantity AS quantity, r.inventory_status AS inventoryStatus",
        warehouse_id=warehouse_id,
    )
    if not rows:
        raise GraphError(
            404,
            "NOT_FOUND",
            "图库中不存在 warehouse_id=%d 的 WmsWarehouse 节点；%s" % (warehouse_id, MIGRATE_HINT),
        )

    first = rows[0]
    warehouse = {
        "id": first.get("warehouseId"),
        "name": first.get("warehouseName") or "",
        "totalSlots": first.get("totalSlots"),
        "availableSlots": first.get("availableSlots"),
        "status": first.get("status") or "",
    }
    locations: List[Dict[str, Any]] = []
    goods_map: Dict[int, Dict[str, Any]] = {}
    all_location_ids = set()
    occupied_location_ids = set()
    for row in rows:
        location_id = row.get("locationId")
        if location_id is not None:
            all_location_ids.add(location_id)
        if row.get("batchId") is None or row.get("locationId") is None:
            continue
        occupied_location_ids.add(location_id)
        quantity = int(row.get("quantity") or 0)
        item = {
            "zone": row.get("zoneName") or "",
            "location": row.get("locationName") or "",
            "goods": row.get("goodsName") or "",
            "batch": row.get("batchId"),
            "quantity": quantity,
            "inventoryStatus": row.get("inventoryStatus") or "",
        }
        locations.append(item)
        goods_id = row.get("goodsId")
        if goods_id is not None:
            entry = goods_map.setdefault(int(goods_id), {
                "goodsId": int(goods_id),
                "goodsName": row.get("goodsName") or "",
                "quantity": 0,
                "batchIds": set(),
                "locationIds": set(),
            })
            entry["quantity"] += quantity
            entry["batchIds"].add(row.get("batchId"))
            entry["locationIds"].add(location_id)

    locations.sort(key=lambda item: (
        str(item.get("zone") or ""), str(item.get("location") or ""), str(item.get("batch") or "")
    ))
    goods_list = []
    for goods_id in sorted(goods_map.keys()):
        entry = goods_map[goods_id]
        goods_list.append({
            "goodsId": entry["goodsId"],
            "goodsName": entry["goodsName"],
            "quantity": entry["quantity"],
            "batchCount": len(entry["batchIds"]),
            "locationCount": len(entry["locationIds"]),
        })
    goods_list.sort(key=lambda item: (-item["quantity"], item["goodsId"]))
    total_quantity = sum(item["quantity"] for item in locations)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "wms warehouse stock warehouse_id=%s name=%s locations=%d occupied=%d goods=%d qty=%d %.1fms",
        warehouse_id, warehouse["name"], len(all_location_ids), len(occupied_location_ids),
        len(goods_list), total_quantity, elapsed_ms,
    )
    return {
        "ok": True,
        "warehouseId": warehouse_id,
        "warehouseName": warehouse["name"],
        "warehouse": warehouse,
        "goods": goods_list,
        "locations": locations,
        "totalQuantity": total_quantity,
        "goodsCount": len(goods_list),
        "locationCount": len(all_location_ids),
        "occupiedLocationCount": len(occupied_location_ids),
        "emptyLocationCount": len(all_location_ids) - len(occupied_location_ids),
        "backend": "neo4j",
        "elapsedMs": elapsed_ms,
    }
