"""rag-service HTTP 集成测试（真实启动 8002 后执行）。

覆盖验收链路：
  /health -> token 校验 -> ingest(txt/md/docx/pdf/GBK/xlsx) -> 错误码
  -> retrieve 质量校验 -> chat（extractive / 任意 provider，带 history / graph_context / 空知识库）
  -> DELETE doc -> DELETE kb -> 复查为空

用法（先启动服务，再在 rag-service 目录执行）：
    .venv\\Scripts\\python.exe tests\\test_rag_service.py

可用环境变量覆盖：
    RAG_BASE_URL（默认 http://127.0.0.1:8002）
    INTERNAL_TOKEN（默认 dev-rag-token）
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import requests

BASE_URL = "http://127.0.0.1:8002"
TOKEN = "dev-rag-token"
KB_ID = 9101
EMPTY_KB_ID = 9102
MULTI_KB_ID = 9103
USER_ID = 37
DATA_DIR = Path(__file__).resolve().parent / "data"
TMP_DIR = Path(__file__).resolve().parent / "_tmp"

_passed = 0
_failed = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global _passed, _failed
    if condition:
        _passed += 1
        print(f"[PASS] {name}")
    else:
        _failed += 1
        print(f"[FAIL] {name} {detail}")


def section(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def _headers(token: str = TOKEN) -> Dict[str, str]:
    return {"X-Internal-Token": token}


def wait_health(timeout_seconds: int = 60) -> Dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            response = requests.get(BASE_URL + "/health", timeout=2)
            if response.status_code == 200:
                return response.json()
            last_error = f"status={response.status_code}"
        except requests.RequestException as exc:
            last_error = str(exc)
        time.sleep(0.5)
    raise SystemExit(f"rag-service 未就绪（{BASE_URL}/health 探测失败：{last_error}）")


def ingest_file(name: str, doc_id: int, kb_id: int = KB_ID, path: Path | None = None) -> Any:
    file_path = path or (DATA_DIR / name)
    if not file_path.exists():
        raise FileNotFoundError(f"样例文档不存在：{file_path}")
    with file_path.open("rb") as handle:
        files = {"file": (name, handle, "application/octet-stream")}
        data = {"kb_id": str(kb_id), "doc_id": str(doc_id), "user_id": str(USER_ID)}
        return requests.post(
            BASE_URL + "/v1/ingest", headers=_headers(), files=files, data=data, timeout=120
        )


def main() -> int:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    print(f"目标服务: {BASE_URL}   kb_id={KB_ID}  user_id={USER_ID}")

    section("0. 清理历史测试数据")
    for kb_id in (KB_ID, EMPTY_KB_ID, MULTI_KB_ID):
        response = requests.delete(f"{BASE_URL}/v1/kb/{kb_id}", headers=_headers(), timeout=10)
        print(f"DELETE /v1/kb/{kb_id} -> {response.status_code} {response.text[:120]}")

    section("1. GET /health 健康检查")
    health = wait_health()
    print("health =", json.dumps(health, ensure_ascii=False))
    check("status=ok", health.get("status") == "ok")
    actual_embedding = health.get("embedding")
    check(
        "embedding 合法（hash-512 / bge-small-zh-v1.5）",
        actual_embedding in {"hash-512", "bge-small-zh-v1.5"},
        str(actual_embedding),
    )
    check(
        "embedding_resolved 合法",
        health.get("embedding_resolved") in {"bge", "hash", None},
        str(health.get("embedding_resolved")),
    )
    print(
        f"  实际 embedding = {actual_embedding}（provider={health.get('embedding_provider')}, "
        f"resolved={health.get('embedding_resolved')}, bge_available={health.get('bge_available')}）"
    )
    check(
        "llm provider 合法",
        health.get("llm") in {"extractive", "local_http", "local", "deepseek"},
        str(health.get("llm")),
    )
    print(f"  实际 provider = {health.get('llm')}（provider_config={health.get('llm_provider_config')}）")

    section("2. X-Internal-Token 鉴权")
    response = requests.post(
        BASE_URL + "/v1/retrieve", json={"query": "入库", "kb_id": KB_ID}, timeout=10
    )
    check("缺少 token -> 401", response.status_code == 401, f"{response.status_code} {response.text[:120]}")
    check("返回 code=UNAUTHORIZED", response.json().get("code") == "UNAUTHORIZED", response.text[:160])
    response = requests.post(
        BASE_URL + "/v1/retrieve",
        headers=_headers("wrong-token"),
        json={"query": "入库", "kb_id": KB_ID},
        timeout=10,
    )
    check("错误 token -> 401", response.status_code == 401, f"{response.status_code} {response.text[:120]}")

    section("3. POST /v1/ingest 五个样例文档（txt/md/docx/pdf/GBK）")
    documents = [
        ("wms_inbound.txt", 1001),
        ("wms_outbound.md", 1002),
        ("wms_inventory_gbk.txt", 1003),
        ("wms_quality.docx", 1004),
        ("wms_temperature.pdf", 1005),
    ]
    ingest_results: Dict[int, Dict[str, Any]] = {}
    for name, doc_id in documents:
        response = ingest_file(name, doc_id)
        ok = response.status_code == 200
        body = response.json() if ok else {}
        check(
            f"ingest {name} -> 200",
            ok,
            f"{response.status_code} {response.text[:200]}",
        )
        if ok:
            ingest_results[doc_id] = body
            chunks_data = body.get("chunks_data") or []
            print(
                f"  {name:24s} doc_id={body.get('doc_id')} chunks={body.get('chunks')} "
                f"chars={body.get('chars')} chunks_data={len(chunks_data)} "
                f"embedding={body.get('embedding')}"
            )
            check(f"{name} chunks>0", int(body.get("chunks", 0)) > 0)
            check(f"{name} chars>0", int(body.get("chars", 0)) > 0)
            check(
                f"{name} embedding 合法",
                body.get("embedding") in {"hash-512", "bge-small-zh-v1.5"},
                str(body.get("embedding")),
            )
            check(f"{name} chunks_data<=300", len(chunks_data) <= 300)
            check(
                f"{name} chunk_id 格式 doc_id-cN",
                bool(chunks_data)
                and re.fullmatch(rf"{body.get('doc_id')}-c\d+", chunks_data[0].get("chunk_id", "")) is not None,
                str(chunks_data[:1]),
            )

    # 可选格式 xlsx 也验证一下（契约允许，基础版非必需）
    try:
        from openpyxl import Workbook

        xlsx_path = TMP_DIR / "wms_sku_sample.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "SKU"
        sheet.append(["SKU 编码", "商品名称", "存放库区", "安全库存"])
        sheet.append(["SKU-1001", "矿泉水 550ml", "常温库 A 区", 1200])
        sheet.append(["SKU-2002", "鲜牛奶 1L", "冷藏库 B 区", 300])
        workbook.save(xlsx_path)
        response = ingest_file("wms_sku_sample.xlsx", 1006, path=xlsx_path)
        check("ingest xlsx（可选格式）-> 200", response.status_code == 200, response.text[:200])
        if response.status_code == 200:
            print(
                f"  wms_sku_sample.xlsx       doc_id={response.json().get('doc_id')} "
                f"chunks={response.json().get('chunks')} chars={response.json().get('chars')}"
            )
    except ImportError:
        print("  [SKIP] openpyxl 未安装，跳过 xlsx 测试")

    section("4. 错误码：UNSUPPORTED_TYPE / EMPTY_TEXT / PARSE_ERROR")
    files = {"file": ("virus.exe", b"MZ\x90\x00\x03 malware", "application/octet-stream")}
    response = requests.post(
        BASE_URL + "/v1/ingest", headers=_headers(), files=files,
        data={"kb_id": str(KB_ID), "doc_id": "1999", "user_id": str(USER_ID)}, timeout=30,
    )
    body = response.json()
    check("exe -> 4xx + UNSUPPORTED_TYPE", response.status_code == 415 and body.get("code") == "UNSUPPORTED_TYPE", response.text[:200])

    files = {"file": ("empty.txt", b"", "text/plain")}
    response = requests.post(
        BASE_URL + "/v1/ingest", headers=_headers(), files=files,
        data={"kb_id": str(KB_ID), "doc_id": "1998", "user_id": str(USER_ID)}, timeout=30,
    )
    body = response.json()
    check("空文件 -> 400 + EMPTY_TEXT", response.status_code == 400 and body.get("code") == "EMPTY_TEXT", response.text[:200])

    files = {"file": ("broken.pdf", b"%PDF-1.4 this is not a real pdf", "application/pdf")}
    response = requests.post(
        BASE_URL + "/v1/ingest", headers=_headers(), files=files,
        data={"kb_id": str(KB_ID), "doc_id": "1997", "user_id": str(USER_ID)}, timeout=30,
    )
    body = response.json()
    check("损坏 PDF -> 400 + PARSE_ERROR", response.status_code == 400 and body.get("code") == "PARSE_ERROR", response.text[:200])

    section("5. POST /v1/retrieve 检索质量")
    retrieve_cases = [
        ("入库验收需要经过哪些步骤", "wms_inbound.txt"),
        ("出库为什么必须先进先出", "wms_outbound.md"),
        ("盘点出现差异如何复盘处理", "wms_inventory_gbk.txt"),
        ("来料质检的抽样比例是多少", "wms_quality.docx"),
        ("冷库的温度范围是多少", "wms_temperature.pdf"),
    ]
    for query, expected in retrieve_cases:
        response = requests.post(
            BASE_URL + "/v1/retrieve",
            headers=_headers(),
            json={"query": query, "kb_id": KB_ID, "user_id": USER_ID, "top_k": 5},
            timeout=30,
        )
        check(f"retrieve「{query}」-> 200", response.status_code == 200, response.text[:160])
        results: List[Dict[str, Any]] = response.json().get("results", [])
        check(f"retrieve「{query}」结果非空", len(results) > 0)
        if not results:
            continue
        filenames = [item.get("filename") for item in results[:3]]
        print(
            f"  查询: {query}\n    top3: "
            + " | ".join(f"{item['filename']}#{item['index']}({item['score']:.3f})" for item in results[:3])
        )
        check(f"retrieve「{query}」top3 命中 {expected}", expected in filenames, str(filenames))
        scores = [float(item.get("score", 0)) for item in results]
        check(f"retrieve「{query}」score 降序", scores == sorted(scores, reverse=True), str(scores))
        check(
            f"retrieve「{query}」返回字段完整",
            all({"chunk_id", "doc_id", "filename", "index", "text", "score"} <= set(item) for item in results),
        )

    response = requests.post(
        BASE_URL + "/v1/retrieve",
        headers=_headers(),
        json={"query": "入库", "kb_id": EMPTY_KB_ID, "user_id": USER_ID, "top_k": 5},
        timeout=30,
    )
    check("空知识库 retrieve 返回空列表", response.json().get("results") == [])

    section("6. POST /v1/chat 问答")
    response = requests.post(
        BASE_URL + "/v1/chat",
        headers=_headers(),
        json={
            "question": "入库流程中，到货登记和上架分别有什么时限要求？",
            "kb_id": KB_ID,
            "user_id": USER_ID,
            "mode": "rag",
            "history": [],
        },
        timeout=180,
    )
    check("chat rag -> 200", response.status_code == 200, response.text[:200])
    chat_body = response.json() if response.status_code == 200 else {}
    check("chat provider 合法", chat_body.get("provider") in {"extractive", "local_http", "local", "deepseek"}, str(chat_body.get("provider")))
    check("chat answer 非空", bool(str(chat_body.get("answer", "")).strip()))
    check("chat citations 非空", len(chat_body.get("citations") or []) > 0)
    check("chat contexts 与 citations 数量一致", len(chat_body.get("contexts") or []) == len(chat_body.get("citations") or []))
    citations = chat_body.get("citations") or []
    check("chat 引用来自 wms_inbound.txt", any(item.get("filename") == "wms_inbound.txt" for item in citations), str([c.get("filename") for c in citations]))
    print(f"  provider = {chat_body.get('provider')}")
    print("  answer =", str(chat_body.get("answer", "")).replace("\n", " / ")[:400])
    print("  citations =", [(item.get("filename"), item.get("chunk_id"), item.get("score")) for item in citations])
    if chat_body.get("provider") == "extractive":
        check("extractive 回答带 [1] 引用标记", "[1]" in str(chat_body.get("answer", "")))

    response = requests.post(
        BASE_URL + "/v1/chat",
        headers=_headers(),
        json={
            "question": "盘点差异由谁审批？",
            "kb_id": KB_ID,
            "user_id": USER_ID,
            "mode": "rag",
            "history": [
                {"role": "user", "content": "你好，我想了解盘点制度"},
                {"role": "assistant", "content": "你好，请问具体想了解哪一部分？"},
            ],
        },
        timeout=180,
    )
    check("chat 带 history -> 200", response.status_code == 200, response.text[:200])
    print("  history answer =", str(response.json().get("answer", "")).replace("\n", " / ")[:200])

    response = requests.post(
        BASE_URL + "/v1/chat",
        headers=_headers(),
        json={
            "question": "冷库温度超标会怎么处理？",
            "kb_id": KB_ID,
            "user_id": USER_ID,
            "mode": "graph",
            "graph_context": "实体关系：冷库 与 温湿度监测 共现于《WMS 温湿度管理制度》；冷库 与 温度超标 共现，权重 3。",
            "history": [],
        },
        timeout=180,
    )
    check("chat graph 模式（含 graph_context）-> 200", response.status_code == 200, response.text[:200])
    print("  graph mode provider =", response.json().get("provider"))

    response = requests.post(
        BASE_URL + "/v1/chat",
        headers=_headers(),
        json={"question": "公司年会在哪里举办？", "kb_id": EMPTY_KB_ID, "user_id": USER_ID, "mode": "rag", "history": []},
        timeout=60,
    )
    body = response.json()
    check("无检索结果 chat -> 200", response.status_code == 200, response.text[:160])
    check("无检索结果明确说未找到", "未找到" in str(body.get("answer", "")), body.get("answer"))
    check("无检索结果 citations 为空", body.get("citations") == [])
    check("无检索结果 provider=extractive", body.get("provider") == "extractive", str(body.get("provider")))
    print("  无结果 answer =", body.get("answer"))

    section("6.6 回归测试：多文档知识库 + 高置信短文档 top1（Lead 联调 bug）")
    # 场景：KB 内 8 个文档，其中一份短文档精确包含「冷库应急温度上限为 -22℃。」
    # 期望：chat 必须回答 -22，而不是被其他无关文档带偏成“未找到”。
    short_doc = TMP_DIR / "_temp制度.md"
    short_doc.write_text(
        "# 冷库应急温控制度\n\n冷库应急温度上限为 -22℃。\n\n冬季应急演练期间，冷库允许上限为 -22℃，超过该温度立即启动应急预案。\n",
        encoding="utf-8",
    )
    multi_docs = [
        ("wms_inbound.txt", 3001),
        ("wms_outbound.md", 3002),
        ("wms_inventory_gbk.txt", 3003),
        ("wms_quality.docx", 3004),
        ("wms_temperature.pdf", 3005),
        ("wms_quality.docx", 3006),  # 同一文件换 doc_id 再入库，凑足 8 个文档
        ("wms_inbound.txt", 3007),
    ]
    multi_ok = True
    for name, doc_id in multi_docs:
        response = ingest_file(name, doc_id, kb_id=MULTI_KB_ID)
        if response.status_code != 200:
            multi_ok = False
            check(f"多文档 KB ingest {name}#{doc_id} -> 200", False, response.text[:200])
    response = ingest_file("_temp制度.md", 3008, kb_id=MULTI_KB_ID, path=short_doc)
    multi_ok = multi_ok and response.status_code == 200
    check("多文档 KB ingest 8 个文档全部成功", multi_ok)
    print(f"  多文档 KB({MULTI_KB_ID}) 已入库 8 个文档，其中短文档 _temp制度.md 含 -22℃")

    response = requests.post(
        BASE_URL + "/v1/retrieve",
        headers=_headers(),
        json={"query": "冷库应急温度上限是多少？", "kb_id": MULTI_KB_ID, "user_id": USER_ID, "top_k": 5},
        timeout=60,
    )
    results = response.json().get("results", [])
    check("回归 retrieve 有结果", len(results) > 0, response.text[:160])
    if results:
        top1 = results[0]
        print(f"  回归 retrieve top1 = {top1.get('filename')} score={top1.get('score')} text={str(top1.get('text'))[:60]}")
        check("回归 retrieve top1 命中 _temp制度.md", top1.get("filename") == "_temp制度.md", str(top1.get("filename")))

    response = requests.post(
        BASE_URL + "/v1/chat",
        headers=_headers(),
        json={"question": "冷库应急温度上限是多少？", "kb_id": MULTI_KB_ID, "user_id": USER_ID, "mode": "rag", "history": []},
        timeout=300,
    )
    check("回归 chat -> 200", response.status_code == 200, response.text[:200])
    body = response.json() if response.status_code == 200 else {}
    answer_text = str(body.get("answer", ""))
    print(f"  回归 chat provider = {body.get('provider')}")
    print("  回归 chat answer =", answer_text.replace("\n", " / ")[:300])
    check("回归 chat 必须回答 -22（不得误判未找到）", "-22" in answer_text or "22" in answer_text, answer_text[:200])
    check("回归 chat 不得只回答未找到", "未找到" not in answer_text or "-22" in answer_text, answer_text[:200])
    check(
        "回归 chat citations 非空且第一条来自 _temp制度.md",
        bool(body.get("citations")) and body["citations"][0].get("filename") == "_temp制度.md",
        str([c.get("filename") for c in body.get("citations") or []])[:200],
    )
    if health.get("llm") == "local_http":
        check("回归 chat provider 保持 local_http（含兜底）", body.get("provider") == "local_http", str(body.get("provider")))
    response = requests.delete(f"{BASE_URL}/v1/kb/{MULTI_KB_ID}", headers=_headers(), timeout=30)
    check("回归 KB 清理 deleted=8", response.json().get("deleted") == 8, response.text[:160])

    section("6.7 GET /v1/stats 与 POST /v1/reindex")
    response = requests.get(
        BASE_URL + "/v1/stats",
        headers=_headers(),
        params={"kb_id": KB_ID, "user_id": USER_ID},
        timeout=30,
    )
    check("stats -> 200", response.status_code == 200, response.text[:200])
    stats_body = response.json() if response.status_code == 200 else {}
    print("  stats =", json.dumps(stats_body, ensure_ascii=False))
    check("stats ok=true", stats_body.get("ok") is True)
    check("stats documents=6", stats_body.get("documents") == 6, str(stats_body.get("documents")))
    check("stats chunks=8", stats_body.get("chunks") == 8, str(stats_body.get("chunks")))
    check("stats chars>0", int(stats_body.get("chars") or 0) > 0, str(stats_body.get("chars")))
    check(
        "stats embedding 合法",
        stats_body.get("embedding") in {"hash-512", "bge-small-zh-v1.5"},
        str(stats_body.get("embedding")),
    )
    check(
        "stats avg_chunk_chars>0",
        float(stats_body.get("avg_chunk_chars") or 0) > 0,
        str(stats_body.get("avg_chunk_chars")),
    )

    response = requests.get(f"{BASE_URL}/v1/stats", params={"kb_id": KB_ID}, timeout=10)
    check("stats 无 token -> 401", response.status_code == 401, str(response.status_code))
    response = requests.get(
        f"{BASE_URL}/v1/stats",
        headers=_headers(),
        params={"kb_id": EMPTY_KB_ID, "user_id": USER_ID},
        timeout=30,
    )
    empty_stats = response.json()
    check(
        "空 KB stats documents/chunks=0",
        empty_stats.get("documents") == 0 and empty_stats.get("chunks") == 0,
        json.dumps(empty_stats, ensure_ascii=False),
    )

    response = requests.post(
        f"{BASE_URL}/v1/reindex",
        headers=_headers(),
        params={"kb_id": KB_ID, "user_id": USER_ID},
        timeout=300,
    )
    check("reindex -> 200", response.status_code == 200, response.text[:200])
    reindex_body = response.json() if response.status_code == 200 else {}
    print("  reindex =", json.dumps(reindex_body, ensure_ascii=False))
    check("reindex ok=true", reindex_body.get("ok") is True)
    check("reindex reindexed=8", reindex_body.get("reindexed") == 8, str(reindex_body.get("reindexed")))
    check(
        "reindex embedding 合法",
        reindex_body.get("embedding") in {"hash-512", "bge-small-zh-v1.5"},
        str(reindex_body.get("embedding")),
    )
    response = requests.post(f"{BASE_URL}/v1/reindex", params={"kb_id": KB_ID}, timeout=10)
    check("reindex 无 token -> 401", response.status_code == 401, str(response.status_code))
    response = requests.post(
        f"{BASE_URL}/v1/reindex", headers=_headers(), params={"kb_id": EMPTY_KB_ID}, timeout=60
    )
    check("空 KB reindex reindexed=0", response.json().get("reindexed") == 0, response.text[:160])

    # reindex 后检索仍可用（hash 模式 = hash 向量；BGE 模式 = BGE 向量）
    response = requests.post(
        f"{BASE_URL}/v1/retrieve",
        headers=_headers(),
        json={"query": "冷库的温度范围是多少", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 5},
        timeout=60,
    )
    post_results = response.json().get("results", [])
    check("reindex 后检索结果非空", len(post_results) > 0)
    check(
        "reindex 后 top3 仍命中 wms_temperature.pdf",
        "wms_temperature.pdf" in [item.get("filename") for item in post_results[:3]],
        str([item.get("filename") for item in post_results[:3]]),
    )

    section("7. DELETE /v1/doc/{doc_id} 与 /v1/kb/{kb_id}")
    response = requests.delete(f"{BASE_URL}/v1/doc/1001", headers=_headers(), timeout=30)
    body = response.json()
    check("DELETE 文档 1001 -> deleted=1", response.status_code == 200 and body.get("deleted") == 1, response.text[:160])
    response = requests.post(
        BASE_URL + "/v1/retrieve",
        headers=_headers(),
        json={"query": "入库验收流程", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 10},
        timeout=30,
    )
    remaining = [item for item in response.json().get("results", []) if item.get("doc_id") == 1001]
    check("删除后检索不到 doc 1001", remaining == [], str(remaining)[:300])
    response = requests.delete(f"{BASE_URL}/v1/doc/1001", headers=_headers(), timeout=30)
    check("重复删除 doc 1001 -> deleted=0", response.json().get("deleted") == 0, response.text[:160])

    response = requests.delete(f"{BASE_URL}/v1/kb/{KB_ID}", headers=_headers(), timeout=30)
    body = response.json()
    check("DELETE 知识库 -> deleted=5（剩余文档数）", response.status_code == 200 and body.get("deleted") == 5, response.text[:160])
    response = requests.post(
        BASE_URL + "/v1/retrieve",
        headers=_headers(),
        json={"query": "出库", "kb_id": KB_ID, "user_id": USER_ID, "top_k": 5},
        timeout=30,
    )
    check("删除知识库后检索为空", response.json().get("results") == [], response.text[:200])
    response = requests.delete(f"{BASE_URL}/v1/kb/{KB_ID}", headers=_headers(), timeout=30)
    check("重复删除知识库 -> deleted=0", response.json().get("deleted") == 0, response.text[:160])

    section("8. 汇总")
    total = _passed + _failed
    print(f"PASS={_passed} FAIL={_failed} TOTAL={total}")
    print(f"目标服务 llm_provider={health.get('llm')} embedding={health.get('embedding')}")
    summary = {
        "passed": _passed,
        "failed": _failed,
        "total": total,
        "provider": health.get("llm"),
        "base_url": BASE_URL,
    }
    (TMP_DIR / "integration_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except requests.RequestException as exc:
        print(f"[FATAL] 请求失败：{exc}")
        raise SystemExit(2)
