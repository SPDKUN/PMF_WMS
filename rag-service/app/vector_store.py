"""SQLite 持久化层：documents / chunks 两张表，向量的 float32 BLOB。

- 每个请求独立连接（SQLite WAL 模式），避免多线程共享连接的问题；
- 文档对外主键 doc_id：ingest 时优先使用调用方（Spring Boot）传入的 doc_id，
  未传则自动分配 1000001 起的 id，避免与小整数 doc_id 冲突；
- chunks.chunk_id 形如 "1-c0"（doc_id-c块序号），与契约一致；
- 检索用 numpy 做余弦相似度 top_k。
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from . import embeddings
from .config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      INTEGER NOT NULL UNIQUE,
    kb_id       INTEGER NOT NULL DEFAULT 0,
    user_id     INTEGER NOT NULL DEFAULT 0,
    filename    TEXT    NOT NULL DEFAULT '',
    ext         TEXT    NOT NULL DEFAULT '',
    encoding    TEXT    NOT NULL DEFAULT '',
    chars       INTEGER NOT NULL DEFAULT 0,
    chunks      INTEGER NOT NULL DEFAULT 0,
    embedding   TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL DEFAULT 'ready',
    created_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      INTEGER NOT NULL,
    kb_id       INTEGER NOT NULL DEFAULT 0,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    chunk_id    TEXT    NOT NULL,
    text        TEXT    NOT NULL,
    char_count  INTEGER NOT NULL DEFAULT 0,
    vector      BLOB    NOT NULL,
    embedding   TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_kb ON chunks(kb_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
CREATE INDEX IF NOT EXISTS idx_documents_kb ON documents(kb_id);
"""

_init_lock = threading.Lock()
_initialized = False


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def connect() -> sqlite3.Connection:
    settings.ensure_dirs()
    connection = sqlite3.connect(str(settings.db_path), timeout=30.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    return connection


def init_db() -> None:
    global _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        settings.ensure_dirs()
        connection = connect()
        try:
            connection.executescript(_SCHEMA)
            connection.commit()
        finally:
            connection.close()
        _initialized = True


def _next_auto_doc_id(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT COALESCE(MAX(doc_id), 1000000) AS max_id FROM documents WHERE doc_id >= 1000000"
    ).fetchone()
    return int(row["max_id"]) + 1


def add_document(
    *,
    kb_id: int,
    user_id: int,
    filename: str,
    ext: str,
    encoding: str,
    chars: int,
    chunk_items: Sequence[Dict[str, Any]],
    vectors: np.ndarray,
    embedding_name: str,
    requested_doc_id: Optional[int] = None,
) -> Dict[str, Any]:
    """写入一个文档及其分块；requested_doc_id 已存在时先删除旧数据（用于更新替换）。"""
    init_db()
    if len(chunk_items) != len(vectors):
        raise ValueError("分块数量与向量数量不一致")
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        if requested_doc_id is not None and int(requested_doc_id) > 0:
            doc_id = int(requested_doc_id)
            connection.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            connection.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        else:
            doc_id = _next_auto_doc_id(connection)
        created_at = _now()
        connection.execute(
            """INSERT INTO documents
               (doc_id, kb_id, user_id, filename, ext, encoding, chars, chunks,
                embedding, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?)""",
            (
                doc_id,
                int(kb_id),
                int(user_id),
                filename,
                ext,
                encoding,
                int(chars),
                len(chunk_items),
                embedding_name,
                created_at,
            ),
        )
        rows = []
        for item, vector in zip(chunk_items, vectors):
            chunk_index = int(item["chunk_index"])
            chunk_id = f"{doc_id}-c{chunk_index}"
            vector_bytes = np.asarray(vector, dtype="<f4").tobytes()
            rows.append(
                (
                    doc_id,
                    int(kb_id),
                    chunk_index,
                    chunk_id,
                    item["text"],
                    len(item["text"]),
                    vector_bytes,
                    embedding_name,
                    created_at,
                )
            )
        connection.executemany(
            """INSERT INTO chunks
               (doc_id, kb_id, chunk_index, chunk_id, text, char_count, vector, embedding, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
        connection.commit()
        return {
            "doc_id": doc_id,
            "chunks": len(rows),
            "chars": int(chars),
            "created_at": created_at,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def search(
    *,
    kb_id: int,
    query_text: str,
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    """按 kb_id 取全部块向量，与 query 做余弦相似度，返回 top_k。

    embedding 选择规则：
    - 读取该 KB 所有 chunk 的 embedding 名称，取数量最多者作为 query 编码方式；
    - 若 chunk 是 BGE 向量，query 用 BGE（is_query=true 检索指令）；
    - 若 chunk 是 hash 向量（旧数据或 BGE 不可用时的回退），query 用 hash（含 IDF 重加权）；
    - 若 query 编码方式与部分 chunk 不一致（例如 reindex 中途），只对一致的 chunk 打分。
    """
    init_db()
    connection = connect()
    try:
        rows = connection.execute(
            """SELECT c.chunk_id, c.doc_id, c.chunk_index, c.text, c.vector, c.embedding,
                      d.filename
               FROM chunks c
               JOIN documents d ON d.doc_id = c.doc_id
               WHERE c.kb_id = ?
               ORDER BY c.doc_id ASC, c.chunk_index ASC""",
            (int(kb_id),),
        ).fetchall()
    finally:
        connection.close()
    if not rows:
        return []
    corpus_texts = [str(row["text"]) for row in rows]
    embedding_names = [str(row["embedding"] or "") for row in rows]
    dominant = ""
    if embedding_names:
        counts: Dict[str, int] = {}
        for name in embedding_names:
            counts[name] = counts.get(name, 0) + 1
        dominant = max(counts.items(), key=lambda item: item[1])[0]
    query, used_name = embeddings.embed_query_for(dominant, query_text or "", corpus_texts)
    query = np.asarray(query, dtype=np.float32)
    # 编码方式与部分 chunk 不一致时（如刚切换 BGE 尚未 reindex），只比较同编码的 chunk
    if dominant and used_name and used_name != dominant:
        filtered = [row for row in rows if str(row["embedding"] or "") == used_name]
        if filtered:
            rows = filtered
    matrix = np.vstack([np.frombuffer(row["vector"], dtype=np.float32) for row in rows])
    if matrix.shape[1] != query.shape[0]:
        # 维度不一致说明 embedding 方案换过；逐条跳过不兼容向量（基础版不迁移旧数据）
        scores = np.array(
            [
                float(np.dot(np.frombuffer(row["vector"], dtype=np.float32), query))
                if len(np.frombuffer(row["vector"], dtype=np.float32)) == query.shape[0]
                else -1.0
                for row in rows
            ],
            dtype=np.float32,
        )
    else:
        scores = matrix @ query
    limit = max(1, min(int(top_k), len(rows)))
    order = np.argsort(-scores)[:limit]
    results: List[Dict[str, Any]] = []
    for index in order:
        row = rows[int(index)]
        results.append(
            {
                "chunk_id": row["chunk_id"],
                "doc_id": int(row["doc_id"]),
                "filename": row["filename"],
                "index": int(row["chunk_index"]),
                "text": row["text"],
                "score": round(float(scores[int(index)]), 4),
            }
        )
    return results


def delete_document(doc_id: int) -> Dict[str, int]:
    init_db()
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        chunks = connection.execute("DELETE FROM chunks WHERE doc_id = ?", (int(doc_id),)).rowcount
        documents = connection.execute(
            "DELETE FROM documents WHERE doc_id = ?", (int(doc_id),)
        ).rowcount
        connection.commit()
        return {"deleted": int(documents), "chunks_deleted": int(chunks)}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def delete_kb(kb_id: int) -> Dict[str, int]:
    init_db()
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        chunks = connection.execute("DELETE FROM chunks WHERE kb_id = ?", (int(kb_id),)).rowcount
        documents = connection.execute(
            "DELETE FROM documents WHERE kb_id = ?", (int(kb_id),)
        ).rowcount
        connection.commit()
        return {"deleted": int(documents), "chunks_deleted": int(chunks)}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def stats() -> Dict[str, int]:
    init_db()
    connection = connect()
    try:
        documents = connection.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
        chunks = connection.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
        return {"documents": int(documents), "chunks": int(chunks)}
    finally:
        connection.close()


def _kb_where(kb_id: int, user_id: int) -> tuple:
    """统计类查询的条件：优先按 kb_id；kb_id 缺省时按 user_id（便于全局统计排查）。"""
    if int(kb_id or 0) > 0:
        return "kb_id = ?", (int(kb_id),)
    if int(user_id or 0) > 0:
        return "user_id = ?", (int(user_id),)
    return "1 = 1", ()


def kb_embedding(kb_id: int) -> str:
    """返回 KB 内 chunk 实际使用（数量最多）的 embedding 名称；空 KB 返回当前 provider 名称。"""
    init_db()
    where, params = _kb_where(kb_id, 0)
    connection = connect()
    try:
        row = connection.execute(
            f"""SELECT embedding, COUNT(*) AS n FROM chunks
                WHERE {where} AND embedding != ''
                GROUP BY embedding ORDER BY n DESC LIMIT 1""",
            params,
        ).fetchone()
    finally:
        connection.close()
    if row and row["embedding"]:
        return str(row["embedding"])
    return embeddings.embedding_name()


def stats_for_kb(kb_id: int, user_id: int = 0) -> Dict[str, Any]:
    """GET /v1/stats：文档数 / 分块数 / 字符数 / 实际 embedding / 平均块长。"""
    init_db()
    where, params = _kb_where(kb_id, user_id)
    connection = connect()
    try:
        doc_row = connection.execute(
            f"SELECT COUNT(*) AS n, COALESCE(SUM(chars), 0) AS chars FROM documents WHERE {where}",
            params,
        ).fetchone()
        chunk_row = connection.execute(
            f"""SELECT COUNT(*) AS n, COALESCE(SUM(char_count), 0) AS chars
                FROM chunks WHERE {where}""",
            params,
        ).fetchone()
        embedding_row = connection.execute(
            f"""SELECT embedding, COUNT(*) AS n FROM chunks
                WHERE {where} AND embedding != ''
                GROUP BY embedding ORDER BY n DESC LIMIT 1""",
            params,
        ).fetchone()
    finally:
        connection.close()
    document_count = int(doc_row["n"])
    chunk_count = int(chunk_row["n"])
    documents_chars = int(doc_row["chars"])
    chunks_chars = int(chunk_row["chars"])
    actual_embedding = (
        str(embedding_row["embedding"]) if embedding_row and embedding_row["embedding"] else embeddings.embedding_name()
    )
    avg_chunk_chars = round(chunks_chars / chunk_count, 2) if chunk_count else 0.0
    return {
        "documents": document_count,
        "chunks": chunk_count,
        "chars": documents_chars or chunks_chars,
        "embedding": actual_embedding,
        "avg_chunk_chars": avg_chunk_chars,
    }


def reindex_kb(kb_id: int, user_id: int = 0) -> Dict[str, Any]:
    """POST /v1/reindex：用当前 embedding provider 重新计算该 KB 所有 chunk 向量。

    先读数据并在事务外完成 embedding 计算（BGE 走 HTTP，耗时），再一次性更新
    chunks.vector/chunks.embedding 与 documents.embedding，避免长时间持有写锁。
    """
    init_db()
    where, params = _kb_where(kb_id, user_id)
    connection = connect()
    try:
        rows = connection.execute(
            f"""SELECT id, text FROM chunks WHERE {where}
                ORDER BY doc_id ASC, chunk_index ASC""",
            params,
        ).fetchall()
    finally:
        connection.close()
    if not rows:
        return {"reindexed": 0, "embedding": embeddings.embedding_name()}

    texts = [str(row["text"]) for row in rows]
    vectors, used_name = embeddings.embed_documents(texts)
    if len(vectors) != len(rows):
        raise ValueError("reindex 向量数量与 chunk 数量不一致")

    update_params = []
    for row, vector in zip(rows, vectors):
        update_params.append(
            (np.asarray(vector, dtype="<f4").tobytes(), used_name, int(row["id"]))
        )
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.executemany(
            "UPDATE chunks SET vector = ?, embedding = ? WHERE id = ?", update_params
        )
        if int(kb_id or 0) > 0:
            connection.execute(
                "UPDATE documents SET embedding = ? WHERE kb_id = ?", (used_name, int(kb_id))
            )
        elif int(user_id or 0) > 0:
            connection.execute(
                "UPDATE documents SET embedding = ? WHERE user_id = ?", (used_name, int(user_id))
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return {"reindexed": len(rows), "embedding": used_name}


def get_document(doc_id: int) -> Optional[Dict[str, Any]]:
    init_db()
    connection = connect()
    try:
        row = connection.execute(
            "SELECT * FROM documents WHERE doc_id = ?", (int(doc_id),)
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()
