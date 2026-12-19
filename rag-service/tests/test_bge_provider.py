"""BGE embedding provider 测试（用 mock llm-service，不依赖真实 BGE 模型）。

覆盖：
- EMBEDDING_PROVIDER=auto 时探测 /v1/embed/status & /health 的 bge_loaded；
- 文档入库 is_query=false、检索 query is_query=true、X-Internal-Token 透传、512 维 L2 归一化；
- 向量写入 SQLite 后 stats 正确、检索可排序；
- POST /v1/reindex 对应的 vector_store.reindex_kb：hash 向量 -> BGE 向量并更新 embedding 名称；
- BGE 调用失败自动回退 hash；EMBEDDING_PROVIDER=hash 强制离线模式。

用法（在 rag-service 目录）：
    .venv\\Scripts\\python.exe tests\\test_bge_provider.py
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TMP_DIR = BASE_DIR / "tests" / "_tmp" / "bge_provider"
if TMP_DIR.exists():
    shutil.rmtree(TMP_DIR, ignore_errors=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)

# 必须在 import app.* 之前设置环境变量（config 在 import 时读取）
os.environ["RAG_DATA_DIR"] = str(TMP_DIR / "data")
os.environ["EMBEDDING_PROVIDER"] = "auto"
os.environ["LLM_SERVICE_URL"] = "http://127.0.0.1:8016"
os.environ["LLM_SERVICE_TOKEN"] = "dev-llm-token"
sys.path.insert(0, str(BASE_DIR))

import numpy as np  # noqa: E402

from app import embeddings, embedder, vector_store  # noqa: E402
from app.config import settings  # noqa: E402

MOCK_PORT = 8016
_passed = 0
_failed = 0
_seen_requests = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global _passed, _failed
    if condition:
        _passed += 1
        print(f"[PASS] {name}")
    else:
        _failed += 1
        print(f"[FAIL] {name} {detail}")


def deterministic_vector(text: str) -> list:
    seed = int.from_bytes(hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest(), "little")
    rng = np.random.default_rng(seed)
    vector = rng.standard_normal(512).astype(np.float32)
    vector /= np.linalg.norm(vector)
    return vector.tolist()


class MockEmbedHandler(BaseHTTPRequestHandler):
    loaded = True
    fail = False

    def log_message(self, fmt, *args):  # 静默
        return

    def _send_json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        if self.path == "/v1/embed/status":
            self._send_json(
                200,
                {
                    "loaded": bool(type(self).loaded),
                    "model": "bge-small-zh-v1.5",
                    "dim": 512,
                    "error": None,
                },
            )
        elif self.path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "bge_loaded": bool(type(self).loaded),
                    "bge_model": "bge-small-zh-v1.5",
                },
            )
        else:
            self._send_json(404, {"detail": "not found"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if self.path != "/v1/embed":
            self._send_json(404, {"detail": "not found"})
            return
        if type(self).fail:
            self._send_json(500, {"detail": "mock bge failure"})
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            payload = {}
        payload["_token"] = self.headers.get("X-Internal-Token", "")
        _seen_requests.append(payload)
        texts = [str(item) for item in payload.get("texts") or []]
        self._send_json(
            200,
            {
                "embeddings": [deterministic_vector(text) for text in texts],
                "dim": 512,
                "model": "bge-small-zh-v1.5",
                "is_query": bool(payload.get("is_query")),
            },
        )


def start_mock() -> HTTPServer:
    server = HTTPServer(("127.0.0.1", MOCK_PORT), MockEmbedHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def make_chunk_items(texts):
    return [
        {"chunk_index": index, "text": text, "char_count": len(text)}
        for index, text in enumerate(texts)
    ]


def main() -> int:
    server = start_mock()
    try:
        print("=" * 72)
        print("测试 1/6：provider 探测（auto -> bge）")
        print("=" * 72)
        embeddings._invalidate_probe()
        check("bge_available()==True", embeddings.bge_available(force=True) is True)
        check("resolved_provider()==bge", embeddings.resolved_provider() == "bge", embeddings.resolved_provider())
        check("embedding_name()==bge-small-zh-v1.5", embeddings.embedding_name() == "bge-small-zh-v1.5")
        status = embeddings.provider_status()
        check(
            "provider_status 字段完整",
            {"configured", "resolved", "name", "bge_available", "bge_service_online", "embed_url"} <= set(status),
        )
        check("bge_service_online=true", status.get("bge_service_online") is True)
        print("  status =", json.dumps(status, ensure_ascii=False))

        print()
        print("=" * 72)
        print("测试 2/6：文档/查询向量化（is_query、token、维度、归一化）")
        print("=" * 72)
        _seen_requests.clear()
        doc_texts = ["冷库的温度范围是 2 至 8 摄氏度。", "出库必须遵循先进先出原则。"]
        doc_vectors, doc_name = embeddings.embed_documents(doc_texts)
        check("文档 embedding 名称 bge", doc_name == "bge-small-zh-v1.5", doc_name)
        check("文档向量 shape=(2,512)", doc_vectors.shape == (2, 512), str(doc_vectors.shape))
        norms = np.linalg.norm(doc_vectors, axis=1)
        check("文档向量 L2 归一化", bool(np.allclose(norms, 1.0, atol=1e-5)), str(norms))
        check("文档请求 is_query=False", _seen_requests and _seen_requests[0].get("is_query") is False, str(_seen_requests[:1]))
        check("请求带 X-Internal-Token", _seen_requests[0].get("_token") == settings.embed_service_token)

        _seen_requests.clear()
        query_vector, query_name = embeddings.embed_query("冷库温度要求")
        check("query embedding 名称 bge", query_name == "bge-small-zh-v1.5", query_name)
        check("query 向量 shape=(512,)", query_vector.shape == (512,), str(query_vector.shape))
        check("query 请求 is_query=True", _seen_requests and _seen_requests[0].get("is_query") is True, str(_seen_requests[:1]))

        print()
        print("=" * 72)
        print("测试 3/6：BGE 向量入库 + 检索 + stats")
        print("=" * 72)
        kb_id = 9901
        vector_store.delete_kb(kb_id)
        texts = ["冷库的温度范围是 2 至 8 摄氏度。", "盘点差异需要复盘后由仓库主管审批。"]
        vectors, name = embeddings.embed_documents(texts)
        stored = vector_store.add_document(
            kb_id=kb_id, user_id=37, filename="bge_test.md", ext=".md", encoding="utf-8",
            chars=sum(len(t) for t in texts), chunk_items=make_chunk_items(texts),
            vectors=vectors, embedding_name=name, requested_doc_id=990001,
        )
        check("add_document 成功", stored["doc_id"] == 990001 and stored["chunks"] == 2, str(stored))
        stats = vector_store.stats_for_kb(kb_id=kb_id, user_id=37)
        print("  stats =", json.dumps(stats, ensure_ascii=False))
        check("stats documents=1", stats["documents"] == 1)
        check("stats chunks=2", stats["chunks"] == 2)
        check("stats embedding=bge", stats["embedding"] == "bge-small-zh-v1.5", stats["embedding"])
        check("stats avg_chunk_chars>0", stats["avg_chunk_chars"] > 0)
        results = vector_store.search(kb_id=kb_id, query_text="冷库的温度范围是 2 至 8 摄氏度。", top_k=2)
        check("BGE 检索有结果", len(results) == 2, str(len(results)))
        if results:
            check("BGE 检索 top1 命中同文本块", results[0]["chunk_id"] == "990001-c0", str(results[0]))
            check("BGE 同文本相似度接近 1", results[0]["score"] > 0.99, str(results[0]["score"]))

        print()
        print("=" * 72)
        print("测试 4/6：reindex（hash 向量 -> BGE 向量）")
        print("=" * 72)
        kb2 = 9902
        vector_store.delete_kb(kb2)
        hash_texts = ["冷冻库温度要求为零下 18 摄氏度以下。"]
        hash_vectors = embedder.embed_texts(hash_texts)
        vector_store.add_document(
            kb_id=kb2, user_id=37, filename="hash_doc.md", ext=".md", encoding="utf-8",
            chars=len(hash_texts[0]), chunk_items=make_chunk_items(hash_texts),
            vectors=hash_vectors, embedding_name="hash-512", requested_doc_id=990002,
        )
        before = vector_store.stats_for_kb(kb_id=kb2)
        check("reindex 前 embedding=hash-512", before["embedding"] == "hash-512", before["embedding"])
        result = vector_store.reindex_kb(kb_id=kb2, user_id=37)
        check("reindex 返回 reindexed=1", result["reindexed"] == 1, str(result))
        check("reindex 后 embedding=bge", result["embedding"] == "bge-small-zh-v1.5", result["embedding"])
        after = vector_store.stats_for_kb(kb_id=kb2)
        check("reindex 后 stats embedding=bge", after["embedding"] == "bge-small-zh-v1.5", after["embedding"])
        # 直接读 DB 确认 vector BLOB 已变化且维度 512
        conn = vector_store.connect()
        try:
            row = conn.execute("SELECT vector, embedding FROM chunks WHERE kb_id = ?", (kb2,)).fetchone()
        finally:
            conn.close()
        new_vector = np.frombuffer(row["vector"], dtype=np.float32)
        check("reindex 后向量维度 512", new_vector.shape == (512,), str(new_vector.shape))
        check("reindex 后向量已变化", not np.array_equal(new_vector, hash_vectors[0]), "BLOB 未变化")
        check("reindex 后 chunk.embedding 已更新", row["embedding"] == "bge-small-zh-v1.5", row["embedding"])

        print()
        print("=" * 72)
        print("测试 5/6：BGE 调用失败自动回退 hash")
        print("=" * 72)
        MockEmbedHandler.fail = True
        embeddings._invalidate_probe()
        fallback_vectors, fallback_name = embeddings.embed_documents(["回退测试文本"])
        check("embed_documents 回退 hash-512", fallback_name == "hash-512", fallback_name)
        check("回退向量 shape=(1,512)", fallback_vectors.shape == (1, 512), str(fallback_vectors.shape))
        fallback_query, fallback_query_name = embeddings.embed_query("回退查询")
        check("embed_query 回退 hash-512", fallback_query_name == "hash-512", fallback_query_name)
        MockEmbedHandler.fail = False
        embeddings._invalidate_probe()

        print()
        print("=" * 72)
        print("测试 6/6：EMBEDDING_PROVIDER=hash 强制离线模式 + 空 KB stats")
        print("=" * 72)
        embeddings._invalidate_probe()
        settings.embedding_provider = "hash"
        check("hash 模式 bge_available()==False", embeddings.bge_available(force=True) is False)
        check("hash 模式仍能探测 bge_service_online=true", embeddings.bge_service_online(force=True) is True)
        check("hash 模式 resolved_provider()==hash", embeddings.resolved_provider() == "hash")
        hash_vectors2, hash_name2 = embeddings.embed_documents(["离线模式文本"])
        check("hash 模式 embedding_name=hash-512", hash_name2 == "hash-512", hash_name2)
        settings.embedding_provider = "auto"
        embeddings._invalidate_probe()
        empty_stats = vector_store.stats_for_kb(kb_id=999999)
        check("空 KB documents=0", empty_stats["documents"] == 0)
        check("空 KB chunks=0", empty_stats["chunks"] == 0)
        check("空 KB avg_chunk_chars=0", empty_stats["avg_chunk_chars"] == 0)
        check("空 KB embedding 为当前 provider", empty_stats["embedding"] in {"bge-small-zh-v1.5", "hash-512"}, empty_stats["embedding"])

        vector_store.delete_kb(kb_id)
        vector_store.delete_kb(kb2)
    finally:
        server.shutdown()
        server.server_close()

    print()
    print("=" * 72)
    print(f"结果：PASS={_passed} FAIL={_failed}")
    print("=" * 72)
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
