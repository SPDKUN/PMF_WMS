"""SQLite 人脸模板存储。

表结构（与 README 一致）：

    CREATE TABLE template (
        user_id    INTEGER PRIMARY KEY,
        embedding  BLOB,     -- float32 512 字节（128 维）
        dim        INTEGER,  -- 特征维度
        quality    REAL,     -- 注册时的质量分
        version    INTEGER,  -- 模板版本，重复注册自增
        created_at TEXT,
        updated_at TEXT
    )

同一次采集重复注册会覆盖模板并把 version + 1。
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import numpy as np

_SCHEMA = """
CREATE TABLE IF NOT EXISTS template (
    user_id    INTEGER PRIMARY KEY,
    embedding  BLOB    NOT NULL,
    dim        INTEGER NOT NULL,
    quality    REAL,
    version    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL
);
"""


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class TemplateStore:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            conn.commit()
        # 允许已存在但缺列的旧库（基础版不迁移，仅保证可读）

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    # ------------------------------------------------------------------
    def upsert(self, user_id: int, embedding: np.ndarray, quality: float) -> dict:
        """新增/覆盖模板，返回 {version, created_at, updated_at, dim, quality}。"""
        vec = np.asarray(embedding, dtype=np.float32).reshape(-1)
        blob = vec.tobytes()
        dim = int(vec.shape[0])
        now = utcnow_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT version, created_at FROM template WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                version = 1
                created_at = now
                conn.execute(
                    "INSERT INTO template(user_id, embedding, dim, quality, version, created_at, updated_at)"
                    " VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (user_id, blob, dim, float(quality), version, created_at, now),
                )
            else:
                version = int(row["version"]) + 1
                created_at = str(row["created_at"])
                conn.execute(
                    "UPDATE template SET embedding = ?, dim = ?, quality = ?, version = ?, updated_at = ?"
                    " WHERE user_id = ?",
                    (blob, dim, float(quality), version, now, user_id),
                )
            conn.commit()
        return {
            "user_id": user_id,
            "version": version,
            "created_at": created_at,
            "updated_at": now,
            "dim": dim,
            "quality": float(quality),
        }

    def get(self, user_id: int) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM template WHERE user_id = ?", (user_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def all(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM template ORDER BY user_id").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def delete(self, user_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM template WHERE user_id = ?", (user_id,))
            conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        emb = np.frombuffer(row["embedding"], dtype=np.float32).copy()
        norm = float(np.linalg.norm(emb))
        if norm > 1e-8:
            emb = emb / norm
        return {
            "user_id": int(row["user_id"]),
            "embedding": emb,
            "dim": int(row["dim"]),
            "quality": None if row["quality"] is None else float(row["quality"]),
            "version": int(row["version"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }


_store: TemplateStore | None = None


def init_store() -> TemplateStore:
    global _store
    if _store is None:
        from . import config

        _store = TemplateStore(config.DB_PATH)
    return _store


def get_store() -> TemplateStore:
    if _store is None:
        return init_store()
    return _store
