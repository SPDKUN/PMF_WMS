"""契约 v2 样例核对脚本（只读）：/v1/stats 与 /v1/graph 一致性 + hops=2 多跳检索。

默认核对团队 E2E 的 KB 12（7 文档 / 144 实体 / 554 去重关系，即契约 v2 样例数字），
可用环境变量 GRAPH_CHECK_KB_ID / GRAPH_CHECK_USER_ID 指定其他 KB；不会修改任何数据。

用法：
    .venv\Scripts\python.exe tests\check_contract_stats.py
"""
import json
import os
import sys

import httpx

BASE_URL = os.getenv("GRAPH_BASE_URL", "http://127.0.0.1:8003").rstrip("/")
TOKEN = os.getenv("GRAPH_INTERNAL_TOKEN", "dev-graph-token")
HEADERS = {"X-Internal-Token": TOKEN}
KB_ID = int(os.getenv("GRAPH_CHECK_KB_ID", "12"))
USER_ID = int(os.getenv("GRAPH_CHECK_USER_ID", "37"))

EXPECTED_CONTRACT = {"entities": 144, "documents": 7, "relations": 554}


def main() -> int:
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        stats = client.get(f"/v1/stats/{KB_ID}", params={"user_id": USER_ID}, headers=HEADERS).json()
        print(f"GET /v1/stats/{KB_ID}?user_id={USER_ID} ->", json.dumps(stats, ensure_ascii=False))

        graph = client.get(
            f"/v1/graph/{KB_ID}", params={"user_id": USER_ID, "limit": 300}, headers=HEADERS
        ).json()
        print(f"GET /v1/graph/{KB_ID} -> nodes:", len(graph["nodes"]), "edges:", len(graph["edges"]))

        retrieve = client.post(
            "/v1/retrieve",
            headers=HEADERS,
            json={
                "query": "入库管理制度的主要要求",
                "kb_id": KB_ID,
                "user_id": USER_ID,
                "top_k": 10,
                "hops": 2,
            },
        ).json()
        print(
            "POST /v1/retrieve hops=2 -> matched:", retrieve.get("matched"),
            "| nodes:", len(retrieve.get("nodes", [])),
            "edges:", len(retrieve.get("edges", [])),
            "paths:", len(retrieve.get("paths", [])),
        )
        print("paths sample:", json.dumps(retrieve.get("paths", [])[:3], ensure_ascii=False))

        consistent = (
            stats.get("ok") is True
            and stats.get("entities") == len(graph.get("nodes", []))
            and stats.get("relations") == len(graph.get("edges", []))
            and stats.get("documents") > 0
            and len(retrieve.get("paths", [])) > 0
        )
        print("stats 与 graph 一致性 + 多跳检索:", "PASS" if consistent else "FAIL")

        if KB_ID == 12:
            number_ok = all(stats.get(key) == value for key, value in EXPECTED_CONTRACT.items())
            print("契约样例 144/7/554 核对:", "PASS" if number_ok else "FAIL")
            print("预期 144/7/554 实际:", stats.get("entities"), stats.get("documents"), stats.get("relations"))
            consistent = consistent and number_ok

        return 0 if consistent else 1


if __name__ == "__main__":
    sys.exit(main())
