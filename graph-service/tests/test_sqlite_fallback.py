"""SQLite 回退存储测试（不依赖 Neo4j）：同一 API 语义。"""
import tempfile
from pathlib import Path

from app import extractor
from app.graph_store import SQLiteGraphStore

KB_ID = 93001
DOC_ID = 93001
USER_ID = 37

TEXTS = [
    "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单。",
    "库存盘点每月一次，仓库主管组织盘点，盘点差异需上报财务部门。",
]


def test_sqlite_ingest_graph_retrieve_delete():
    with tempfile.TemporaryDirectory() as tmp:
        store = SQLiteGraphStore(Path(tmp) / "graph.db")
        try:
            assert store.health() is True
            chunks = [
                {"chunk_id": f"1-c{i}", "index": i, "text": text} for i, text in enumerate(TEXTS)
            ]
            extraction = extractor.extract_document(chunks)
            entity_rows, pair_rows = extraction.rows(KB_ID)
            stats = store.ingest(
                {
                    "doc_id": DOC_ID,
                    "kb_id": KB_ID,
                    "user_id": USER_ID,
                    "filename": "SQLite回退测试.txt",
                    "chunk_count": len(chunks),
                },
                entity_rows,
                pair_rows,
            )
            assert stats["nodes"] == len(entity_rows) > 0
            assert stats["edges"] == len(pair_rows) > 0

            graph = store.graph(KB_ID, USER_ID, 300)
            assert len(graph["nodes"]) == len(entity_rows)
            assert len(graph["edges"]) > 0
            assert graph["nodes"][0]["category"]

            # 用户隔离
            assert store.graph(KB_ID, 38, 300)["nodes"] == []

            retrieve = store.retrieve(extractor.query_terms("入库流程"), KB_ID, USER_ID, 5)
            assert retrieve["matched"]
            assert retrieve["nodes"]
            assert "共现" in retrieve["context"]

            delete_doc = store.delete_doc(DOC_ID)
            assert delete_doc["documents"] == 1
            assert delete_doc["relationships"] == len(pair_rows)
            graph_after = store.graph(KB_ID, USER_ID, 300)
            assert graph_after["nodes"] == [] and graph_after["edges"] == []

            # 重复删除幂等
            assert store.delete_doc(DOC_ID)["deleted"] == 0
            assert store.delete_kb(KB_ID)["deleted"] == 0
        finally:
            store.close()
