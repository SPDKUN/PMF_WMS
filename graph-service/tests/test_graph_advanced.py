"""graph-service 高级功能（契约 v2）测试：多跳检索 / 路径 / 统计。

覆盖：
* POST /v1/retrieve 可选 hops（默认 1，支持 2），paths 最多 10 条（entities/docs/weight）
* 多跳时 nodes/edges 扩展，保留 nodes/edges/context/matched 向后兼容
* GET /v1/stats/{kb_id} -> entities/documents/relations/kb_id
* user_id 隔离、hops 非法 400、未命中空图、删除后统计归零

依赖真实 Neo4j（与 test_graph_api.py 相同环境，使用独立测试 KB 94001）。
"""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

KB_ID = 94001
USER_ID = 37
OTHER_USER_ID = 38
HEADERS = {"X-Internal-Token": config.INTERNAL_TOKEN}

DOC_FILES = {
    94001: (
        "WMS入库管理制度.txt",
        [
            "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单。",
            "质检员对到货商品进行质量检验，检验合格后由仓库管理员安排上架。",
            "入库商品上架时需扫描库位码，系统自动更新库存数量与库存状态。",
        ],
    ),
    94002: (
        "WMS库存盘点制度.md",
        [
            "库存盘点每月一次，仓库主管组织盘点，盘点差异需上报财务部门。",
            "盘点前需冻结库存，盘点完成后由仓库主管复核盘点结果。",
        ],
    ),
    94003: (
        "WMS出库管理制度.txt",
        [
            "出库拣货遵循先进先出原则，拣货完成后由复核员核对出库单。",
            "出库商品需要复核员复核，库存不足时暂停出库并通知仓库主管。",
        ],
    ),
}
DOC_FILENAMES = {item[0] for item in DOC_FILES.values()}
state = {}


def chunks(texts):
    return [{"chunk_id": f"1-c{i}", "index": i, "text": text} for i, text in enumerate(texts)]


def ingest(client, doc_id, filename, texts):
    response = client.post(
        "/v1/ingest",
        headers=HEADERS,
        json={
            "kb_id": KB_ID,
            "doc_id": doc_id,
            "user_id": USER_ID,
            "filename": filename,
            "chunks": chunks(texts),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def retrieve(client, query, hops=None, user_id=USER_ID, top_k=10):
    payload = {"query": query, "kb_id": KB_ID, "user_id": user_id, "top_k": top_k}
    if hops is not None:
        payload["hops"] = hops
    response = client.post("/v1/retrieve", headers=HEADERS, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        test_client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        yield test_client
        test_client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)


def test_01_health_version(client):
    data = client.get("/health").json()
    assert data["status"] == "ok"
    assert data["version"].startswith("1.1"), data
    assert data["backend"] in ("neo4j", "sqlite")
    state["backend"] = data["backend"]


def test_02_ingest_three_docs(client):
    total_edges = 0
    for doc_id, (filename, texts) in DOC_FILES.items():
        data = ingest(client, doc_id, filename, texts)
        assert data["ok"] is True
        assert data["nodes"] > 0 and data["edges"] > 0
        total_edges += data["edges"]
    state["ingest_edges"] = total_edges
    assert total_edges > 0


def test_03_retrieve_default_one_hop(client):
    """默认 hops=1：保留 v1 字段，并新增 paths（每条路径 2 个实体）。"""
    data = retrieve(client, "入库流程和库存盘点有什么要求")
    for key in ("ok", "nodes", "edges", "context", "matched", "paths", "hops"):
        assert key in data, f"缺少字段 {key}"
    assert data["ok"] is True and data["hops"] == 1
    assert data["nodes"] and data["edges"] and data["context"]
    paths = data["paths"]
    assert isinstance(paths, list) and paths, "默认 hops=1 也应返回 paths"
    assert len(paths) <= 10
    for path in paths:
        assert set(path) >= {"entities", "docs", "weight"}
        assert len(path["entities"]) == 2, f"hops=1 路径应为 2 个实体：{path}"
        assert isinstance(path["docs"], list) and path["docs"]
        assert int(path["weight"]) > 0
    state["one_hop_nodes"] = len(data["nodes"])
    state["one_hop_edges"] = len(data["edges"])


def test_04_retrieve_two_hops(client):
    """hops=2：节点/边扩展，paths 出现 3 实体多跳路径，最多 10 条。"""
    data = retrieve(client, "入库流程和库存盘点有什么要求", hops=2)
    assert data["hops"] == 2
    assert len(data["nodes"]) >= state["one_hop_nodes"], "2 跳子图节点应不少于 1 跳"
    assert len(data["edges"]) >= state["one_hop_edges"], "2 跳子图边应不少于 1 跳"
    paths = data["paths"]
    assert len(paths) <= 10
    assert any(len(path["entities"]) >= 3 for path in paths), f"应存在 3 实体多跳路径：{paths}"
    for path in paths:
        assert 2 <= len(path["entities"]) <= 3
        assert int(path["weight"]) > 0
        assert all(isinstance(name, str) and name for name in path["entities"])
        assert all(doc in DOC_FILENAMES for doc in path["docs"]), path["docs"]
    state["two_hop_nodes"] = len(data["nodes"])
    state["two_hop_paths"] = len(paths)


def test_05_paths_consistent_with_nodes(client):
    data = retrieve(client, "库存盘点和出库复核要求", hops=2)
    node_names = {node["name"] for node in data["nodes"]}
    for path in data["paths"]:
        for name in path["entities"]:
            assert name in node_names, f"路径实体 {name} 不在返回节点中"
    # 同一实体集合不应重复出现
    keys = {tuple(sorted(path["entities"])) for path in data["paths"]}
    assert len(keys) == len(data["paths"])


def test_06_stats(client):
    data = client.get(f"/v1/stats/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
    for key in ("ok", "entities", "documents", "relations", "kb_id"):
        assert key in data
    assert data["ok"] is True and data["kb_id"] == KB_ID
    assert data["documents"] == len(DOC_FILES)
    graph = client.get(
        f"/v1/graph/{KB_ID}", params={"user_id": USER_ID, "limit": 300}, headers=HEADERS
    ).json()
    assert data["entities"] == len(graph["nodes"])
    # relations 与 /v1/graph 边语义一致：去重实体对数（<= 原始 CO_OCCURS 关系数）
    assert data["relations"] == len(graph["edges"]), "relations 应等于 /v1/graph 去重边数"
    assert 0 < data["relations"] <= state["ingest_edges"]
    assert data["entities"] > 0


def test_07_stats_user_isolation(client):
    data = client.get(
        f"/v1/stats/{KB_ID}", params={"user_id": OTHER_USER_ID}, headers=HEADERS
    ).json()
    assert data["ok"] is True
    assert data["entities"] == 0 and data["documents"] == 0 and data["relations"] == 0


def test_08_invalid_hops(client):
    for bad in (0, 3, -1):
        response = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": "库存", "kb_id": KB_ID, "user_id": USER_ID, "hops": bad},
        )
        assert response.status_code == 400, response.text
        body = response.json()
        assert body["ok"] is False and body["code"] == "BAD_REQUEST"


def test_09_no_match(client):
    data = retrieve(client, "量子纠缠光合作用")
    assert data["nodes"] == [] and data["edges"] == []
    assert data["paths"] == []
    assert "未找到" in data["context"]


def test_10_delete_kb_and_stats_zero(client):
    deleted = client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS).json()
    assert deleted["ok"] is True and deleted["deleted"] > 0
    stats = client.get(
        f"/v1/stats/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS
    ).json()
    assert stats["entities"] == 0 and stats["documents"] == 0 and stats["relations"] == 0
