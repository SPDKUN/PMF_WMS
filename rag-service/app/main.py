"""rag-service HTTP 接口层（端口 8002）。

严格按 docs/stage2_ai_contract.md 实现：
- POST   /v1/ingest    multipart 文档上传 -> 解析/分块/向量化/入库，返回 chunks_data 供 graph-service 构图
- POST   /v1/retrieve  JSON 检索 top_k
- POST   /v1/chat      JSON 检索 + 生成（local_http/deepseek/local/extractive 自动回退）
- DELETE /v1/doc/{doc_id}
- DELETE /v1/kb/{kb_id}
- GET    /health
所有 /v1/* 接口校验请求头 X-Internal-Token（默认 dev-rag-token）。
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, embedder, embeddings, parser, vector_store
from .chunker import chunk_text
from .config import settings
from .llm import generate_rag_answer, provider_status
from .parser import ParseError

logger = logging.getLogger("rag.api")

# ---------------------------------------------------------------------------
# 日志：控制台 + 按大小轮转的文件（服务目录下 logs/rag-service.log，10MB x 5 份）
# 级别沿用原 basicConfig 的 settings.log_level，格式在原有风格上补充服务名
# ---------------------------------------------------------------------------
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_FORMAT = "%(asctime)s [%(levelname)s] [rag-service] %(name)s: %(message)s"


def setup_logging() -> None:
    """初始化日志：控制台 + 文件双输出（保留原有日志级别 settings.log_level）。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format=LOG_FORMAT,
        handlers=[
            logging.StreamHandler(),  # 控制台输出（保持原有行为）
            RotatingFileHandler(
                LOG_DIR / "rag-service.log",
                maxBytes=10 * 1024 * 1024,  # 单文件 10MB
                backupCount=5,              # 最多保留 5 个轮转备份
                encoding="utf-8",
            ),
        ],
    )


# 契约错误码 -> HTTP 状态码
_PARSE_ERROR_STATUS = {
    "UNSUPPORTED_TYPE": 415,
    "EMPTY_TEXT": 400,
    "PARSE_ERROR": 400,
}


class UTF8JSONResponse(JSONResponse):
    """保证中文在 curl / 日志里直接可读，而不是 \\uXXXX 转义。"""

    def render(self, content: Any) -> bytes:
        return json.dumps(
            content, ensure_ascii=False, separators=(",", ":"), default=str
        ).encode("utf-8")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    settings.ensure_dirs()
    vector_store.init_db()
    embedder.initialize()
    logger.info("rag-service %s 启动，配置: %s", __version__, json.dumps(settings.describe(), ensure_ascii=False))
    logger.info("LLM provider 状态: %s", json.dumps(provider_status(), ensure_ascii=False))
    logger.info("Embedding provider 状态: %s", json.dumps(embeddings.provider_status(), ensure_ascii=False))
    yield
    logger.info("rag-service 已停止")


app = FastAPI(
    title="PMF_WMS rag-service",
    description="阶段2 任务2：RAG 智能对话基础服务（文档解析 / 哈希向量检索 / 抽取式问答）",
    version=__version__,
    default_response_class=UTF8JSONResponse,
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# 通用异常处理：统一返回 {ok:false, code, message}
# ---------------------------------------------------------------------------
@app.exception_handler(ParseError)
async def handle_parse_error(request: Request, exc: ParseError) -> JSONResponse:
    status_code = _PARSE_ERROR_STATUS.get(exc.code, 400)
    logger.warning("解析失败 %s %s: [%s] %s", request.method, request.url.path, exc.code, exc.message)
    return UTF8JSONResponse(
        status_code=status_code,
        content={"ok": False, "code": exc.code, "message": exc.message},
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        413: "FILE_TOO_LARGE",
        415: "UNSUPPORTED_TYPE",
    }
    detail = exc.detail
    message = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False, default=str)
    return UTF8JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "code": code_map.get(exc.status_code, "HTTP_ERROR"),
            "message": message,
        },
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    parts = []
    for error in errors[:3]:
        location = ".".join(str(item) for item in error.get("loc", ()))
        parts.append(f"{location}: {error.get('msg', '参数错误')}")
    return UTF8JSONResponse(
        status_code=422,
        content={
            "ok": False,
            "code": "INVALID_REQUEST",
            "message": "参数校验失败：" + "；".join(parts),
        },
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常 %s %s: %s", request.method, request.url.path, exc)
    return UTF8JSONResponse(
        status_code=500,
        content={"ok": False, "code": "INTERNAL_ERROR", "message": f"服务内部错误：{exc}"},
    )


@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    logger.info("%s %s -> %s (%.1f ms)", request.method, request.url.path, response.status_code, elapsed_ms)
    return response


# ---------------------------------------------------------------------------
# 鉴权
# ---------------------------------------------------------------------------
def require_token(x_internal_token: str = Header(default="", alias="X-Internal-Token")) -> None:
    expected = settings.internal_token or ""
    provided = x_internal_token or ""
    if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="X-Internal-Token 校验失败")


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        text = str(value).strip()
        if not text:
            return default
        return int(text)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# 健康检查
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> Dict[str, Any]:
    status = provider_status()
    embedding_status = embeddings.provider_status()
    stats = vector_store.stats()
    return {
        "status": "ok",
        # 实际生效的 embedding：bge-small-zh-v1.5 或 hash-512
        "embedding": embedding_status["name"],
        "embedding_provider": embedding_status["configured"],
        "embedding_resolved": embedding_status["resolved"],
        "bge_available": embedding_status["bge_available"],
        "bge_service_online": embedding_status["bge_service_online"],
        "llm": status["resolved"],
        "llm_model": status.get("model"),
        "llm_provider_config": status["configured"],
        "llm_service_online": status["llm_service_online"],
        "documents": stats["documents"],
        "chunks": stats["chunks"],
        "version": __version__,
    }


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "service": "PMF_WMS rag-service",
        "version": __version__,
        "embedding": embedder.embedding_info(),
        "endpoints": [
            "GET /health",
            "POST /v1/ingest",
            "POST /v1/retrieve",
            "POST /v1/chat",
            "DELETE /v1/doc/{doc_id}",
            "DELETE /v1/kb/{kb_id}",
            "GET /v1/stats?kb_id=&user_id=",
            "POST /v1/reindex?kb_id=&user_id=",
        ],
    }


# ---------------------------------------------------------------------------
# 文档入库
# ---------------------------------------------------------------------------
@app.post("/v1/ingest", dependencies=[Depends(require_token)])
async def ingest(
    file: UploadFile = File(...),
    kb_id: str = Form("0"),
    doc_id: str = Form(""),
    user_id: str = Form("0"),
    filename: str = Form(""),
) -> Dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise ParseError("EMPTY_TEXT", "上传文件为空")
    size_limit = max(1, settings.max_upload_mb) * 1024 * 1024
    if len(raw) > size_limit:
        raise HTTPException(status_code=413, detail=f"文件过大：{len(raw)} 字节，最大 {settings.max_upload_mb} MB")

    display_name = (filename or file.filename or "upload.bin").strip()
    parsed = parser.parse_document(raw, display_name)
    chunk_items = chunk_text(parsed["text"])
    if not chunk_items:
        raise ParseError("EMPTY_TEXT", "文档解析后没有可用的文本分块")

    vectors, used_embedding = embeddings.embed_documents(
        [str(item["text"]) for item in chunk_items]
    )
    requested_doc_id = _to_int(doc_id, 0) or None
    stored = vector_store.add_document(
        kb_id=_to_int(kb_id, 0),
        user_id=_to_int(user_id, 0),
        filename=display_name,
        ext=str(parsed["ext"]),
        encoding=str(parsed["encoding"]),
        chars=len(str(parsed["text"])),
        chunk_items=chunk_items,
        vectors=vectors,
        embedding_name=used_embedding,
        requested_doc_id=requested_doc_id,
    )

    chunks_data = [
        {
            "chunk_id": f"{stored['doc_id']}-c{item['chunk_index']}",
            "index": item["chunk_index"],
            "text": item["text"],
        }
        for item in chunk_items[: settings.max_chunks_data]
    ]
    logger.info(
        "ingest 成功 doc_id=%s kb_id=%s filename=%s chunks=%s chars=%s embedding=%s",
        stored["doc_id"],
        _to_int(kb_id, 0),
        display_name,
        stored["chunks"],
        stored["chars"],
        used_embedding,
    )
    return {
        "ok": True,
        "doc_id": stored["doc_id"],
        "chunks": stored["chunks"],
        "chars": stored["chars"],
        "embedding": used_embedding,
        "filename": display_name,
        "chunks_data": chunks_data,
    }


# ---------------------------------------------------------------------------
# 检索
# ---------------------------------------------------------------------------
class RetrieveRequest(BaseModel):
    query: str = ""
    kb_id: int = 0
    user_id: int = 0
    top_k: int = 0


@app.post("/v1/retrieve", dependencies=[Depends(require_token)])
def retrieve(request: RetrieveRequest) -> Dict[str, Any]:
    query = (request.query or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query 不能为空")
    top_k = request.top_k if request.top_k and request.top_k > 0 else settings.default_top_k
    top_k = max(1, min(int(top_k), 50))
    results = vector_store.search(kb_id=int(request.kb_id or 0), query_text=query, top_k=top_k)
    logger.info("retrieve kb_id=%s top_k=%s query=%s hits=%s", request.kb_id, top_k, query[:60], len(results))
    return {"ok": True, "results": results}


# ---------------------------------------------------------------------------
# 问答
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    question: str = ""
    kb_id: int = 0
    user_id: int = 0
    mode: str = "rag"
    graph_context: str = ""
    history: List[Dict[str, Any]] = Field(default_factory=list)
    top_k: int = 0


@app.post("/v1/chat", dependencies=[Depends(require_token)])
def chat(request: ChatRequest) -> Dict[str, Any]:
    question = (request.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question 不能为空")
    mode = (request.mode or "rag").strip().lower()
    if mode not in {"rag", "graph"}:
        mode = "rag"
    top_k = request.top_k if request.top_k and request.top_k > 0 else settings.chat_top_k
    top_k = max(1, min(int(top_k), 10))
    results = vector_store.search(kb_id=int(request.kb_id or 0), query_text=question, top_k=top_k)
    generated = generate_rag_answer(
        question=question,
        results=results,
        history=request.history,
        graph_context=request.graph_context or "",
        mode=mode,
    )
    used_results = generated.get("citations") or results
    citations = [
        {
            "doc_id": result["doc_id"],
            "filename": result["filename"],
            "chunk_id": result["chunk_id"],
            "text": result["text"],
            "score": result["score"],
        }
        for result in used_results
    ]
    contexts = generated.get("contexts") or [result["text"] for result in used_results]
    logger.info(
        "chat kb_id=%s mode=%s provider=%s hits=%s question=%s",
        request.kb_id,
        mode,
        generated["provider"],
        len(results),
        question[:60],
    )
    return {
        "ok": True,
        "answer": generated["answer"],
        "provider": generated["provider"],
        "citations": citations,
        "contexts": contexts,
    }


# ---------------------------------------------------------------------------
# 统计 / 重嵌入（阶段2 高级功能）
# ---------------------------------------------------------------------------
@app.get("/v1/stats", dependencies=[Depends(require_token)])
def kb_stats(kb_id: int = 0, user_id: int = 0) -> Dict[str, Any]:
    """知识库统计：文档数、分块数、字符数、实际 embedding、平均块长。"""
    data = vector_store.stats_for_kb(kb_id=int(kb_id or 0), user_id=int(user_id or 0))
    logger.info(
        "stats kb_id=%s user_id=%s documents=%s chunks=%s embedding=%s",
        kb_id,
        user_id,
        data["documents"],
        data["chunks"],
        data["embedding"],
    )
    return {"ok": True, **data, "kb_id": int(kb_id or 0), "user_id": int(user_id or 0)}


@app.post("/v1/reindex", dependencies=[Depends(require_token)])
def kb_reindex(kb_id: int = 0, user_id: int = 0) -> Dict[str, Any]:
    """用当前 embedding provider 重新计算 KB 全部 chunk 向量（切换 BGE/hash 后调用）。"""
    result = vector_store.reindex_kb(kb_id=int(kb_id or 0), user_id=int(user_id or 0))
    logger.info(
        "reindex kb_id=%s user_id=%s reindexed=%s embedding=%s",
        kb_id,
        user_id,
        result["reindexed"],
        result["embedding"],
    )
    return {
        "ok": True,
        "reindexed": result["reindexed"],
        "embedding": result["embedding"],
        "kb_id": int(kb_id or 0),
        "user_id": int(user_id or 0),
    }


# ---------------------------------------------------------------------------
# 删除
# ---------------------------------------------------------------------------
@app.delete("/v1/doc/{doc_id}", dependencies=[Depends(require_token)])
def delete_document(doc_id: int) -> Dict[str, Any]:
    result = vector_store.delete_document(doc_id)
    logger.info("delete doc_id=%s document=%s chunks=%s", doc_id, result["deleted"], result["chunks_deleted"])
    return {"ok": True, "deleted": result["deleted"]}


@app.delete("/v1/kb/{kb_id}", dependencies=[Depends(require_token)])
def delete_kb(kb_id: int) -> Dict[str, Any]:
    result = vector_store.delete_kb(kb_id)
    logger.info("delete kb_id=%s documents=%s chunks=%s", kb_id, result["deleted"], result["chunks_deleted"])
    return {"ok": True, "deleted": result["deleted"]}


if __name__ == "__main__":  # pragma: no cover
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )
