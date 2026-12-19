"""Neo4j 库内证据脚本：验证图模型、标签隔离与删除彻底性。

前置：graph-service 已在 8003 启动（默认直连 Neo4j 2026.08.1）。
用法： .venv\Scripts\python.exe tests\neo4j_evidence.py

流程：
1) 通过 HTTP ingest 一个临时知识库（kb_id=92101，两篇文档）；
2) 用 Neo4j Python 驱动直接检查 KbEntity/KbDocument/CO_OCCURS/MENTIONS 的实际数量与样例；
3) 确认共享库中其他模块数据（:Entity/:Problem 等）数量未变化；
4) 通过 HTTP 删除 KB，再次确认本服务数据归零、他人数据不变。
"""
import json
import os

import httpx
from neo4j import GraphDatabase

BASE_URL = os.getenv("GRAPH_BASE_URL", "http://127.0.0.1:8003").rstrip("/")
TOKEN = os.getenv("GRAPH_INTERNAL_TOKEN", "dev-graph-token")
HEADERS = {"X-Internal-Token": TOKEN}
KB_ID = 92101
DOC_A = 92101
DOC_B = 92102
USER_ID = 37
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")

DOCS = {
    DOC_A: (
        "Neo4j模型验证-入库制度.txt",
        [
            "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单。",
            "质检员对到货商品进行质量检验，不合格商品放入退货区。",
        ],
    ),
    DOC_B: (
        "Neo4j模型验证-库存盘点.md",
        [
            "库存盘点每月一次，仓库主管组织盘点，盘点差异需上报财务部门。",
            "冷库温度应保持在2-8摄氏度，湿度不超过75%，温湿度记录仪每天记录。",
        ],
    ),
}

OTHER_LABELS = ["Problem", "Category", "Difficulty", "Platform"]


def snapshot(driver):
    result = {}
    with driver.session() as session:
        for query, key in (
            ("MATCH (e:Entity) RETURN count(e) AS c", "Entity(其他模块)"),
            ("MATCH (e:KbEntity) RETURN count(e) AS c", "KbEntity(本服务)"),
            ("MATCH (d:KbDocument) RETURN count(d) AS c", "KbDocument(本服务)"),
            ("MATCH ()-[r:CO_OCCURS]->() RETURN count(r) AS c", "CO_OCCURS(本服务)"),
            ("MATCH ()-[r:MENTIONS]->() RETURN count(r) AS c", "MENTIONS(本服务)"),
        ):
            result[key] = session.run(query).single()["c"]
        for label in OTHER_LABELS:
            result[label] = session.run(
                f"MATCH (n:{label}) RETURN count(n) AS c"
            ).single()["c"]
    return result


def main() -> int:
    client = httpx.Client(base_url=BASE_URL, timeout=30.0)
    driver = GraphDatabase.driver(NEO4J_URI, auth=None)
    try:
        health = client.get("/health").json()
        print("health:", json.dumps(health, ensure_ascii=False))

        client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        before = snapshot(driver)
        print("\n== 写入前共享库快照 ==")
        print(json.dumps(before, ensure_ascii=False, indent=2))

        for doc_id, (filename, texts) in DOCS.items():
            response = client.post(
                "/v1/ingest",
                headers=HEADERS,
                json={
                    "kb_id": KB_ID,
                    "doc_id": doc_id,
                    "user_id": USER_ID,
                    "filename": filename,
                    "chunks": [
                        {"chunk_id": f"{doc_id}-c{i}", "index": i, "text": text}
                        for i, text in enumerate(texts)
                    ],
                },
            )
            print(f"ingest doc={doc_id} ->", response.status_code, response.json())

        graph = client.get(
            f"/v1/graph/{KB_ID}", params={"user_id": USER_ID, "limit": 300}, headers=HEADERS
        ).json()
        print(f"\n/v1/graph -> nodes={len(graph['nodes'])} edges={len(graph['edges'])}")
        retrieve = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": "入库质量检验要求", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 5},
        ).json()
        print("retrieve matched:", retrieve.get("matched"), "nodes:", len(retrieve.get("nodes", [])))

        during = snapshot(driver)
        print("\n== 写入后共享库快照 ==")
        print(json.dumps(during, ensure_ascii=False, indent=2))
        with driver.session() as session:
            print("\n== Neo4j 实际节点/关系样例 ==")
            for record in session.run(
                "MATCH (d:KbDocument {kb_id: $kb}) "
                "RETURN d.doc_id AS doc_id, d.filename AS filename, d.kb_id AS kb_id, d.user_id AS user_id",
                kb=KB_ID,
            ):
                print("Document:", dict(record))
            for record in session.run(
                "MATCH (d:KbDocument {kb_id: $kb})-[:MENTIONS {count: $count}]->(e:KbEntity) "
                "RETURN d.filename AS filename, e.name AS name, e.type AS type, e.value AS value "
                "ORDER BY name LIMIT 5",
                kb=KB_ID,
                count=1,
            ):
                print("MENTIONS(count=1):", dict(record))
            for record in session.run(
                "MATCH (a:KbEntity {kb_id: $kb})-[r:CO_OCCURS]->(b:KbEntity {kb_id: $kb}) "
                "RETURN a.name AS source, b.name AS target, r.weight AS weight, r.doc_id AS doc_id "
                "ORDER BY weight DESC LIMIT 5",
                kb=KB_ID,
            ):
                print("CO_OCCURS:", dict(record))
            print("\n== 本服务标签上创建的 schema ==")
            for record in session.run(
                "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties RETURN name, type, labelsOrTypes, properties"
            ):
                data = dict(record)
                if data["labelsOrTypes"] and any(
                    label in ("KbEntity", "KbDocument") for label in data["labelsOrTypes"]
                ):
                    print("constraint:", data)

        deleted = client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS).json()
        print("\nDELETE /v1/kb ->", json.dumps(deleted, ensure_ascii=False))
        after = snapshot(driver)
        print("\n== 删除后共享库快照 ==")
        print(json.dumps(after, ensure_ascii=False, indent=2))

        graph_after = client.get(
            f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS
        ).json()
        print(f"\n删除后 /v1/graph -> nodes={len(graph_after['nodes'])} edges={len(graph_after['edges'])}")

        ok = (
            during["KbEntity(本服务)"] > 0
            and during["KbDocument(本服务)"] == 2
            and during["CO_OCCURS(本服务)"] > 0
            and during["MENTIONS(本服务)"] > 0
            and after["KbEntity(本服务)"] == 0
            and after["KbDocument(本服务)"] == 0
            and after["CO_OCCURS(本服务)"] == 0
            and after["MENTIONS(本服务)"] == 0
            and after["Entity(其他模块)"] == before["Entity(其他模块)"]
            and all(after[label] == before[label] for label in OTHER_LABELS)
        )
        print("\n证据校验:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        try:
            client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        except Exception:
            pass
        client.close()
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
