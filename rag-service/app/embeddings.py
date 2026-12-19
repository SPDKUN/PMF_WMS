"""embedding provider 调度：BGE 语义向量（llm-service HTTP）与确定性 hash 向量。

环境变量 EMBEDDING_PROVIDER=auto|http_bge|hash（默认 auto）：
- auto：llm-service 的 BGE embedding 可用则用 BGE（bge-small-zh-v1.5），否则回退 hash-512；
- http_bge：优先 BGE，但调用失败时仍回退 hash（保证服务不 500）；
- hash：只用确定性 hash 向量（离线/无模型环境）。

向量维度保持 512（bge-small-zh-v1.5 与 hash-512 均为 512 维，已 L2 归一化）。
存储层每个 document/chunk 记录 embedding 名称；检索时按 KB 内已存储向量的 embedding 名称
选择 query 编码器（BGE query 使用 is_query=true 的检索指令，文档入库用 is_query=false）。
切换 embedding 后需调用 POST /v1/reindex 重新编码该 KB 的所有 chunk。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from . import embedder
from .config import settings

logger = logging.getLogger("rag.embeddings")

BGE_NAME = "bge-small-zh-v1.5"

_probe_lock = threading.Lock()
_probe_state: Dict[str, Any] = {"checked_at": 0.0, "ok": False, "url": "", "model": ""}


def _requests():
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - 依赖已在 requirements 中
        raise RuntimeError("缺少 requests 依赖，无法调用 BGE embedding 服务") from exc
    return requests


def hash_embedding_name() -> str:
    return settings.embedding_name or "hash-512"


def _embed_endpoint() -> str:
    return (settings.embed_service_url or settings.llm_service_url).rstrip("/")


def _headers() -> Dict[str, str]:
    token = settings.embed_service_token or settings.llm_service_token
    return {"Content-Type": "application/json", "X-Internal-Token": token}


def _get_json(url: str, timeout: float) -> Optional[Dict[str, Any]]:
    try:
        response = _requests().get(url, headers=_headers(), timeout=float(timeout))
        if response.status_code != 200:
            return None
        data = response.json()
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _invalidate_probe() -> None:
    with _probe_lock:
        _probe_state["checked_at"] = 0.0
        _probe_state["ok"] = False


def bge_service_online(force: bool = False) -> bool:
    """探测 llm-service 的 BGE embedding 服务是否在线（与 EMBEDDING_PROVIDER 配置无关）。

    优先读 /v1/embed/status（{"loaded": bool, "model": ...}），
    回退读 /health 的 bge_loaded 字段；任何异常都视为不可用。
    """
    url = _embed_endpoint()
    now = time.time()
    with _probe_lock:
        if (
            not force
            and _probe_state["url"] == url
            and now - float(_probe_state["checked_at"]) < float(settings.embed_probe_ttl)
        ):
            return bool(_probe_state["ok"])
    ok = False
    model = ""
    status = _get_json(url + "/v1/embed/status", settings.embed_probe_timeout)
    if isinstance(status, dict):
        ok = bool(status.get("loaded"))
        model = str(status.get("model") or "")
    if not ok:
        health = _get_json(url + "/health", settings.embed_probe_timeout)
        if isinstance(health, dict) and health.get("bge_loaded") is not None:
            ok = bool(health.get("bge_loaded"))
            model = str(health.get("bge_model") or "")
    with _probe_lock:
        _probe_state.update(checked_at=time.time(), ok=ok, url=url, model=model)
    if ok:
        logger.debug("BGE embedding 可用: %s (%s)", model or BGE_NAME, url)
    return ok


def bge_available(force: bool = False) -> bool:
    """当前配置下是否选用 BGE（EMBEDDING_PROVIDER=hash 时恒为 False）。"""
    if (settings.embedding_provider or "auto").strip().lower() == "hash":
        return False
    return bge_service_online(force=force)


def resolved_provider() -> str:
    """当前实际使用的 embedding：bge 或 hash。"""
    if (settings.embedding_provider or "auto").strip().lower() == "hash":
        return "hash"
    return "bge" if bge_available() else "hash"


def embedding_name() -> str:
    """当前实际 embedding 名称（写入 /health 与 chunk.embedding）。"""
    return BGE_NAME if resolved_provider() == "bge" else hash_embedding_name()


def provider_status() -> Dict[str, Any]:
    return {
        "configured": settings.embedding_provider,
        "resolved": resolved_provider(),
        "name": embedding_name(),
        "bge_available": bge_available(),
        "bge_service_online": bge_service_online(),
        "embed_url": _embed_endpoint(),
        "dim": settings.embedding_dim,
    }


def _normalize(array: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (array / norms).astype(np.float32)


def _post_embed(texts: List[str], is_query: bool) -> Optional[np.ndarray]:
    """调用 llm-service /v1/embed；失败返回 None（由调用方回退 hash）。"""
    payload = {"texts": [str(text) for text in texts], "is_query": bool(is_query)}
    try:
        response = _requests().post(
            _embed_endpoint() + "/v1/embed",
            headers=_headers(),
            json=payload,
            timeout=float(settings.embed_timeout),
        )
        if response.status_code != 200:
            logger.warning(
                "BGE /v1/embed 返回 %s: %s", response.status_code, str(response.text)[:200]
            )
            _invalidate_probe()
            return None
        data = response.json()
        vectors = data.get("embeddings") if isinstance(data, dict) else None
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            logger.warning("BGE /v1/embed 返回格式异常")
            return None
        array = np.asarray(vectors, dtype=np.float32)
        if array.ndim != 2 or array.shape[1] != settings.embedding_dim:
            logger.warning("BGE 向量维度异常: shape=%s（期望 512 维）", array.shape)
            return None
        return _normalize(array)
    except Exception as exc:
        logger.warning("调用 BGE embedding 失败: %s", exc)
        _invalidate_probe()
        return None


def _embed_via_bge(texts: List[str], is_query: bool) -> Optional[np.ndarray]:
    if not texts:
        return np.zeros((0, settings.embedding_dim), dtype=np.float32)
    batch_size = max(1, min(int(settings.embed_batch_size), 64))
    batches: List[np.ndarray] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        vectors = _post_embed(batch, is_query=is_query)
        if vectors is None:
            return None
        batches.append(vectors)
    return np.vstack(batches).astype(np.float32)


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------
def embed_documents(texts: Sequence[str]) -> Tuple[np.ndarray, str]:
    """文档入库向量化，返回 (矩阵, 实际 embedding 名称)。BGE 失败自动回退 hash。"""
    items = [str(text) for text in texts]
    if not items:
        return np.zeros((0, settings.embedding_dim), dtype=np.float32), embedding_name()
    if resolved_provider() == "bge":
        vectors = _embed_via_bge(items, is_query=False)
        if vectors is not None and len(vectors) == len(items):
            return vectors, BGE_NAME
        logger.warning("BGE 文档向量化失败，回退 hash-512（建议稍后 reindex）")
    return embedder.embed_texts(items), hash_embedding_name()


def embed_query(
    text: str, corpus_texts: Optional[Sequence[str]] = None
) -> Tuple[np.ndarray, str]:
    """检索 query 向量化（BGE 时使用 is_query=true 的检索指令）。"""
    if resolved_provider() == "bge":
        vectors = _embed_via_bge([str(text or "")], is_query=True)
        if vectors is not None and len(vectors) == 1:
            return vectors[0], BGE_NAME
        logger.warning("BGE query 向量化失败，回退 hash-512")
    corpus = [str(item) for item in (corpus_texts or [])]
    return embedder.embed_query(str(text or ""), corpus), hash_embedding_name()


def embed_query_for(
    stored_name: str, text: str, corpus_texts: Optional[Sequence[str]] = None
) -> Tuple[np.ndarray, str]:
    """按 KB 内已存储向量的 embedding 名称选择 query 编码器（兼容尚未 reindex 的旧数据）。"""
    stored = str(stored_name or "").lower()
    if stored.startswith("bge"):
        if bge_available():
            vectors = _embed_via_bge([str(text or "")], is_query=True)
            if vectors is not None and len(vectors) == 1:
                return vectors[0], BGE_NAME
        logger.warning("KB 使用 BGE 向量但当前 BGE 不可用，回退 hash query（恢复服务后建议 reindex）")
    corpus = [str(item) for item in (corpus_texts or [])]
    return embedder.embed_query(str(text or ""), corpus), hash_embedding_name()
