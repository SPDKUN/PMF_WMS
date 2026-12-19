"""真实 HTTP 冒烟测试（对已启动的 8003 服务做端到端验收）。

用法（Windows PowerShell）：
    # 终端 1：启动服务
    cd graph-service
    .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003
    # 终端 2：跑冒烟脚本
    .venv\Scripts\python.exe tests\smoke_http.py

环境变量：
    GRAPH_BASE_URL       默认 http://127.0.0.1:8003
    GRAPH_INTERNAL_TOKEN 默认 dev-graph-token
    SMOKE_KB_ID          默认 92001（测试专用，结束会清理）

脚本会真实调用：/health -> /v1/ingest（2 篇文档）-> /v1/graph -> /v1/retrieve -> 未命中检索
-> /v1/doc 删除 -> /v1/kb 删除 -> 再次 /v1/graph 确认图为空，并打印每一步的真实响应摘要。
"""
import json
import os
import sys

import httpx

BASE_URL = os.getenv("GRAPH_BASE_URL", "http://127.0.0.1:8003").rstrip("/")
TOKEN = os.getenv("GRAPH_INTERNAL_TOKEN", "dev-graph-token")
HEADERS = {"X-Internal-Token": TOKEN}
KB_ID = int(os.getenv("SMOKE_KB_ID", "92001"))
DOC_A = KB_ID
DOC_B = KB_ID + 1
USER_ID = 37
OTHER_USER_ID = 38

PASSED = []
FAILED = []


def section(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print(f"[PASS] {name}" + (f"  {detail}" if detail else ""))
    else:
        FAILED.append(name)
        print(f"[FAIL] {name}  {detail}")


def dump(data, max_len: int = 1200) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return text if len(text) <= max_len else text[:max_len] + "\n... (truncated)"


DOC_A_CHUNKS = [
    "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单，确认商品数量和质量。",
    "质检员对到货商品进行质量检验，不合格商品放入退货区，并通知采购部门处理。",
    "入库商品上架时需扫描库位码，系统自动更新库存数量与库存状态。",
]
DOC_B_CHUNKS = [
    "库存盘点每月一次，仓库主管组织盘点，盘点差异需上报财务部门。",
    "冷库温度应保持在2-8摄氏度，湿度不超过75%，温湿度记录仪每天记录。",
    "出库拣货按照先进先出原则，拣货完成后由复核员核对出库单。",
]


def main() -> int:
    client = httpx.Client(base_url=BASE_URL, timeout=30.0)
    section(f"graph-service 真实 HTTP 冒烟测试 base_url={BASE_URL}")
    try:
        # ---------- 0. 健康检查 ----------
        response = client.get("/health")
        print("GET /health ->", response.status_code, response.text)
        check("health 200", response.status_code == 200)
        health = response.json()
        check("health.status == ok", health.get("status") == "ok", str(health))
        if health.get("backend") == "neo4j":
            check("health.neo4j == true", health.get("neo4j") is True, str(health))
        else:
            print(f"[INFO] 当前后端为 {health.get('backend')}（Neo4j 不可用时的回退模式）")

        # ---------- 0.1 内部 token 鉴权 ----------
        no_token = client.post("/v1/retrieve", json={"query": "库存", "kb_id": KB_ID, "user_id": USER_ID})
        print("\n无 token POST /v1/retrieve ->", no_token.status_code, no_token.text)
        check("无 token 返回 401", no_token.status_code == 401 and no_token.json().get("code") == "UNAUTHORIZED")

        # 清理历史残留
        client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)

        # ---------- 1. ingest 文档 A ----------
        section("1) POST /v1/ingest 文档 A")
        payload_a = {
            "kb_id": KB_ID,
            "doc_id": DOC_A,
            "user_id": USER_ID,
            "filename": "WMS入库管理制度.txt",
            "chunks": [
                {"chunk_id": f"{KB_ID}-c{i}", "index": i, "text": text}
                for i, text in enumerate(DOC_A_CHUNKS)
            ],
        }
        response = client.post("/v1/ingest", headers=HEADERS, json=payload_a)
        print("POST /v1/ingest ->", response.status_code)
        print(dump(response.json()))
        check("ingest A 200", response.status_code == 200)
        data_a = response.json()
        check(
            "ingest A 返回 nodes/edges",
            data_a.get("ok") is True and data_a.get("nodes", 0) > 0 and data_a.get("edges", 0) > 0,
            f"nodes={data_a.get('nodes')} edges={data_a.get('edges')}",
        )

        # ---------- 2. ingest 文档 B ----------
        section("2) POST /v1/ingest 文档 B")
        payload_b = {
            "kb_id": KB_ID,
            "doc_id": DOC_B,
            "user_id": USER_ID,
            "filename": "WMS盘点与温湿度制度.md",
            "chunks": [
                {"chunk_id": f"{KB_ID + 1}-c{i}", "index": i, "text": text}
                for i, text in enumerate(DOC_B_CHUNKS)
            ],
        }
        response = client.post("/v1/ingest", headers=HEADERS, json=payload_b)
        print("POST /v1/ingest ->", response.status_code)
        print(dump(response.json()))
        check("ingest B 200", response.status_code == 200)

        # ---------- 3. 图谱查询 ----------
        section("3) GET /v1/graph/{kb_id}?user_id=37")
        response = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID, "limit": 300}, headers=HEADERS)
        graph = response.json()
        nodes = graph.get("nodes", [])
        edges = graph.get("edges", [])
        print(f"GET /v1/graph/{KB_ID} ->", response.status_code, f"nodes={len(nodes)} edges={len(edges)}")
        print("nodes 示例：", json.dumps(nodes[:3], ensure_ascii=False))
        print("edges 示例：", json.dumps(edges[:3], ensure_ascii=False))
        check("graph 200 且节点非空", response.status_code == 200 and len(nodes) > 0, f"nodes={len(nodes)}")
        check("graph 边非空", len(edges) > 0, f"edges={len(edges)}")
        node_ids = {node["id"] for node in nodes}
        check(
            "graph 边端点都存在",
            all(edge["source"] in node_ids and edge["target"] in node_ids for edge in edges),
        )
        check("graph 节点含 category/value", all("category" in n and "value" in n for n in nodes))

        # 用户隔离
        other = client.get(
            f"/v1/graph/{KB_ID}", params={"user_id": OTHER_USER_ID}, headers=HEADERS
        ).json()
        print(f"用户隔离检查 user_id={OTHER_USER_ID}: nodes={len(other.get('nodes', []))}")
        check("不同 user_id 看不到图", other.get("nodes") == [] and other.get("edges") == [])

        # ---------- 4. GraphRAG 检索 ----------
        section("4) POST /v1/retrieve 命中检索")
        query = "入库流程和质量检验有什么要求"
        response = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": query, "kb_id": KB_ID, "user_id": USER_ID, "top_k": 10},
        )
        retrieve = response.json()
        print(f"POST /v1/retrieve query={query!r} ->", response.status_code)
        print("matched:", json.dumps(retrieve.get("matched"), ensure_ascii=False))
        print(f"nodes={len(retrieve.get('nodes', []))} edges={len(retrieve.get('edges', []))}")
        print("context:")
        print(retrieve.get("context", ""))
        check("retrieve 200", response.status_code == 200)
        check("retrieve 命中实体", bool(retrieve.get("matched")), str(retrieve.get("matched")))
        check("retrieve 1 跳子图非空", bool(retrieve.get("nodes")) and bool(retrieve.get("edges")))
        check("context 含共现描述", "共现" in retrieve.get("context", ""))
        check("context 含文档名", "WMS入库管理制度.txt" in retrieve.get("context", ""))

        # ---------- 4.1 无命中查询 ----------
        section("4.1) POST /v1/retrieve 未命中检索")
        response = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": "量子纠缠光合作用", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 5},
        )
        miss = response.json()
        print("matched:", miss.get("matched"), "context:", miss.get("context"))
        check("未命中时返回空图并给中文提示", miss.get("nodes") == [] and "未找到" in miss.get("context", ""))

        # ---------- 5. 删除文档 A ----------
        section("5) DELETE /v1/doc/{doc_id} 删除文档 A")
        response = client.delete(f"/v1/doc/{DOC_A}", headers=HEADERS)
        print("DELETE ->", response.status_code, dump(response.json()))
        deleted_a = response.json()
        check("删除文档 A 成功", response.status_code == 200 and deleted_a.get("deleted", 0) > 0)
        check("删除关系数等于文档 A 边数", deleted_a.get("relationships") == data_a.get("edges"))

        graph_after_doc = client.get(
            f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS
        ).json()
        names_after = {node["name"] for node in graph_after_doc["nodes"]}
        print("删除 A 后剩余节点数：", len(graph_after_doc["nodes"]), "，剩余实体示例：", sorted(names_after)[:12])
        check("文档 A 独有实体已清理（质检员）", "质检员" not in names_after, str(sorted(names_after)))
        check("文档 B 实体保留（盘点）", "盘点" in names_after)

        # ---------- 6. 删除知识库 ----------
        section("6) DELETE /v1/kb/{kb_id} 删除知识库")
        response = client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        print("DELETE ->", response.status_code, dump(response.json()))
        check("删除知识库成功", response.status_code == 200 and response.json().get("deleted", 0) > 0)
        empty = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
        print(f"删除后 GET /v1/graph/{KB_ID} -> nodes={len(empty.get('nodes', []))} edges={len(empty.get('edges', []))}")
        check("删除知识库后图为空", empty.get("nodes") == [] and empty.get("edges") == [])

        # ---------- 7. 再次健康检查 ----------
        response = client.get("/health")
        print("\nGET /health ->", response.status_code, response.text)
        check("收尾 health 200", response.status_code == 200)
    except Exception as exc:  # noqa: BLE001 - 冒烟脚本需要打印失败原因
        print(f"\n[ERROR] 冒烟测试异常：{type(exc).__name__}: {exc}")
        FAILED.append("exception")
    finally:
        try:
            client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        except Exception:
            pass
        client.close()

    section("冒烟测试结果")
    print(f"PASSED: {len(PASSED)}  FAILED: {len(FAILED)}")
    if FAILED:
        print("失败项：" + ", ".join(FAILED))
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
