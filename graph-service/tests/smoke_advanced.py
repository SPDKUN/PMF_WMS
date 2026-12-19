"""graph-service 高级功能真实 HTTP 冒烟测试（契约 v2）。

前置：graph-service 已在 8003 启动（含 v2 高级功能）。
用法：
    .venv\Scripts\python.exe tests\smoke_advanced.py

覆盖：
1) /health version >= 1.1、neo4j 在线；
2) /v1/ingest 3 篇文档；
3) /v1/retrieve 默认 hops=1：兼容 nodes/edges/context，paths 出现；
4) /v1/retrieve hops=2：节点/边扩展，paths 含 3 实体多跳路径、最多 10 条；
5) /v1/stats/{kb_id}：entities/documents/relations 与 /v1/graph 一致，user_id 隔离；
6) hops 非法返回 400；
7) 清理测试 KB，确认统计归零。
"""
import json
import os
import sys

import httpx

BASE_URL = os.getenv("GRAPH_BASE_URL", "http://127.0.0.1:8003").rstrip("/")
TOKEN = os.getenv("GRAPH_INTERNAL_TOKEN", "dev-graph-token")
HEADERS = {"X-Internal-Token": TOKEN}
KB_ID = 95001
USER_ID = 37
OTHER_USER_ID = 38

DOCS = {
    95001: (
        "WMS入库管理制度.txt",
        [
            "WMS仓储管理系统规定：仓库管理员在入库前必须核对采购订单与供应商送货单。",
            "质检员对到货商品进行质量检验，检验合格后由仓库管理员安排上架。",
            "入库商品上架时需扫描库位码，系统自动更新库存数量与库存状态。",
        ],
    ),
    95002: (
        "WMS库存盘点制度.md",
        [
            "库存盘点每月一次，仓库主管组织盘点，盘点差异需上报财务部门。",
            "盘点前需冻结库存，盘点完成后由仓库主管复核盘点结果。",
        ],
    ),
    95003: (
        "WMS出库管理制度.txt",
        [
            "出库拣货遵循先进先出原则，拣货完成后由复核员核对出库单。",
            "出库商品需要复核员复核，库存不足时暂停出库并通知仓库主管。",
        ],
    ),
}
DOC_FILENAMES = {item[0] for item in DOCS.values()}

PASSED = []
FAILED = []


def section(title):
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def check(name, condition, detail=""):
    if condition:
        PASSED.append(name)
        print(f"[PASS] {name}" + (f"  {detail}" if detail else ""))
    else:
        FAILED.append(name)
        print(f"[FAIL] {name}  {detail}")


def main():
    client = httpx.Client(base_url=BASE_URL, timeout=30.0)
    try:
        section("0) GET /health")
        health = client.get("/health").json()
        print(json.dumps(health, ensure_ascii=False))
        check("health 200/ok", health.get("status") == "ok", str(health))
        check("版本 >= 1.1（v2 高级功能）", str(health.get("version", "")).startswith("1.1"), health.get("version"))
        check("graph 后端在线", health.get("backend") in ("neo4j", "sqlite"))
        if health.get("backend") == "neo4j":
            check("neo4j=true", health.get("neo4j") is True)

        client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)

        section("1) POST /v1/ingest 3 篇文档")
        total_edges = 0
        for doc_id, (filename, texts) in DOCS.items():
            payload = {
                "kb_id": KB_ID,
                "doc_id": doc_id,
                "user_id": USER_ID,
                "filename": filename,
                "chunks": [
                    {"chunk_id": f"{doc_id}-c{i}", "index": i, "text": text}
                    for i, text in enumerate(texts)
                ],
            }
            data = client.post("/v1/ingest", headers=HEADERS, json=payload).json()
            print(f"ingest doc={doc_id} -> nodes={data.get('nodes')} edges={data.get('edges')}")
            total_edges += int(data.get("edges") or 0)
        check("3 篇文档 ingest 成功", total_edges > 0, f"edges 合计={total_edges}")

        query = "入库流程和库存盘点有什么要求"
        section("2) POST /v1/retrieve 默认 hops=1（向后兼容）")
        one = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": query, "kb_id": KB_ID, "user_id": USER_ID, "top_k": 10},
        ).json()
        print("nodes:", len(one.get("nodes", [])), "edges:", len(one.get("edges", [])),
              "matched:", json.dumps(one.get("matched"), ensure_ascii=False))
        print("context（前 200 字）:", (one.get("context") or "")[:200].replace("\n", " | "))
        print("paths:", json.dumps(one.get("paths", [])[:3], ensure_ascii=False))
        check("保留 nodes/edges/context", bool(one.get("nodes")) and bool(one.get("edges")) and bool(one.get("context")))
        check("默认 hops=1", one.get("hops") == 1)
        check("paths 非空且 <=10", 0 < len(one.get("paths", [])) <= 10, str(len(one.get("paths", []))))
        check("hops=1 路径均为 2 个实体", all(len(p["entities"]) == 2 for p in one.get("paths", [])))
        one_nodes, one_edges = len(one["nodes"]), len(one["edges"])

        section("3) POST /v1/retrieve hops=2（多跳）")
        two = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": query, "kb_id": KB_ID, "user_id": USER_ID, "top_k": 10, "hops": 2},
        ).json()
        print("nodes:", len(two.get("nodes", [])), "edges:", len(two.get("edges", [])), "hops:", two.get("hops"))
        print("paths（最多10条）:", json.dumps(two.get("paths", [])[:5], ensure_ascii=False))
        multi = [p for p in two.get("paths", []) if len(p["entities"]) >= 3]
        check("hops=2 生效", two.get("hops") == 2)
        check("2 跳节点/边 >= 1 跳", len(two.get("nodes", [])) >= one_nodes and len(two.get("edges", [])) >= one_edges)
        check("存在 3 实体多跳路径", bool(multi), json.dumps(multi[:2], ensure_ascii=False))
        check("paths 最多 10 条", len(two.get("paths", [])) <= 10, str(len(two.get("paths", []))))
        check("路径字段完整（entities/docs/weight）",
              all(set(p) >= {"entities", "docs", "weight"} and p["weight"] > 0 for p in two.get("paths", [])))
        check("路径 docs 均为已知文档",
              all(doc in DOC_FILENAMES for p in two.get("paths", []) for doc in p["docs"]))

        section("4) GET /v1/stats/{kb_id}")
        stats = client.get(f"/v1/stats/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
        print(json.dumps(stats, ensure_ascii=False))
        graph = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID, "limit": 300}, headers=HEADERS).json()
        print("graph nodes:", len(graph.get("nodes", [])), "edges:", len(graph.get("edges", [])))
        check("stats ok/kb_id", stats.get("ok") is True and stats.get("kb_id") == KB_ID)
        check("entities 与 /v1/graph 节点数一致", stats.get("entities") == len(graph.get("nodes", [])))
        check("documents=3", stats.get("documents") == 3)
        check("relations 与 /v1/graph 去重边数一致", stats.get("relations") == len(graph.get("edges", [])),
              f"{stats.get('relations')} vs {len(graph.get('edges', []))}")
        check("relations <= ingest 原始边数合计", 0 < int(stats.get("relations") or 0) <= total_edges,
              f"{stats.get('relations')} <= {total_edges}")
        other = client.get(f"/v1/stats/{KB_ID}", params={"user_id": OTHER_USER_ID}, headers=HEADERS).json()
        print("用户隔离 stats user=38:", json.dumps(other, ensure_ascii=False))
        check("user_id 隔离（他人 0）",
              other.get("entities") == 0 and other.get("documents") == 0 and other.get("relations") == 0)

        section("5) 参数校验")
        bad = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={"query": "库存", "kb_id": KB_ID, "user_id": USER_ID, "hops": 3},
        )
        print("hops=3 ->", bad.status_code, bad.text)
        check("hops=3 返回 400", bad.status_code == 400 and bad.json().get("code") == "BAD_REQUEST")

        section("6) 清理并确认统计归零")
        deleted = client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS).json()
        print("DELETE /v1/kb:", json.dumps(deleted, ensure_ascii=False))
        after = client.get(f"/v1/stats/{KB_ID}", headers=HEADERS).json()
        print("删除后 stats:", json.dumps(after, ensure_ascii=False))
        empty = client.get(f"/v1/graph/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
        check("删除后统计归零", after.get("entities") == 0 and after.get("documents") == 0 and after.get("relations") == 0)
        check("删除后图查询为空", empty.get("nodes") == [] and empty.get("edges") == [])
    except Exception as exc:  # noqa: BLE001 - 冒烟脚本需要打印失败原因
        print(f"\n[ERROR] 冒烟测试异常：{type(exc).__name__}: {exc}")
        FAILED.append("exception")
    finally:
        try:
            client.delete(f"/v1/kb/{KB_ID}", headers=HEADERS)
        except Exception:
            pass
        client.close()

    section("高级功能冒烟测试结果")
    print(f"PASSED: {len(PASSED)}  FAILED: {len(FAILED)}")
    if FAILED:
        print("失败项：" + ", ".join(FAILED))
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
