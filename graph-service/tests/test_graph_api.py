"""graph-service HTTP 集成测试（FastAPI TestClient + 真实 Neo4j/SQLite 后端）。

覆盖契约：
* GET /health
* POST /v1/ingest -> nodes/edges
* GET /v1/graph/{kb_id} -> ECharts nodes/edges
* POST /v1/retrieve -> matched + 1 跳子图 + context
* DELETE /v1/doc/{doc_id} -> 删文档、删该 doc 的 CO_OCCURS、清理孤立实体
* DELETE /v1/kb/{kb_id} -> 清空整库
* X-Internal-Token 鉴权、user_id 隔离
"""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

KB_ID = 91001
DOC_A = 91001
DOC_B = 91002
USER_ID = 37
OTHER_USER_ID = 38
HEADERS = {"X-Internal-Token": config.INTERNAL_TOKEN}

TEXT_A = [
    "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单，确认商品数量和质量。",
    "质检员对到货商品进行质量检验，不合格商品放入退货区，并通知采购部门处理。",
]
TEXT_B = [
    "库存盘点每月一次，仓库主管组织盘点，盘点差异需上报财务部门。",
    "冷库温度应保持在2-8摄氏度，湿度不超过75%，温湿度记录仪每天记录。",
]

state = {}


def chunks(texts):
    return [{"chunk_id": f"1-c{i}", "index": i, "text": text} for i, text in enumerate(texts)]


def ingest(client, doc_id, filename, texts, user_id=USER_ID):
    response = client.post(
        "/v1/ingest",
        headers=HEADERS,
        json={
            "kb_id": KB_ID,
            "doc_id": doc_id,
            "user_id": user_id,
            "filename": filename,
            "chunks": chunks(texts),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        # 清理历史残留（测试库 ID 专用）
        test_client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        yield test_client
        test_client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)


def test_01_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["backend"] in ("neo4j", "sqlite")
    if data["backend"] == "neo4j":
        assert data["neo4j"] is True
    state["backend"] = data["backend"]


def test_02_auth_required(client):
    response = client.post("/v1/retrieve", json={"query": "库存", "kb_id": KB_ID, "user_id": USER_ID})
    assert response.status_code == 401
    data = response.json()
    assert data["ok"] is False and data["code"] == "UNAUTHORIZED"

    wrong = client.get(f"/v1/graph/{KB_ID}", headers={"X-Internal-Token": "wrong-token"})
    assert wrong.status_code == 401


def test_03_ingest_document_a(client):
    data = ingest(client, DOC_A, "WMS入库管理制度.txt", TEXT_A)
    assert data["ok"] is True
    assert data["nodes"] > 0 and data["edges"] > 0
    state["a_nodes"] = data["nodes"]
    state["a_edges"] = data["edges"]

    # 同一文档重复 ingest 应幂等（先删旧图数据再重建）
    again = ingest(client, DOC_A, "WMS入库管理制度.txt", TEXT_A)
    assert again["nodes"] == data["nodes"]
    assert again["edges"] == data["edges"]


def test_04_graph_after_doc_a(client):
    response = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID, "limit": 300}, headers=HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert len(data["nodes"]) == state["a_nodes"]
    assert len(data["edges"]) > 0
    node = data["nodes"][0]
    assert set(("id", "name", "category", "value")) <= set(node)
    assert node["category"] in ("名词", "动名词", "简称", "英文", "专有名词", "名形词", "人名", "地名", "机构名", "名词性语素", "音译人名", "词汇")
    edge = data["edges"][0]
    assert edge["label"] == "共现"
    assert set(("source", "target", "weight")) <= set(edge)
    node_ids = {item["id"] for item in data["nodes"]}
    assert edge["source"] in node_ids and edge["target"] in node_ids


def test_05_retrieve(client):
    response = client.post(
        "/v1/retrieve",
        headers=HEADERS,
        json={"query": "入库流程和质量检验要求是什么", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 10},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["matched"], "query 应命中实体"
    assert data["nodes"], "应返回 1 跳子图节点"
    assert data["edges"], "应返回共现边"
    assert "共现" in data["context"]
    assert "WMS入库管理制度.txt" in data["context"]
    state["retrieve_nodes"] = len(data["nodes"])


def test_06_retrieve_no_match(client):
    response = client.post(
        "/v1/retrieve",
        headers=HEADERS,
        json={"query": "量子纠缠光合作用", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 5},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["nodes"] == [] and data["edges"] == []
    assert "未找到" in data["context"]


def test_07_user_isolation(client):
    response = client.get(
        f"/v1/graph/{KB_ID}", params={"user_id": OTHER_USER_ID}, headers=HEADERS
    )
    assert response.status_code == 200
    data = response.json()
    assert data["nodes"] == [] and data["edges"] == []


def test_08_ingest_document_b(client):
    data = ingest(client, DOC_B, "WMS盘点与温湿度制度.md", TEXT_B)
    assert data["ok"] is True
    state["b_nodes"] = data["nodes"]

    response = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS)
    graph = response.json()
    names = {node["name"] for node in graph["nodes"]}
    assert "盘点" in names and "冷库" in names
    assert len(graph["nodes"]) >= max(state["a_nodes"], state["b_nodes"])


def test_09_delete_doc(client):
    response = client.delete(f"/v1/doc/{DOC_A}", headers=HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["deleted"] > 0
    assert data["relationships"] == state["a_edges"]
    assert data["documents"] == 1

    graph = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
    names = {node["name"] for node in graph["nodes"]}
    assert "质检员" not in names, f"文档 A 独有实体应被清理：{names}"
    assert "盘点" in names, "文档 B 实体应保留"
    # 删除不存在的文档应成功且 deleted = 0
    again = client.delete(f"/v1/doc/{DOC_A}", headers=HEADERS).json()
    assert again["ok"] is True and again["deleted"] == 0


def test_10_delete_kb(client):
    response = client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True and data["deleted"] > 0

    graph = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
    assert graph["nodes"] == [] and graph["edges"] == []

    # 重复删除幂等
    again = client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS).json()
    assert again["ok"] is True and again["deleted"] == 0


def test_11_bad_request(client):
    response = client.post(
        "/v1/ingest",
        headers=HEADERS,
        json={"kb_id": 0, "doc_id": 1, "user_id": USER_ID, "chunks": []},
    )
    assert response.status_code == 400
    data = response.json()
    assert data["ok"] is False and data["code"] == "BAD_REQUEST"

    missing = client.post("/v1/retrieve", headers=HEADERS, json={"kb_id": KB_ID})
    assert missing.status_code == 422
    assert missing.json()["ok"] is False
