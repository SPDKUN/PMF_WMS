"""验证 LLM provider 的 http(local_http) 接入与失败回退（无需真实 llm-service）。

- 用本地 mock HTTP 服务模拟 Lead 部署的 llm-service（POST /v1/generate -> {"text": ...}）；
- 验证 HTTP 请求体格式（messages/max_tokens/temperature）与 provider=local_http；
- 验证 llm-service 不可用时自动回退 extractive；
- 验证无检索结果时明确回答“知识库中未找到”。

用法（在 rag-service 目录）：
    .venv\\Scripts\\python.exe tests\\test_llm_http.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# 必须在 import app.* 之前设置环境变量（config 在 import 时读取）
os.environ["LLM_SERVICE_URL"] = "http://127.0.0.1:8014"
os.environ["LLM_PROVIDER"] = "http"
os.environ["RAG_DATA_DIR"] = str(BASE_DIR / "tests" / "_tmp" / "llm_http_data")
sys.path.insert(0, str(BASE_DIR))

from app import llm  # noqa: E402
from app.config import settings  # noqa: E402

MOCK_PORT = 8014
CLOSED_PORT = 8015
_seen_requests = []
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


class MockLLMHandler(BaseHTTPRequestHandler):
    response_text = "[mock-llm] 冷藏库温度应保持在 2 至 8 摄氏度 [1]"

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
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "loaded": True, "model": "mock-qwen2.5-0.5b-instruct"})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if self.path != "/v1/generate":
            self._send_json(404, {"error": "not found"})
            return
        try:
            payload = json.loads(body.decode("utf-8"))
        except ValueError:
            payload = {}
        payload["_token"] = self.headers.get("X-Internal-Token", "")
        _seen_requests.append(payload)
        self._send_json(200, {"text": type(self).response_text})

    def do_POST_guard(self):  # pragma: no cover
        pass


def start_mock_server() -> HTTPServer:
    server = HTTPServer(("127.0.0.1", MOCK_PORT), MockLLMHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> int:
    print("=" * 72)
    print("测试 1/4：mock llm-service 可用时 provider=local_http")
    print("=" * 72)
    server = start_mock_server()
    try:
        settings.llm_provider = "http"
        settings.llm_service_url = f"http://127.0.0.1:{MOCK_PORT}"
        llm.ping_llm_service(force=True)
        check("resolve_provider()==local_http", llm.resolve_provider() == "local_http", llm.resolve_provider())

        results = [
            {
                "chunk_id": "1-c0",
                "doc_id": 1,
                "filename": "wms_temperature.pdf",
                "index": 0,
                "text": "冷藏库温度 2 至 8 摄氏度，温度超出范围 30 分钟内未恢复的启动应急预案。",
                "score": 0.9,
            },
            {
                "chunk_id": "1-c1",
                "doc_id": 1,
                "filename": "wms_temperature.pdf",
                "index": 1,
                "text": "冷冻库温度零下 18 摄氏度以下，温度波动不超过正负 2 摄氏度。",
                "score": 0.5,
            },
        ]
        output = llm.generate_rag_answer(
            question="冷藏库温度范围是多少",
            results=results,
            history=[{"role": "user", "content": "你好"}, {"role": "assistant", "content": "你好"}],
            graph_context="冷库 与 温度超标 共现",
            mode="graph",
        )
        check("generate_rag_answer provider=local_http", output["provider"] == "local_http", output["provider"])
        check("answer 来自 mock llm-service", "[mock-llm]" in output["answer"], output["answer"][:120])
        check("citations 与 contexts 对齐", len(output["citations"]) == len(output["contexts"]) == 2, str(len(output["citations"])))
        check("HTTP 请求已发出", len(_seen_requests) == 1, str(len(_seen_requests)))
        if _seen_requests:
            payload = _seen_requests[0]
            check("请求体含 messages", isinstance(payload.get("messages"), list) and len(payload["messages"]) == 2)
            check("system prompt 正确", payload["messages"][0]["role"] == "system")
            user_content = payload["messages"][1]["content"]
            check("user prompt 含知识库资料与引用编号", "【知识库资料】" in user_content and "[1]" in user_content, user_content[:120])
            check("user prompt 含图谱信息", "【知识图谱关联信息】" in user_content)
            check("user prompt 含最近对话", "【最近对话】" in user_content)
            check("max_tokens/temperature 透传", payload.get("max_tokens") == settings.llm_max_tokens and abs(float(payload.get("temperature", -1)) - settings.llm_temperature) < 1e-9, str({k: payload.get(k) for k in ("max_tokens", "temperature")}))
            check("X-Internal-Token 透传", payload.get("_token") == settings.llm_service_token, str(payload.get("_token")))
    finally:
        # mock 服务保持运行到测试结束，供 1.5 场景复用（端口 8014）
        pass

    print()
    print("=" * 72)
    print("测试 1.5/4：高置信命中但模型回答“未找到”/退化时，抽取式兜底（Lead 联调 bug 修复）")
    print("=" * 72)
    llm.ping_llm_service(force=True)
    high_conf_results = [
        {
            "chunk_id": "9-c0",
            "doc_id": 9,
            "filename": "_temp制度.md",
            "index": 0,
            "text": "冷库应急温度上限为 -22℃。超过该温度立即启动应急预案。",
            "score": 0.9,
        }
    ]
    MockLLMHandler.response_text = "知识库中未找到相关资料。"
    output = llm.generate_rag_answer(question="冷库应急温度上限是多少？", results=high_conf_results)
    check("高置信+模型说未找到 -> provider 仍 local_http", output["provider"] == "local_http", output["provider"])
    check("高置信+模型说未找到 -> 抽取式兜底给出 -22", "-22" in output["answer"], output["answer"][:160])

    MockLLMHandler.response_text = "[1][2]"
    output = llm.generate_rag_answer(question="冷库应急温度上限是多少？", results=high_conf_results)
    check("退化回答([1][2]) -> 抽取式兜底", "根据知识库资料" in output["answer"] and "-22" in output["answer"], output["answer"][:160])
    check("退化回答兜底后 provider 仍 local_http", output["provider"] == "local_http", output["provider"])

    MockLLMHandler.response_text = "知识库中未找到相关资料。"
    low_conf_results = [dict(high_conf_results[0], score=0.3)]
    output = llm.generate_rag_answer(question="冷库应急温度上限是多少？", results=low_conf_results)
    check("低置信(0.3)时保留模型原回答（不触发兜底）", "未找到" in output["answer"] and output["provider"] == "local_http", output["answer"][:120])
    MockLLMHandler.response_text = "[mock-llm] 冷藏库温度应保持在 2 至 8 摄氏度 [1]"

    print()
    print("=" * 72)
    print("测试 2/4：llm-service 不可用时回退 extractive")
    print("=" * 72)
    settings.llm_provider = "http"
    settings.llm_service_url = f"http://127.0.0.1:{CLOSED_PORT}"
    llm.ping_llm_service(force=True)
    check("resolve_provider()==extractive", llm.resolve_provider() == "extractive", llm.resolve_provider())
    output = llm.generate_rag_answer(question="冷藏库温度范围是多少", results=results)
    check("provider 回退 extractive", output["provider"] == "extractive", output["provider"])
    check("extractive 回答引用原文", "根据知识库资料" in output["answer"] and "[1]" in output["answer"], output["answer"][:160])
    check("extractive 只返回相关块", len(output["citations"]) <= 2, str(len(output["citations"])))

    print()
    print("=" * 72)
    print("测试 3/4：DeepSeek 未配置/不可用时回退")
    print("=" * 72)
    settings.llm_provider = "deepseek"
    settings.deepseek_api_key = ""
    check("无 DEEPSEEK_API_KEY 时 resolve_provider()==extractive", llm.resolve_provider() == "extractive", llm.resolve_provider())

    settings.deepseek_api_key = "sk-test-invalid"
    settings.deepseek_base_url = f"http://127.0.0.1:{CLOSED_PORT}/v1"
    output = llm.generate_rag_answer(question="冷藏库温度范围是多少", results=results)
    check("DeepSeek 调用失败回退 extractive", output["provider"] == "extractive", output["provider"])
    settings.deepseek_api_key = ""

    print()
    print("=" * 72)
    print("测试 4/4：无检索结果")
    print("=" * 72)
    settings.llm_provider = "extractive"
    output = llm.generate_rag_answer(question="公司年会在哪里举办", results=[])
    check("provider=extractive", output["provider"] == "extractive")
    check("回答明确说未找到", "未找到" in output["answer"], output["answer"])
    check("citations/contexts 为空", output["citations"] == [] and output["contexts"] == [])

    server.shutdown()
    server.server_close()

    print()
    print("=" * 72)
    print(f"结果：PASS={_passed} FAIL={_failed}")
    print("=" * 72)
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
