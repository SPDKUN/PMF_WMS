"""graph-service 入口：PMF_WMS 阶段2 GraphRAG 基础服务（端口 8003）。

严格实现《阶段2 任务2/3（RAG + GraphRAG）接口契约 v1》第 2 节，
并按《阶段2 高级功能契约 v2》第 3 节扩展：
    GET    /health                       {"status":"ok","neo4j":true}
    POST   /v1/ingest                    实体/共现抽取并写入图库
    POST   /v1/retrieve                  实体匹配 + 1~2 跳子图 + 路径(paths) + LLM 上下文
    GET    /v1/graph/{kb_id}             前端 ECharts 图数据
    GET    /v1/stats/{kb_id}             图谱规模统计（entities/documents/relations）【v2】
    DELETE /v1/doc/{doc_id}              删除文档图数据并清理孤立实体
    DELETE /v1/kb/{kb_id}                删除知识库图数据

内部鉴权：请求头 X-Internal-Token 必须等于 GRAPH_INTERNAL_TOKEN（默认 dev-graph-token），
/health 与 / 不鉴权，便于探活。
"""
import logging
import time
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config, extractor, graph_store
from .errors import GraphError

# --------------------------------------------------------------------------- #
# 日志：控制台 + 按大小轮转的文件（服务目录下 logs/graph-service.log，10MB x 5 份）
# --------------------------------------------------------------------------- #
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FORMAT = "%(asctime)s [%(levelname)s] [graph-service] %(name)s: %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(),  # 控制台输出（保持原有行为）
        RotatingFileHandler(
            LOG_DIR / "graph-service.log",
            maxBytes=10 * 1024 * 1024,  # 单文件 10MB
            backupCount=5,              # 最多保留 5 个轮转备份
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("graph-service")


# --------------------------------------------------------------------------- #
# 生命周期
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info(
        "graph-service 启动：host=%s port=%s backend=%s neo4j=%s token=%s",
        config.HOST,
        config.PORT,
        config.GRAPH_BACKEND,
        config.NEO4J_URI,
        "configured" if config.INTERNAL_TOKEN else "disabled",
    )
    store = graph_store.init_store()
    if store is None:
        logger.error("图存储初始化失败：/v1/* 接口将返回 503")
    else:
        logger.info("图存储就绪：backend=%s", store.backend)
    yield
    graph_store.close_store()
    logger.info("graph-service 已停止")


app = FastAPI(
    title="PMF_WMS graph-service",
    description="PMF_WMS 阶段2 GraphRAG 基础服务（Neo4j 实体/共现图）",
    version=config.SERVICE_VERSION,
    lifespan=lifespan,
)


# --------------------------------------------------------------------------- #
# 异常处理：统一 {"ok": false, "code": ..., "message": ...}
# --------------------------------------------------------------------------- #
@app.exception_handler(GraphError)
async def _handle_graph_error(_request, exc: GraphError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "code": exc.code, "message": exc.message},
    )


@app.exception_handler(RequestValidationError)
async def _handle_validation_error(_request, exc: RequestValidationError):
    parts: List[str] = []
    for item in exc.errors():
        loc = ".".join(str(x) for x in item.get("loc", []))
        parts.append(f"{loc}: {item.get('msg', '')}")
    return JSONResponse(
        status_code=422,
        content={
            "ok": False,
            "code": "BAD_REQUEST",
            "message": "请求参数不合法：" + "；".join(parts),
        },
    )


@app.exception_handler(Exception)
async def _handle_unexpected_error(_request, exc: Exception):
    logger.exception("未处理异常：%s", exc)
    return JSONResponse(
        status_code=500,
        content={"ok": False, "code": "INTERNAL_ERROR", "message": f"服务内部错误：{exc}"},
    )


# --------------------------------------------------------------------------- #
# 内部 token 鉴权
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


v1 = APIRouter(dependencies=[Depends(require_internal_token)])


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class ChunkIn(BaseModel):
    chunk_id: str = ""
    index: int = 0
    text: str = ""


class IngestPayload(BaseModel):
    kb_id: int = Field(..., description="知识库 ID")
    doc_id: int = Field(..., description="文档 ID")
    user_id: Optional[int] = Field(default=None, description="用户 ID")
    filename: Optional[str] = Field(default=None, description="原始文件名")
    chunks: List[ChunkIn] = Field(default_factory=list, description="rag-service 返回的 chunks")


class RetrievePayload(BaseModel):
    query: str = Field(..., description="用户问题")
    kb_id: int = Field(..., description="知识库 ID")
    user_id: Optional[int] = Field(default=None, description="用户 ID")
    top_k: int = Field(default=config.DEFAULT_RETRIEVE_TOP_K, description="返回实体数上限")
    hops: int = Field(
        default=config.DEFAULT_RETRIEVE_HOPS,
        description="多跳检索深度：1（默认）或 2，最大 2【v2】",
    )


# --------------------------------------------------------------------------- #
# 基础探活
# --------------------------------------------------------------------------- #
@app.get("/")
def index() -> Dict[str, Any]:
    store = graph_store.init_store()
    return {
        "service": config.SERVICE_NAME,
        "version": config.SERVICE_VERSION,
        "status": "ok" if store is not None else "degraded",
        "backend": store.backend if store is not None else "none",
        "endpoints": [
            "GET /health",
            "POST /v1/ingest",
            "POST /v1/retrieve",
            "GET /v1/graph/{kb_id}",
            "GET /v1/stats/{kb_id}",
            "DELETE /v1/doc/{doc_id}",
            "DELETE /v1/kb/{kb_id}",
        ],
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    """契约：{"status":"ok","neo4j":true}；Neo4j 不可用时 status=degraded。"""
    store = graph_store.init_store()
    if store is None:
        return {
            "status": "degraded",
            "neo4j": False,
            "backend": "none",
            "service": config.SERVICE_NAME,
            "version": config.SERVICE_VERSION,
            "error": graph_store.store_error(),
        }
    alive = False
    try:
        alive = bool(store.health())
    except Exception as exc:  # pragma: no cover
        logger.warning("健康检查异常：%s", exc)
    return {
        "status": "ok" if alive else "degraded",
        "neo4j": bool(alive and store.backend == "neo4j"),
        "backend": store.backend,
        "service": config.SERVICE_NAME,
        "version": config.SERVICE_VERSION,
        "neo4j_version": getattr(store, "neo4j_version", None),
        "entity_label": getattr(store, "entity_label", None),
        "document_label": getattr(store, "document_label", None),
    }


# --------------------------------------------------------------------------- #
# 构图
# --------------------------------------------------------------------------- #
@v1.post("/v1/ingest")
def ingest(payload: IngestPayload) -> Dict[str, Any]:
    """实体抽取 + 共现关系写入。

    请求：
        {"kb_id":1,"doc_id":1,"user_id":37,"filename":"a.pdf",
         "chunks":[{"chunk_id":"1-c0","index":0,"text":"..."}]}
    返回：{"ok":true,"nodes":12,"edges":20}
    """
    started = time.time()
    if int(payload.kb_id) <= 0 or int(payload.doc_id) <= 0:
        raise GraphError(400, "BAD_REQUEST", "kb_id、doc_id 必须为正整数")
    store = graph_store.get_store()

    chunks: List[Dict[str, Any]] = []
    for chunk in payload.chunks:
        text = (chunk.text or "").strip()
        if not text:
            continue
        chunks.append({"chunk_id": chunk.chunk_id, "index": int(chunk.index), "text": text})
    if len(chunks) > config.MAX_CHUNKS_PER_INGEST:
        raise GraphError(
            400,
            "TOO_MANY_CHUNKS",
            f"chunks 数量 {len(chunks)} 超过上限 {config.MAX_CHUNKS_PER_INGEST}",
        )

    extraction = extractor.extract_document(chunks)
    entity_rows, pair_rows = extraction.rows(int(payload.kb_id))
    doc = {
        "doc_id": int(payload.doc_id),
        "kb_id": int(payload.kb_id),
        "user_id": payload.user_id,
        "filename": (payload.filename or "").strip() or f"doc-{payload.doc_id}",
        "chunk_count": len(chunks),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    stats = store.ingest(doc, entity_rows, pair_rows)
    elapsed_ms = round((time.time() - started) * 1000, 1)
    logger.info(
        "ingest kb=%s doc=%s chunks=%s units=%s nodes=%s edges=%s %.1fms",
        payload.kb_id,
        payload.doc_id,
        len(chunks),
        extraction.total_units,
        stats["nodes"],
        stats["edges"],
        elapsed_ms,
    )
    return {
        "ok": True,
        "nodes": stats["nodes"],
        "edges": stats["edges"],
        "chunks": len(chunks),
        "units": extraction.total_units,
        "kb_id": int(payload.kb_id),
        "doc_id": int(payload.doc_id),
        "backend": store.backend,
        "sample_entities": [ent.name for ent in list(extraction.entities.values())[:10]],
        "elapsed_ms": elapsed_ms,
    }


# --------------------------------------------------------------------------- #
# 检索（GraphRAG 上下文）
# --------------------------------------------------------------------------- #
@v1.post("/v1/retrieve")
def retrieve(payload: RetrievePayload) -> Dict[str, Any]:
    """按 query 分词匹配实体名，取 1~2 跳子图，生成 LLM 上下文与共现路径。

    请求：{"query":"...","kb_id":1,"user_id":37,"top_k":10,"hops":2}
    返回：{"ok":true,"nodes":[...],"edges":[...],
           "context":"实体A 与 实体B 共现于《文档X》；...",
           "paths":[{"entities":["实体A","实体B","实体C"],"docs":["a.md"],"weight":4}]}（paths 最多 10 条）
    """
    started = time.time()
    query = (payload.query or "").strip()
    if not query:
        raise GraphError(400, "BAD_REQUEST", "query 不能为空")
    top_k = max(1, min(int(payload.top_k or config.DEFAULT_RETRIEVE_TOP_K), config.MAX_RETRIEVE_TOP_K))
    hops = int(payload.hops if payload.hops is not None else config.DEFAULT_RETRIEVE_HOPS)
    if hops < 1 or hops > config.MAX_RETRIEVE_HOPS:
        raise GraphError(
            400,
            "BAD_REQUEST",
            f"hops 只支持 1~{config.MAX_RETRIEVE_HOPS}（默认 {config.DEFAULT_RETRIEVE_HOPS}）",
        )
    store = graph_store.get_store()
    terms = extractor.query_terms(query)
    data = store.retrieve(terms, int(payload.kb_id), payload.user_id, top_k, hops=hops)
    paths = data.get("paths") or []
    elapsed_ms = round((time.time() - started) * 1000, 1)
    logger.info(
        "retrieve kb=%s hops=%s terms=%s matched=%s nodes=%s edges=%s paths=%s %.1fms",
        payload.kb_id,
        hops,
        len(terms),
        len(data.get("matched") or []),
        len(data.get("nodes") or []),
        len(data.get("edges") or []),
        len(paths),
        elapsed_ms,
    )
    return {
        "ok": True,
        "nodes": data["nodes"],
        "edges": data["edges"],
        "context": data["context"],
        "paths": paths,
        "hops": hops,
        "matched": data.get("matched") or [],
        "terms": terms[:20],
        "backend": store.backend,
        "elapsed_ms": elapsed_ms,
    }


# --------------------------------------------------------------------------- #
# 图谱查询（前端 ECharts）
# --------------------------------------------------------------------------- #
@v1.get("/v1/graph/{kb_id}")
def get_graph(
    kb_id: int,
    user_id: Optional[int] = Query(default=None, description="用户 ID（用于隔离）"),
    limit: int = Query(default=config.DEFAULT_GRAPH_LIMIT, description="节点数上限"),
) -> Dict[str, Any]:
    """返回 ECharts 可直接使用的 nodes/edges。"""
    if int(kb_id) <= 0:
        raise GraphError(400, "BAD_REQUEST", "kb_id 必须为正整数")
    limit = max(1, min(int(limit or config.DEFAULT_GRAPH_LIMIT), config.MAX_GRAPH_LIMIT))
    store = graph_store.get_store()
    data = store.graph(int(kb_id), user_id, limit)
    return {
        "ok": True,
        "nodes": data["nodes"],
        "edges": data["edges"],
        "kb_id": int(kb_id),
        "user_id": user_id,
        "limit": limit,
        "backend": store.backend,
    }


# --------------------------------------------------------------------------- #
# 图谱统计（契约 v2）
# --------------------------------------------------------------------------- #
@v1.get("/v1/stats/{kb_id}")
def get_stats(
    kb_id: int,
    user_id: Optional[int] = Query(default=None, description="用户 ID（用于隔离）"),
) -> Dict[str, Any]:
    """契约 v2：图谱规模统计。

    返回：{"ok":true,"entities":144,"documents":7,"relations":554,"kb_id":1}
    relations = CO_OCCURS 关系条数（每条关系对应一个文档内的实体对）。
    """
    if int(kb_id) <= 0:
        raise GraphError(400, "BAD_REQUEST", "kb_id 必须为正整数")
    store = graph_store.get_store()
    data = store.stats(int(kb_id), user_id)
    logger.info(
        "stats kb=%s user=%s entities=%s documents=%s relations=%s",
        kb_id,
        user_id,
        data.get("entities"),
        data.get("documents"),
        data.get("relations"),
    )
    return {
        "ok": True,
        "entities": data["entities"],
        "documents": data["documents"],
        "relations": data["relations"],
        "kb_id": int(kb_id),
        "user_id": user_id,
        "backend": store.backend,
    }


# --------------------------------------------------------------------------- #
# 删除
# --------------------------------------------------------------------------- #
@v1.delete("/v1/doc/{doc_id}")
def delete_doc(doc_id: int) -> Dict[str, Any]:
    """删除 Document 节点 + 该 doc_id 的 CO_OCCURS 关系 + 清理孤立实体。"""
    if int(doc_id) <= 0:
        raise GraphError(400, "BAD_REQUEST", "doc_id 必须为正整数")
    store = graph_store.get_store()
    data = store.delete_doc(int(doc_id))
    logger.info("delete_doc doc=%s deleted=%s detail=%s", doc_id, data.get("deleted"), data)
    return {
        "ok": True,
        "deleted": data.get("deleted", 0),
        "doc_id": int(doc_id),
        "documents": data.get("documents", 0),
        "relationships": data.get("relationships", 0),
        "entities": data.get("entities", 0),
        "backend": store.backend,
    }


@v1.delete("/v1/kb/{kb_id}")
def delete_kb(
    kb_id: int,
    user_id: Optional[int] = Query(default=None, description="用户 ID（可选，用于隔离）"),
) -> Dict[str, Any]:
    """删除整库图数据：Document、Entity 及其关系。"""
    if int(kb_id) <= 0:
        raise GraphError(400, "BAD_REQUEST", "kb_id 必须为正整数")
    store = graph_store.get_store()
    data = store.delete_kb(int(kb_id), user_id)
    logger.info("delete_kb kb=%s deleted=%s detail=%s", kb_id, data.get("deleted"), data)
    return {
        "ok": True,
        "deleted": data.get("deleted", 0),
        "kb_id": int(kb_id),
        "documents": data.get("documents", 0),
        "relationships": data.get("relationships", 0),
        "entities": data.get("entities", 0),
        "backend": store.backend,
    }


app.include_router(v1)

# --------------------------------------------------------------------------- #
# 第 3 周 4.8：MySQL → Neo4j 关系数据迁移后的 WMS 图查询接口（Wms* 标签）
#   GET /v1/wms/summary、/v1/wms/goods/{goods_id}/locations、/v1/wms/warehouses/{warehouse_id}/stock
#   鉴权沿用本文件 require_internal_token 机制；Neo4j 不可用时由 GraphError 处理器返回 503。
#   说明：把 import 放在文件末尾，避免 wms_graph 与本文件产生循环导入；上方既有路由保持不动。
# --------------------------------------------------------------------------- #
from .wms_graph import router as wms_router  # noqa: E402

app.include_router(wms_router)

