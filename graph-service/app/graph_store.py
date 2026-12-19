"""图存储层：Neo4j 主存储 + SQLite 可选回退（同一 API）。

Neo4j 数据模型（契约 v1 第 2 节）：
    (:Entity {entity_id, name, kb_id, user_id, type, value})
    (:Document {doc_id, kb_id, user_id, filename, chunk_count, updated_at})
    (:Entity)-[:CO_OCCURS {doc_id, weight, kb_id, user_id}]->(:Entity)   # 每条边对应一个文档内实体对
    (:Document)-[:MENTIONS {count}]->(:Entity)                            # count = 该实体在文档中的出现次数

约定：
* Entity.value = 该实体在所有文档 MENTIONS.count 之和（文档删除后自动重算）；
* CO_OCCURS 无方向语义，写入时按 entity_id 字典序固定方向，重复 ingest 幂等（先删旧 doc 图数据再重建）；
* 删除文档时删除 Document 节点、该 doc_id 的 CO_OCCURS 关系，并清理孤立实体；
* 检索按 entity_id 命中实体后取 1 跳子图，context 直接拼给 LLM 使用。
"""
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import config
from .errors import StoreUnavailable
from .extractor import pos_label

try:  # 允许未安装 neo4j 驱动时退化到 SQLite
    from neo4j import GraphDatabase
except Exception:  # pragma: no cover - 仅用于缺少依赖的环境
    GraphDatabase = None

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# 公共工具
# --------------------------------------------------------------------------- #
def node_payload(entity_id: str, name: str, pos: str, value: Any) -> Dict[str, Any]:
    """契约 /v1/graph 节点格式（ECharts 直接可用）。"""
    return {
        "id": str(entity_id),
        "name": name or "",
        "category": pos_label(pos),
        "type": pos or "",
        "value": int(value or 0),
        "label": name or "",
    }


def edge_payload(source: str, target: str, weight: Any) -> Dict[str, Any]:
    """契约 /v1/graph 边格式。"""
    return {
        "source": str(source),
        "target": str(target),
        "label": "共现",
        "relation": "CO_OCCURS",
        "weight": int(weight or 0),
    }


def name_matches_terms(name: str, terms: Sequence[str]) -> bool:
    """实体名与查询词双向包含匹配（terms 已小写）。"""
    low = (name or "").casefold()
    if not low:
        return False
    for term in terms:
        t = (term or "").casefold()
        if t and (t in low or low in t):
            return True
    return False


def build_context(
    nodes: Sequence[Dict[str, Any]],
    edge_rows: Sequence[Dict[str, Any]],
    doc_rows: Sequence[Dict[str, Any]],
    doc_name_by_id: Optional[Dict[str, str]] = None,
    max_chars: Optional[int] = None,
) -> str:
    """拼接给 LLM 的图谱上下文文本。"""
    max_chars = int(max_chars or config.MAX_CONTEXT_CHARS)
    doc_name_by_id = doc_name_by_id or {}
    lines: List[str] = []
    if nodes:
        top = list(nodes)[:10]
        lines.append(
            "图谱命中实体："
            + "、".join(
                f"{n.get('name')}（{n.get('category')}，出现{int(n.get('value') or 0)}次）" for n in top
            )
        )
    name_by_id = {str(n.get("id")): str(n.get("name") or "") for n in nodes}
    edge_lines: List[str] = []
    for edge in sorted(edge_rows, key=lambda item: -int(item.get("weight") or 0)):
        src = str(edge.get("source"))
        dst = str(edge.get("target"))
        a = name_by_id.get(src) or src
        b = name_by_id.get(dst) or dst
        doc_names: List[str] = []
        for doc_id in list(edge.get("doc_ids") or [])[:3]:
            key = str(doc_id)
            doc_names.append(doc_name_by_id.get(key) or f"doc-{doc_id}")
        where = ("于《" + "》《".join(doc_names) + "》") if doc_names else ""
        edge_lines.append(f"{a} 与 {b} 共现{where}（权重 {int(edge.get('weight') or 0)}）")
        if len(edge_lines) >= 12:
            break
    if edge_lines:
        lines.append("实体关系：" + "；".join(edge_lines))
    doc_lines: List[str] = []
    for doc in doc_rows[:8]:
        filename = doc.get("filename") or f"doc-{doc.get('doc_id')}"
        names = [str(n) for n in (doc.get("names") or [])][:8]
        if names:
            doc_lines.append(f"文档《{filename}》涉及实体：" + "、".join(names))
    if doc_lines:
        lines.append("文档线索：" + "；".join(doc_lines))
    if not lines:
        return "知识图谱中未找到与查询匹配的实体。"
    return "\n".join(lines)[:max_chars]


def build_paths(
    matched_ids: Sequence[str],
    node_by_id: Dict[str, Dict[str, Any]],
    edge_rows: Sequence[Dict[str, Any]],
    doc_name_by_id: Optional[Dict[str, str]] = None,
    hops: int = 1,
    max_paths: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """从命中实体出发枚举 <= hops 跳的共现路径（契约 v2 的 paths 字段）。

    返回结构：[{"entities": ["实体A", "实体B", ...], "docs": ["a.md"], "weight": 4}]，最多 max_paths 条：
    * entities：路径上的实体名（按路径顺序；无向路径按 entity_id 规范首尾方向，保证稳定）；
    * docs：路径上各条边来源文档的文件名（去重排序）；
    * weight：路径上各边 weight 之和（边为跨文档聚合权重）。
    同一实体集合的多条路径只保留权重最高的一条；按权重降序、跳数升序排序。
    """
    max_paths = int(max_paths or config.MAX_RETRIEVE_PATHS)
    hops = max(1, int(hops or 1))
    doc_name_by_id = doc_name_by_id or {}
    if not matched_ids or max_paths <= 0:
        return []
    # 无向邻接表：entity_id -> [(邻居 id, 边权重, 来源 doc_id 列表)]
    adjacency: Dict[str, List[Any]] = {}
    for edge in edge_rows or []:
        src = str(edge.get("source"))
        dst = str(edge.get("target"))
        weight = int(edge.get("weight") or 0)
        doc_ids = [str(doc_id) for doc_id in (edge.get("doc_ids") or [])]
        adjacency.setdefault(src, []).append((dst, weight, doc_ids))
        adjacency.setdefault(dst, []).append((src, weight, doc_ids))
    found: Dict[tuple, Dict[str, Any]] = {}
    pool = {"count": 0}
    max_pool = max(max_paths * 200, 2000)

    def walk(path_ids: List[str], weight: int, doc_ids: set) -> None:
        if pool["count"] >= max_pool:
            return
        if len(path_ids) > 1:
            pool["count"] += 1
            key = tuple(sorted(path_ids))
            names = [str(node_by_id.get(entity_id, {}).get("name") or entity_id) for entity_id in path_ids]
            ordered_ids = list(path_ids)
            if ordered_ids[0] > ordered_ids[-1]:
                ordered_ids.reverse()
                names.reverse()
            docs = [doc_name_by_id.get(doc_id) or f"doc-{doc_id}" for doc_id in sorted(doc_ids)]
            current = found.get(key)
            if current is None or weight > int(current["weight"]):
                found[key] = {
                    "entities": names,
                    "docs": docs,
                    "weight": int(weight),
                    "_ids": key,
                    "_len": len(ordered_ids),
                }
        if len(path_ids) - 1 >= hops:
            return
        last = path_ids[-1]
        for neighbor, edge_weight, edge_doc_ids in adjacency.get(last, []):
            if neighbor in path_ids:
                continue
            walk(path_ids + [neighbor], weight + edge_weight, doc_ids | set(edge_doc_ids))

    for start in matched_ids:
        walk([str(start)], 0, set())
        if pool["count"] >= max_pool:
            break
    ranked = sorted(found.values(), key=lambda item: (-int(item["weight"]), item["_len"], item["_ids"]))
    return [
        {"entities": item["entities"], "docs": item["docs"], "weight": int(item["weight"])}
        for item in ranked[:max_paths]
    ]


class _TxProxy:
    """Neo4j 事务代理：执行前把契约标签名翻译为实例实际使用的标签。

    这样所有 Cypher 仍按契约书写（:Entity / :Document），共享 Neo4j 存在
    其他模块的 (:Entity).name 唯一约束时，可无侵入地切换到隔离标签。
    """

    __slots__ = ("_tx", "_translate")

    def __init__(self, tx, translate):
        self._tx = tx
        self._translate = translate

    def run(self, query: str, **parameters):
        return self._tx.run(self._translate(query), **parameters)


class GraphStoreBase:
    """图存储接口。"""

    backend = "unknown"

    def health(self) -> bool:
        raise NotImplementedError

    def ingest(self, doc: Dict[str, Any], entity_rows: List[Dict[str, Any]], pair_rows: List[Dict[str, Any]]) -> Dict[str, int]:
        raise NotImplementedError

    def graph(self, kb_id: int, user_id: Optional[int] = None, limit: int = 300) -> Dict[str, Any]:
        raise NotImplementedError

    def retrieve(
        self,
        terms: Sequence[str],
        kb_id: int,
        user_id: Optional[int],
        top_k: int = 10,
        hops: int = 1,
    ) -> Dict[str, Any]:
        raise NotImplementedError

    def stats(self, kb_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        raise NotImplementedError

    def delete_doc(self, doc_id: int) -> Dict[str, Any]:
        raise NotImplementedError

    def delete_kb(self, kb_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        raise NotImplementedError

    def close(self) -> None:
        pass


# --------------------------------------------------------------------------- #
# Neo4j 实现
# --------------------------------------------------------------------------- #
class Neo4jGraphStore(GraphStoreBase):
    backend = "neo4j"

    def __init__(self, uri: str, auth, database: Optional[str] = None, connect_timeout: float = 3.0):
        if GraphDatabase is None:
            raise RuntimeError("未安装 neo4j Python 驱动（pip install neo4j）")
        self.uri = uri
        self.auth = auth
        self.database = database or None
        self.driver = GraphDatabase.driver(
            uri,
            auth=auth,
            connection_timeout=float(connect_timeout),
            max_connection_lifetime=1800,
            max_connection_pool_size=20,
        )
        self.driver.verify_connectivity()
        self.neo4j_version = self._detect_version()
        # 标签解析：默认严格使用契约标签 Entity/Document；
        # 若共享 Neo4j 上其他模块已占用 (:Entity).name 唯一约束，则自动使用隔离标签。
        self.entity_label, self.document_label = self._resolve_labels()
        self._init_schema()

    # ----- 连接/schema -----
    def _session(self):
        if self.database:
            return self.driver.session(database=self.database)
        return self.driver.session()

    def _detect_version(self) -> str:
        try:
            with self._session() as session:
                record = session.run(
                    "CALL dbms.components() YIELD versions RETURN versions[0] AS v LIMIT 1"
                ).single()
                return str(record["v"]) if record else "unknown"
        except Exception:
            return "unknown"

    @staticmethod
    def _validate_label(label: str, fallback: str) -> str:
        import re

        candidate = (label or "").strip()
        if not candidate:
            return fallback
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", candidate):
            logger.warning("非法 Neo4j 标签 %r，回退为 %s", label, fallback)
            return fallback
        return candidate

    def _detect_shared_entity_constraint(self) -> bool:
        """检测共享 Neo4j 上是否存在其他模块的 (:Entity).name 唯一约束。"""
        try:
            with self._session() as session:
                for record in session.run("SHOW CONSTRAINTS"):
                    data = dict(record)
                    labels = data.get("labelsOrTypes") or []
                    props = data.get("properties") or []
                    if (
                        data.get("type") == "NODE_PROPERTY_UNIQUENESS"
                        and "Entity" in labels
                        and list(props) == ["name"]
                    ):
                        return True
        except Exception as exc:  # 探测失败按“无冲突”处理（契约标签优先）
            logger.warning("检测 Neo4j 既有约束失败（按无冲突处理）：%s", exc)
        return False

    def _resolve_labels(self):
        """确定实体/文档标签：契约标签优先，共享库冲突时自动隔离。"""
        if config.ENTITY_LABEL or config.DOCUMENT_LABEL:
            entity = self._validate_label(config.ENTITY_LABEL, "Entity")
            document = self._validate_label(config.DOCUMENT_LABEL, "Document")
            logger.info("使用环境变量指定的 Neo4j 标签：entity=%s document=%s", entity, document)
            return entity, document
        if self._detect_shared_entity_constraint():
            entity = self._validate_label(config.ISOLATED_ENTITY_LABEL, "KbEntity")
            document = self._validate_label(config.ISOLATED_DOCUMENT_LABEL, "KbDocument")
            logger.warning(
                "检测到共享 Neo4j 上存在其他模块的 (:Entity).name 唯一约束，为避免破坏其数据，"
                "本服务改用隔离标签 entity=%s document=%s（HTTP 契约不变；如需严格 :Entity 请独占 Neo4j 后设置 GRAPH_ENTITY_LABEL=Entity）",
                entity,
                document,
            )
            return entity, document
        return "Entity", "Document"

    def _q(self, cypher: str) -> str:
        """把契约标签名翻译为当前实例实际使用的标签。"""
        if self.entity_label != "Entity":
            cypher = cypher.replace(":Entity", ":" + self.entity_label)
        if self.document_label != "Document":
            cypher = cypher.replace(":Document", ":" + self.document_label)
        return cypher

    def _init_schema(self) -> None:
        entity = self.entity_label
        document = self.document_label
        statements = [
            f"CREATE CONSTRAINT {entity.lower()}_entity_id_unique IF NOT EXISTS "
            f"FOR (e:{entity}) REQUIRE e.entity_id IS UNIQUE",
            f"CREATE CONSTRAINT {document.lower()}_doc_id_unique IF NOT EXISTS "
            f"FOR (d:{document}) REQUIRE d.doc_id IS UNIQUE",
            f"CREATE INDEX {entity.lower()}_kb_user IF NOT EXISTS "
            f"FOR (e:{entity}) ON (e.kb_id, e.user_id)",
            f"CREATE INDEX {document.lower()}_kb IF NOT EXISTS FOR (d:{document}) ON (d.kb_id)",
            "CREATE INDEX cooccurs_doc IF NOT EXISTS FOR ()-[r:CO_OCCURS]-() ON (r.doc_id)",
        ]
        for statement in statements:
            try:
                with self._session() as session:
                    session.run(statement).consume()
            except Exception as exc:  # 低版本/社区版个别索引失败不影响主流程
                logger.warning("Neo4j schema 语句失败（忽略）：%s -> %s", statement, exc)

    def _wrap(self, work):
        """把业务回调包一层标签翻译代理，业务 Cypher 保持契约标签写法。"""
        return lambda tx: work(_TxProxy(tx, self._q))

    def _read(self, work):
        with self._session() as session:
            return session.execute_read(self._wrap(work))

    def _write(self, work):
        with self._session() as session:
            return session.execute_write(self._wrap(work))

    def health(self) -> bool:
        try:
            with self._session() as session:
                session.run("RETURN 1 AS ok").single()
            return True
        except Exception as exc:
            logger.warning("Neo4j 健康检查失败：%s", exc)
            return False

    # ----- 内部事务小工具 -----
    @staticmethod
    def _delete_orphans(tx, kb_id: int) -> int:
        record = tx.run(
            "MATCH (e:Entity {kb_id: $kb_id}) WHERE NOT (e)<-[:MENTIONS]-(:Document) "
            "RETURN count(e) AS c",
            kb_id=int(kb_id),
        ).single()
        count = int(record["c"]) if record else 0
        if count:
            tx.run(
                "MATCH (e:Entity {kb_id: $kb_id}) WHERE NOT (e)<-[:MENTIONS]-(:Document) "
                "DETACH DELETE e",
                kb_id=int(kb_id),
            ).consume()
        return count

    @staticmethod
    def _recompute_values(tx, kb_id: int) -> None:
        tx.run(
            "MATCH (e:Entity {kb_id: $kb_id}) "
            "OPTIONAL MATCH (d:Document)-[m:MENTIONS]->(e) "
            "WITH e, coalesce(sum(m.count), 0) AS v "
            "SET e.value = v",
            kb_id=int(kb_id),
        ).consume()

    # ----- 写入 -----
    def ingest(self, doc: Dict[str, Any], entity_rows: List[Dict[str, Any]], pair_rows: List[Dict[str, Any]]) -> Dict[str, int]:
        doc_id = int(doc["doc_id"])
        kb_id = int(doc["kb_id"])
        user_id = doc.get("user_id")
        filename = doc.get("filename") or f"doc-{doc_id}"
        chunk_count = int(doc.get("chunk_count") or 0)
        updated_at = doc.get("updated_at") or ""

        def _work(tx):
            # 1) 幂等：清掉同 doc_id 的旧图数据（支持更新/重试）
            old = tx.run(
                "MATCH (d:Document {doc_id: $doc_id}) RETURN d.kb_id AS kb_id", doc_id=doc_id
            ).single()
            old_kb = int(old["kb_id"]) if old and old["kb_id"] is not None else None
            tx.run("MATCH ()-[r:CO_OCCURS {doc_id: $doc_id}]->() DELETE r", doc_id=doc_id).consume()
            tx.run("MATCH (d:Document {doc_id: $doc_id}) DETACH DELETE d", doc_id=doc_id).consume()
            if old_kb is not None:
                self._delete_orphans(tx, old_kb)
                self._recompute_values(tx, old_kb)

            # 2) 文档节点
            tx.run(
                "MERGE (d:Document {doc_id: $doc_id}) "
                "SET d.kb_id = $kb_id, d.user_id = $user_id, d.filename = $filename, "
                "d.chunk_count = $chunk_count, d.updated_at = $updated_at",
                doc_id=doc_id,
                kb_id=kb_id,
                user_id=user_id,
                filename=filename,
                chunk_count=chunk_count,
                updated_at=updated_at,
            ).consume()

            # 3) 实体节点 + 文档 MENTIONS
            if entity_rows:
                tx.run(
                    "UNWIND $rows AS row "
                    "MERGE (e:Entity {entity_id: row.entity_id}) "
                    "ON CREATE SET e.name = row.name, e.type = row.type, e.kb_id = row.kb_id, "
                    "              e.user_id = $user_id, e.value = 0 "
                    "SET e.name = row.name, e.type = row.type, e.kb_id = row.kb_id, e.user_id = $user_id "
                    "WITH e, row "
                    "MATCH (d:Document {doc_id: $doc_id}) "
                    "MERGE (d)-[m:MENTIONS]->(e) "
                    "SET m.count = row.count",
                    rows=entity_rows,
                    doc_id=doc_id,
                    user_id=user_id,
                ).consume()

            # 4) 共现关系（同文档同实体对唯一）
            if pair_rows:
                tx.run(
                    "UNWIND $rows AS row "
                    "MATCH (a:Entity {entity_id: row.source}) "
                    "MATCH (b:Entity {entity_id: row.target}) "
                    "MERGE (a)-[r:CO_OCCURS {doc_id: $doc_id}]->(b) "
                    "SET r.weight = row.weight, r.kb_id = $kb_id, r.user_id = $user_id",
                    rows=pair_rows,
                    doc_id=doc_id,
                    kb_id=kb_id,
                    user_id=user_id,
                ).consume()

            # 5) 重算实体 value（出现次数）
            self._recompute_values(tx, kb_id)
            return {"nodes": len(entity_rows), "edges": len(pair_rows)}

        return self._write(_work)

    # ----- 查询 -----
    def graph(self, kb_id: int, user_id: Optional[int] = None, limit: int = 300) -> Dict[str, Any]:
        def _read(tx):
            node_rows = tx.run(
                "MATCH (e:Entity) "
                "WHERE e.kb_id = $kb_id AND ($user_id IS NULL OR e.user_id = $user_id) "
                "RETURN e.entity_id AS id, e.name AS name, e.type AS type, coalesce(e.value, 0) AS value "
                "ORDER BY coalesce(e.value, 0) DESC, e.name ASC LIMIT $limit",
                kb_id=int(kb_id),
                user_id=user_id,
                limit=int(limit),
            ).data()
            ids = [row["id"] for row in node_rows]
            edge_rows: List[Dict[str, Any]] = []
            if len(ids) >= 2:
                edge_rows = tx.run(
                    "MATCH (a:Entity)-[r:CO_OCCURS]->(b:Entity) "
                    "WHERE a.kb_id = $kb_id AND b.kb_id = $kb_id "
                    "  AND ($user_id IS NULL OR (a.user_id = $user_id AND b.user_id = $user_id)) "
                    "  AND a.entity_id IN $ids AND b.entity_id IN $ids "
                    "RETURN a.entity_id AS source, b.entity_id AS target, sum(r.weight) AS weight, "
                    "       collect(DISTINCT r.doc_id) AS doc_ids "
                    "ORDER BY weight DESC LIMIT $limit",
                    kb_id=int(kb_id),
                    user_id=user_id,
                    ids=ids,
                    limit=max(int(limit) * 4, 100),
                ).data()
            return node_rows, edge_rows

        node_rows, edge_rows = self._read(_read)
        return {
            "nodes": [node_payload(row["id"], row["name"], row["type"], row["value"]) for row in node_rows],
            "edges": [edge_payload(row["source"], row["target"], row["weight"]) for row in edge_rows],
        }

    def retrieve(
        self,
        terms: Sequence[str],
        kb_id: int,
        user_id: Optional[int],
        top_k: int = 10,
        hops: int = 1,
    ) -> Dict[str, Any]:
        terms = [str(t).casefold() for t in (terms or []) if str(t).strip()]
        if not terms:
            return {"nodes": [], "edges": [], "context": "未提供有效查询词。", "matched": [], "paths": []}
        top_k = max(1, int(top_k))
        hops = max(1, min(int(hops or 1), config.MAX_RETRIEVE_HOPS))
        node_limit = max(top_k * 4 * hops, 40 * hops)
        edge_limit = max(top_k * 6 * hops, 80 * hops)

        def _read(tx):
            matched_rows = tx.run(
                "MATCH (e:Entity) "
                "WHERE e.kb_id = $kb_id AND ($user_id IS NULL OR e.user_id = $user_id) "
                "  AND any(t IN $terms WHERE toLower(e.name) CONTAINS t OR t CONTAINS toLower(e.name)) "
                "RETURN e.entity_id AS id, e.name AS name, e.type AS type, coalesce(e.value, 0) AS value "
                "ORDER BY value DESC, size(e.name) DESC LIMIT $limit",
                kb_id=int(kb_id),
                user_id=user_id,
                terms=terms,
                limit=max(top_k * 2, 5),
            ).data()
            matched_ids = [row["id"] for row in matched_rows]
            if not matched_ids:
                return [], [], [], [], {}, []
            node_rows = tx.run(
                "MATCH (e:Entity) WHERE e.entity_id IN $ids "
                f"OPTIONAL MATCH (e)-[:CO_OCCURS*1..{hops}]-(n:Entity) "
                "WHERE n.kb_id = $kb_id AND ($user_id IS NULL OR n.user_id = $user_id) "
                "WITH collect(DISTINCT e) + collect(DISTINCT n) AS ns "
                "UNWIND ns AS node WITH DISTINCT node WHERE node IS NOT NULL "
                "RETURN node.entity_id AS id, node.name AS name, node.type AS type, "
                "       coalesce(node.value, 0) AS value "
                "ORDER BY value DESC LIMIT $limit",
                ids=matched_ids,
                kb_id=int(kb_id),
                user_id=user_id,
                limit=node_limit,
            ).data()
            node_ids = [row["id"] for row in node_rows]
            edge_rows: List[Dict[str, Any]] = []
            if len(node_ids) >= 2:
                edge_rows = tx.run(
                    "MATCH (a:Entity)-[r:CO_OCCURS]->(b:Entity) "
                    "WHERE a.kb_id = $kb_id AND b.kb_id = $kb_id "
                    "  AND ($user_id IS NULL OR (a.user_id = $user_id AND b.user_id = $user_id)) "
                    "  AND a.entity_id IN $ids AND b.entity_id IN $ids "
                    "RETURN a.entity_id AS source, b.entity_id AS target, sum(r.weight) AS weight, "
                    "       collect(DISTINCT r.doc_id) AS doc_ids "
                    "ORDER BY weight DESC LIMIT $limit",
                    kb_id=int(kb_id),
                    user_id=user_id,
                    ids=node_ids,
                    limit=edge_limit,
                ).data()
            doc_rows = tx.run(
                "MATCH (d:Document {kb_id: $kb_id})-[:MENTIONS]->(e:Entity) "
                "WHERE e.entity_id IN $ids "
                "RETURN d.doc_id AS doc_id, d.filename AS filename, "
                "       collect(DISTINCT e.name) AS names "
                "ORDER BY doc_id LIMIT 20",
                kb_id=int(kb_id),
                ids=node_ids,
            ).data()
            doc_ids = sorted({str(doc_id) for row in edge_rows for doc_id in (row.get("doc_ids") or [])})
            doc_names: Dict[str, str] = {}
            if doc_ids:
                for row in tx.run(
                    "MATCH (d:Document) WHERE toString(d.doc_id) IN $doc_ids "
                    "RETURN toString(d.doc_id) AS doc_id, d.filename AS filename",
                    doc_ids=doc_ids,
                ).data():
                    doc_names[str(row["doc_id"])] = row["filename"] or ""
            return matched_rows, node_rows, edge_rows, doc_rows, doc_names, matched_ids

        matched_rows, node_rows, edge_rows, doc_rows, doc_names, matched_ids = self._read(_read)
        nodes = [node_payload(row["id"], row["name"], row["type"], row["value"]) for row in node_rows]
        edges = [edge_payload(row["source"], row["target"], row["weight"]) for row in edge_rows]
        context = build_context(nodes, edge_rows, doc_rows, doc_names)
        node_by_id = {str(row["id"]): row for row in node_rows}
        paths = build_paths(
            matched_ids,
            node_by_id,
            edge_rows,
            doc_names,
            hops=hops,
            max_paths=config.MAX_RETRIEVE_PATHS,
        )
        return {
            "nodes": nodes,
            "edges": edges,
            "context": context,
            "matched": [row["name"] for row in matched_rows],
            "paths": paths,
        }

    def stats(self, kb_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        """契约 v2：GET /v1/stats/{kb_id} -> entities/documents/relations。"""
        kb_id = int(kb_id)

        def _read(tx):
            entities = tx.run(
                "MATCH (e:Entity) WHERE e.kb_id = $kb_id AND ($user_id IS NULL OR e.user_id = $user_id) "
                "RETURN count(e) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            documents = tx.run(
                "MATCH (d:Document) WHERE d.kb_id = $kb_id AND ($user_id IS NULL OR d.user_id = $user_id) "
                "RETURN count(d) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            # relations 与 /v1/graph 的边语义保持一致：同一实体对跨多个文档共现时去重计 1 条
            relations = tx.run(
                "MATCH (a:Entity)-[r:CO_OCCURS]->(b:Entity) "
                "WHERE a.kb_id = $kb_id AND b.kb_id = $kb_id "
                "  AND ($user_id IS NULL OR (a.user_id = $user_id AND b.user_id = $user_id)) "
                "RETURN count(DISTINCT a.entity_id + '|' + b.entity_id) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            relations_raw = tx.run(
                "MATCH ()-[r:CO_OCCURS]->() "
                "WHERE r.kb_id = $kb_id AND ($user_id IS NULL OR r.user_id = $user_id) "
                "RETURN count(r) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            return int(entities), int(documents), int(relations), int(relations_raw)

        entities, documents, relations, relations_raw = self._read(_read)
        return {
            "kb_id": kb_id,
            "entities": entities,
            "documents": documents,
            "relations": relations,
            "relations_raw": relations_raw,
        }

    # ----- 删除 -----
    def delete_doc(self, doc_id: int) -> Dict[str, Any]:
        doc_id = int(doc_id)

        def _work(tx):
            info = tx.run(
                "MATCH (d:Document {doc_id: $doc_id}) RETURN d.kb_id AS kb_id", doc_id=doc_id
            ).single()
            kb_id = int(info["kb_id"]) if info and info["kb_id"] is not None else None
            rel_record = tx.run(
                "MATCH ()-[r:CO_OCCURS {doc_id: $doc_id}]->() RETURN count(r) AS c", doc_id=doc_id
            ).single()
            relationships = int(rel_record["c"]) if rel_record else 0
            doc_record = tx.run(
                "MATCH (d:Document {doc_id: $doc_id}) RETURN count(d) AS c", doc_id=doc_id
            ).single()
            documents = int(doc_record["c"]) if doc_record else 0
            tx.run("MATCH ()-[r:CO_OCCURS {doc_id: $doc_id}]->() DELETE r", doc_id=doc_id).consume()
            tx.run("MATCH (d:Document {doc_id: $doc_id}) DETACH DELETE d", doc_id=doc_id).consume()
            entities = 0
            if kb_id is not None:
                entities = self._delete_orphans(tx, kb_id)
                self._recompute_values(tx, kb_id)
            return {
                "doc_id": doc_id,
                "kb_id": kb_id,
                "documents": documents,
                "relationships": relationships,
                "entities": entities,
                "deleted": documents + relationships + entities,
            }

        return self._write(_work)

    def delete_kb(self, kb_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        kb_id = int(kb_id)

        def _work(tx):
            entities = tx.run(
                "MATCH (e:Entity) WHERE e.kb_id = $kb_id AND ($user_id IS NULL OR e.user_id = $user_id) "
                "RETURN count(e) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            documents = tx.run(
                "MATCH (d:Document) WHERE d.kb_id = $kb_id AND ($user_id IS NULL OR d.user_id = $user_id) "
                "RETURN count(d) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            relationships = tx.run(
                "MATCH ()-[r:CO_OCCURS]->() "
                "WHERE r.kb_id = $kb_id AND ($user_id IS NULL OR r.user_id = $user_id) "
                "RETURN count(r) AS c",
                kb_id=kb_id,
                user_id=user_id,
            ).single()["c"]
            tx.run(
                "MATCH (e:Entity) WHERE e.kb_id = $kb_id AND ($user_id IS NULL OR e.user_id = $user_id) "
                "DETACH DELETE e",
                kb_id=kb_id,
                user_id=user_id,
            ).consume()
            tx.run(
                "MATCH (d:Document) WHERE d.kb_id = $kb_id AND ($user_id IS NULL OR d.user_id = $user_id) "
                "DETACH DELETE d",
                kb_id=kb_id,
                user_id=user_id,
            ).consume()
            return {
                "kb_id": kb_id,
                "documents": int(documents),
                "relationships": int(relationships),
                "entities": int(entities),
                "deleted": int(entities) + int(documents) + int(relationships),
            }

        return self._write(_work)

    def close(self) -> None:
        try:
            self.driver.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# SQLite 回退实现（Neo4j 不可用时的同 API 降级方案）
# --------------------------------------------------------------------------- #
class SQLiteGraphStore(GraphStoreBase):
    backend = "sqlite"

    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        try:
            self.conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    kb_id INTEGER NOT NULL,
                    user_id INTEGER,
                    filename TEXT,
                    chunk_count INTEGER DEFAULT 0,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS entities (
                    entity_id TEXT PRIMARY KEY,
                    kb_id INTEGER NOT NULL,
                    user_id INTEGER,
                    name TEXT NOT NULL,
                    type TEXT,
                    value INTEGER DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_entities_kb ON entities(kb_id, user_id);
                CREATE INDEX IF NOT EXISTS idx_entities_name ON entities(name);
                CREATE TABLE IF NOT EXISTS mentions (
                    doc_id TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    count INTEGER DEFAULT 0,
                    PRIMARY KEY (doc_id, entity_id)
                );
                CREATE TABLE IF NOT EXISTS cooccurs (
                    doc_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    target TEXT NOT NULL,
                    kb_id INTEGER NOT NULL,
                    user_id INTEGER,
                    weight INTEGER DEFAULT 0,
                    PRIMARY KEY (doc_id, source, target)
                );
                CREATE INDEX IF NOT EXISTS idx_cooccurs_kb ON cooccurs(kb_id, user_id);
                CREATE INDEX IF NOT EXISTS idx_cooccurs_source ON cooccurs(source);
                CREATE INDEX IF NOT EXISTS idx_cooccurs_target ON cooccurs(target);
                """
            )

    def health(self) -> bool:
        try:
            with self._lock:
                self.conn.execute("SELECT 1").fetchone()
            return True
        except Exception:
            return False

    # ----- 内部工具 -----
    def _cleanup_orphans_locked(self, kb_id: int) -> int:
        cursor = self.conn.execute(
            "DELETE FROM entities WHERE kb_id = ? "
            "AND entity_id NOT IN (SELECT entity_id FROM mentions)",
            (int(kb_id),),
        )
        return max(int(cursor.rowcount or 0), 0)

    def _recompute_values_locked(self, kb_id: int) -> None:
        self.conn.execute(
            "UPDATE entities SET value = COALESCE("
            "(SELECT SUM(count) FROM mentions m WHERE m.entity_id = entities.entity_id), 0) "
            "WHERE kb_id = ?",
            (int(kb_id),),
        )

    @staticmethod
    def _placeholders(size: int) -> str:
        return ",".join("?" for _ in range(max(size, 1)))

    def _entity_rows_locked(self, kb_id: int, user_id: Optional[int], limit: Optional[int] = None) -> List[sqlite3.Row]:
        sql = (
            "SELECT entity_id, name, type, COALESCE(value, 0) AS value FROM entities "
            "WHERE kb_id = ?"
        )
        params: List[Any] = [int(kb_id)]
        if user_id is not None:
            sql += " AND user_id = ?"
            params.append(int(user_id))
        sql += " ORDER BY value DESC, name ASC"
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        return self.conn.execute(sql, params).fetchall()

    def _node_rows_by_ids_locked(self, ids: Sequence[str]) -> Dict[str, sqlite3.Row]:
        if not ids:
            return {}
        sql = (
            f"SELECT entity_id, name, type, COALESCE(value, 0) AS value FROM entities "
            f"WHERE entity_id IN ({self._placeholders(len(ids))})"
        )
        return {row["entity_id"]: row for row in self.conn.execute(sql, list(ids)).fetchall()}

    def _edges_among_locked(
        self, kb_id: int, user_id: Optional[int], ids: Sequence[str], limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        ids = [str(i) for i in ids]
        if len(ids) < 2:
            return []
        sql = (
            "SELECT source, target, SUM(weight) AS weight, GROUP_CONCAT(DISTINCT doc_id) AS doc_ids "
            "FROM cooccurs WHERE kb_id = ?"
        )
        params: List[Any] = [int(kb_id)]
        if user_id is not None:
            sql += " AND (user_id IS NULL OR user_id = ?)"
            params.append(int(user_id))
        placeholders = self._placeholders(len(ids))
        sql += f" AND source IN ({placeholders}) AND target IN ({placeholders})"
        params.extend(ids)
        params.extend(ids)
        sql += " GROUP BY source, target ORDER BY weight DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        return [self._normalize_edge_row(row) for row in self.conn.execute(sql, params).fetchall()]

    @staticmethod
    def _normalize_edge_row(row: sqlite3.Row) -> Dict[str, Any]:
        doc_ids: List[Any] = []
        for raw in str(row["doc_ids"] or "").split(","):
            raw = raw.strip()
            if not raw:
                continue
            doc_ids.append(int(raw) if raw.lstrip("-").isdigit() else raw)
        return {
            "source": row["source"],
            "target": row["target"],
            "weight": int(row["weight"] or 0),
            "doc_ids": doc_ids,
        }

    def _docs_of_entities_locked(self, kb_id: int, ids: Sequence[str]) -> List[Dict[str, Any]]:
        ids = [str(i) for i in ids]
        if not ids:
            return []
        sql = (
            "SELECT d.doc_id AS doc_id, d.filename AS filename, e.name AS entity_name "
            "FROM mentions m JOIN documents d ON d.doc_id = m.doc_id "
            "JOIN entities e ON e.entity_id = m.entity_id "
            f"WHERE d.kb_id = ? AND m.entity_id IN ({self._placeholders(len(ids))}) "
            "ORDER BY d.doc_id"
        )
        grouped: Dict[str, Dict[str, Any]] = {}
        for row in self.conn.execute(sql, [int(kb_id)] + ids).fetchall():
            key = str(row["doc_id"])
            group = grouped.setdefault(key, {"doc_id": row["doc_id"], "filename": row["filename"], "names": []})
            if row["entity_name"] not in group["names"]:
                group["names"].append(row["entity_name"])
        return list(grouped.values())

    def _doc_names_locked(self, doc_ids: Sequence[Any]) -> Dict[str, str]:
        doc_ids = [str(d) for d in doc_ids]
        if not doc_ids:
            return {}
        sql = f"SELECT doc_id, filename FROM documents WHERE doc_id IN ({self._placeholders(len(doc_ids))})"
        return {
            str(row["doc_id"]): row["filename"] or ""
            for row in self.conn.execute(sql, doc_ids).fetchall()
        }

    # ----- 写入 -----
    def ingest(self, doc: Dict[str, Any], entity_rows: List[Dict[str, Any]], pair_rows: List[Dict[str, Any]]) -> Dict[str, int]:
        doc_id = str(int(doc["doc_id"]))
        kb_id = int(doc["kb_id"])
        user_id = doc.get("user_id")
        with self._lock, self.conn:
            old = self.conn.execute("SELECT kb_id FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
            old_kb = int(old["kb_id"]) if old else None
            self._delete_doc_locked(doc_id, cleanup_kb=old_kb)
            self.conn.execute(
                "INSERT OR REPLACE INTO documents(doc_id, kb_id, user_id, filename, chunk_count, updated_at) "
                "VALUES(?,?,?,?,?,?)",
                (
                    doc_id,
                    kb_id,
                    user_id,
                    doc.get("filename") or f"doc-{doc_id}",
                    int(doc.get("chunk_count") or 0),
                    doc.get("updated_at") or "",
                ),
            )
            for row in entity_rows:
                self.conn.execute(
                    "INSERT INTO entities(entity_id, kb_id, user_id, name, type, value) VALUES(?,?,?,?,?,0) "
                    "ON CONFLICT(entity_id) DO UPDATE SET name = excluded.name, type = excluded.type, "
                    "kb_id = excluded.kb_id, user_id = excluded.user_id",
                    (str(row["entity_id"]), kb_id, user_id, row["name"], row["type"]),
                )
                self.conn.execute(
                    "INSERT OR REPLACE INTO mentions(doc_id, entity_id, count) VALUES(?,?,?)",
                    (doc_id, str(row["entity_id"]), int(row.get("count") or 0)),
                )
            for row in pair_rows:
                self.conn.execute(
                    "INSERT OR REPLACE INTO cooccurs(doc_id, source, target, kb_id, user_id, weight) "
                    "VALUES(?,?,?,?,?,?)",
                    (doc_id, str(row["source"]), str(row["target"]), kb_id, user_id, int(row.get("weight") or 0)),
                )
            self._recompute_values_locked(kb_id)
        return {"nodes": len(entity_rows), "edges": len(pair_rows)}

    def _delete_doc_locked(self, doc_id: str, cleanup_kb: Optional[int] = None) -> Dict[str, int]:
        doc_id = str(doc_id)
        row = self.conn.execute("SELECT kb_id FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
        kb_id = int(row["kb_id"]) if row else cleanup_kb
        rel = self.conn.execute("SELECT COUNT(*) AS c FROM cooccurs WHERE doc_id = ?", (doc_id,)).fetchone()["c"]
        doc_c = 1 if row else 0
        self.conn.execute("DELETE FROM cooccurs WHERE doc_id = ?", (doc_id,))
        self.conn.execute("DELETE FROM mentions WHERE doc_id = ?", (doc_id,))
        self.conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        orphan = 0
        if kb_id is not None:
            orphan = self._cleanup_orphans_locked(int(kb_id))
            self._recompute_values_locked(int(kb_id))
        return {
            "kb_id": kb_id,
            "documents": doc_c,
            "relationships": int(rel),
            "entities": orphan,
            "deleted": doc_c + int(rel) + orphan,
        }

    # ----- 查询 -----
    def graph(self, kb_id: int, user_id: Optional[int] = None, limit: int = 300) -> Dict[str, Any]:
        with self._lock:
            rows = self._entity_rows_locked(kb_id, user_id, limit)
            nodes = [node_payload(row["entity_id"], row["name"], row["type"], row["value"]) for row in rows]
            ids = [row["entity_id"] for row in rows]
            edge_rows = self._edges_among_locked(kb_id, user_id, ids, limit=max(int(limit) * 4, 100))
            edges = [edge_payload(row["source"], row["target"], row["weight"]) for row in edge_rows]
        return {"nodes": nodes, "edges": edges}

    def retrieve(
        self,
        terms: Sequence[str],
        kb_id: int,
        user_id: Optional[int],
        top_k: int = 10,
        hops: int = 1,
    ) -> Dict[str, Any]:
        terms = [str(t).casefold() for t in (terms or []) if str(t).strip()]
        if not terms:
            return {"nodes": [], "edges": [], "context": "未提供有效查询词。", "matched": [], "paths": []}
        top_k = max(1, int(top_k))
        hops = max(1, min(int(hops or 1), config.MAX_RETRIEVE_HOPS))
        node_limit = max(top_k * 4 * hops, 40 * hops)
        edge_limit = max(top_k * 6 * hops, 80 * hops)
        with self._lock:
            rows = self._entity_rows_locked(kb_id, user_id)
            matched_rows = [row for row in rows if name_matches_terms(row["name"], terms)]
            matched_rows.sort(key=lambda row: (-int(row["value"] or 0), -len(row["name"] or "")))
            matched_rows = matched_rows[: max(top_k * 2, 5)]
            if not matched_rows:
                return {"nodes": [], "edges": [], "context": "知识图谱中未找到与查询匹配的实体。", "matched": [], "paths": []}
            matched_ids = [row["entity_id"] for row in matched_rows]
            # 按 hops 层 BFS 扩展邻居（1 跳默认；2 跳用于高级 GraphRAG）
            all_ids = set(matched_ids)
            frontier = set(matched_ids)
            for _depth in range(hops):
                frontier_ids = sorted(frontier)
                if not frontier_ids:
                    break
                placeholders = self._placeholders(len(frontier_ids))
                sql = "SELECT source, target FROM cooccurs WHERE kb_id = ?"
                params: List[Any] = [int(kb_id)]
                if user_id is not None:
                    sql += " AND (user_id IS NULL OR user_id = ?)"
                    params.append(int(user_id))
                sql += f" AND (source IN ({placeholders}) OR target IN ({placeholders}))"
                params.extend(frontier_ids)
                params.extend(frontier_ids)
                neighbors: set = set()
                for row in self.conn.execute(sql, params).fetchall():
                    for entity_id in (row["source"], row["target"]):
                        if entity_id not in all_ids:
                            neighbors.add(entity_id)
                all_ids |= neighbors
                frontier = neighbors
            node_rows_map = self._node_rows_by_ids_locked(sorted(all_ids))
            node_items = list(node_rows_map.items())
            node_items.sort(key=lambda item: (-int(item[1]["value"] or 0), item[1]["name"] or ""))
            node_items = node_items[:node_limit]
            nodes = [
                node_payload(row["entity_id"], row["name"], row["type"], row["value"])
                for _, row in node_items
            ]
            node_by_id = {entity_id: {"name": row["name"]} for entity_id, row in node_items}
            keep_ids = [entity_id for entity_id, _ in node_items]
            edge_rows = self._edges_among_locked(kb_id, user_id, keep_ids, limit=edge_limit)
            edges = [edge_payload(row["source"], row["target"], row["weight"]) for row in edge_rows]
            doc_rows = self._docs_of_entities_locked(kb_id, keep_ids)
            doc_ids = sorted({str(doc_id) for row in edge_rows for doc_id in (row.get("doc_ids") or [])})
            doc_names = self._doc_names_locked(doc_ids)
            context = build_context(nodes, edge_rows, doc_rows, doc_names)
            paths = build_paths(
                matched_ids,
                node_by_id,
                edge_rows,
                doc_names,
                hops=hops,
                max_paths=config.MAX_RETRIEVE_PATHS,
            )
            return {
                "nodes": nodes,
                "edges": edges,
                "context": context,
                "matched": [row["name"] for row in matched_rows],
                "paths": paths,
            }

    def stats(self, kb_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        """契约 v2：GET /v1/stats/{kb_id} -> entities/documents/relations（SQLite 回退同语义）。"""
        kb_id = int(kb_id)
        with self._lock:
            if user_id is None:
                entities = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM entities WHERE kb_id = ?", (kb_id,)
                ).fetchone()["c"]
                documents = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM documents WHERE kb_id = ?", (kb_id,)
                ).fetchone()["c"]
                relations = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM "
                    "(SELECT DISTINCT source, target FROM cooccurs WHERE kb_id = ?)", (kb_id,)
                ).fetchone()["c"]
                relations_raw = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM cooccurs WHERE kb_id = ?", (kb_id,)
                ).fetchone()["c"]
            else:
                uid = int(user_id)
                entities = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM entities WHERE kb_id = ? AND user_id = ?", (kb_id, uid)
                ).fetchone()["c"]
                documents = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM documents WHERE kb_id = ? AND user_id = ?", (kb_id, uid)
                ).fetchone()["c"]
                relations = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM "
                    "(SELECT DISTINCT source, target FROM cooccurs WHERE kb_id = ? AND user_id = ?)",
                    (kb_id, uid),
                ).fetchone()["c"]
                relations_raw = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM cooccurs WHERE kb_id = ? AND user_id = ?", (kb_id, uid)
                ).fetchone()["c"]
        return {
            "kb_id": kb_id,
            "entities": int(entities),
            "documents": int(documents),
            "relations": int(relations),
            "relations_raw": int(relations_raw),
        }

    # ----- 删除 -----
    def delete_doc(self, doc_id: int) -> Dict[str, Any]:
        with self._lock, self.conn:
            result = self._delete_doc_locked(str(int(doc_id)))
        result["doc_id"] = int(doc_id)
        return result

    def delete_kb(self, kb_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        kb_id = int(kb_id)
        with self._lock, self.conn:
            if user_id is None:
                entities = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM entities WHERE kb_id = ?", (kb_id,)
                ).fetchone()["c"]
                documents = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM documents WHERE kb_id = ?", (kb_id,)
                ).fetchone()["c"]
                relationships = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM cooccurs WHERE kb_id = ?", (kb_id,)
                ).fetchone()["c"]
                self.conn.execute("DELETE FROM cooccurs WHERE kb_id = ?", (kb_id,))
                self.conn.execute(
                    "DELETE FROM mentions WHERE doc_id IN (SELECT doc_id FROM documents WHERE kb_id = ?)",
                    (kb_id,),
                )
                self.conn.execute("DELETE FROM documents WHERE kb_id = ?", (kb_id,))
                self.conn.execute("DELETE FROM entities WHERE kb_id = ?", (kb_id,))
            else:
                uid = int(user_id)
                entities = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM entities WHERE kb_id = ? AND user_id = ?", (kb_id, uid)
                ).fetchone()["c"]
                documents = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM documents WHERE kb_id = ? AND user_id = ?", (kb_id, uid)
                ).fetchone()["c"]
                relationships = self.conn.execute(
                    "SELECT COUNT(*) AS c FROM cooccurs WHERE kb_id = ? AND user_id = ?", (kb_id, uid)
                ).fetchone()["c"]
                self.conn.execute("DELETE FROM cooccurs WHERE kb_id = ? AND user_id = ?", (kb_id, uid))
                self.conn.execute(
                    "DELETE FROM mentions WHERE doc_id IN "
                    "(SELECT doc_id FROM documents WHERE kb_id = ? AND user_id = ?)",
                    (kb_id, uid),
                )
                self.conn.execute("DELETE FROM documents WHERE kb_id = ? AND user_id = ?", (kb_id, uid))
                self.conn.execute("DELETE FROM entities WHERE kb_id = ? AND user_id = ?", (kb_id, uid))
        return {
            "kb_id": kb_id,
            "documents": int(documents),
            "relationships": int(relationships),
            "entities": int(entities),
            "deleted": int(entities) + int(documents) + int(relationships),
        }

    def close(self) -> None:
        try:
            with self._lock:
                self.conn.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# 存储工厂与全局单例
# --------------------------------------------------------------------------- #
_store: Optional[GraphStoreBase] = None
_store_error: str = ""
_store_lock = threading.RLock()


def create_store() -> Optional[GraphStoreBase]:
    """按配置创建存储：auto 先 Neo4j 失败回退 SQLite；neo4j 强制；sqlite 强制回退。"""
    backend = (config.GRAPH_BACKEND or "auto").strip().lower()
    if backend in ("neo4j", "auto"):
        try:
            store = Neo4jGraphStore(
                config.NEO4J_URI,
                config.neo4j_auth(),
                config.NEO4J_DATABASE or None,
                config.NEO4J_CONNECT_TIMEOUT,
            )
            logger.info(
                "Neo4j 已连接：%s（版本 %s，auth=%s）",
                config.NEO4J_URI,
                store.neo4j_version,
                "none" if config.neo4j_auth() is None else "basic",
            )
            return store
        except Exception as exc:
            if backend == "neo4j":
                logger.error("Neo4j 连接失败（GRAPH_BACKEND=neo4j，不回退）：%s", exc)
                return None
            logger.warning("Neo4j 不可用，回退 SQLite 图存储：%s", exc)
    if backend in ("sqlite", "auto"):
        try:
            store = SQLiteGraphStore(config.SQLITE_PATH)
            logger.info("已启用 SQLite 图存储回退：%s", config.SQLITE_PATH)
            return store
        except Exception as exc:
            logger.error("SQLite 图存储初始化失败：%s", exc)
            return None
    raise RuntimeError(f"未知 GRAPH_BACKEND 配置：{config.GRAPH_BACKEND}")


def init_store(force: bool = False) -> Optional[GraphStoreBase]:
    """初始化（或复用）全局图存储。"""
    global _store, _store_error
    with _store_lock:
        if _store is not None and not force:
            return _store
        if force:
            close_store()
        try:
            _store = create_store()
            _store_error = "" if _store is not None else "图存储创建失败"
        except Exception as exc:
            logger.exception("图存储初始化异常")
            _store = None
            _store_error = str(exc)
        return _store


def get_store() -> GraphStoreBase:
    """获取可用图存储；不可用时抛 503。"""
    store = init_store()
    if store is None:
        raise StoreUnavailable(f"图数据库不可用：Neo4j 连接失败且未启用 SQLite 回退（{_store_error}）")
    return store


def store_error() -> str:
    return _store_error


def close_store() -> None:
    global _store
    with _store_lock:
        if _store is not None:
            try:
                _store.close()
            except Exception:
                pass
            _store = None
