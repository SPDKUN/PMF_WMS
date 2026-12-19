"""大模型接入层。

provider 设计（可用 LLM_PROVIDER 环境变量强制指定，默认 auto）：
- local_http / http: 调用 Lead 部署的 llm-service（默认 http://127.0.0.1:8004）
  POST /v1/generate {"messages": [...], "max_tokens": 512, "temperature": 0.2} -> {"text": "..."}
- deepseek: 配置 DEEPSEEK_API_KEY 后调用 DeepSeek 云端 /chat/completions
- local: 预留的本地 transformers 直连模式（默认不安装 torch/transformers，不会触发）
- extractive: 无模型时的抽取式回退，直接从 top chunks 摘录原文并带 [1][2] 引用

任何远程/本地模型调用失败都会回退到 extractive，保证 /v1/chat 始终有可用回答。
"""

from __future__ import annotations

import importlib.util
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import settings
from .embedder import tokenize

logger = logging.getLogger("rag.llm")

NOT_FOUND_ANSWER = "知识库中未找到相关资料，请先上传相关文档或换一个更具体的问法。"

SYSTEM_PROMPT = (
    "你是 PMF 仓储管理系统（WMS）的知识库问答助手。"
    "你只能依据用户消息中【知识库资料】的内容回答问题，不得编造资料之外的事实、数字或流程。"
    "如果资料不足以回答，请明确说明“知识库中未找到相关资料”。"
    "回答使用简体中文，简洁分点；引用资料时在句末用 [1][2] 这样的编号标注。"
)

# llm-service 探测结果缓存
_probe_lock = threading.Lock()
_probe_cache: Dict[str, Any] = {"url": "", "checked_at": 0.0, "ok": False}
_PROBE_TTL_SECONDS = 10.0


# ---------------------------------------------------------------------------
# provider 探测
# ---------------------------------------------------------------------------
def _requests():
    try:
        import requests
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("缺少 requests 依赖，无法调用远程大模型") from exc
    return requests


def ping_llm_service(force: bool = False) -> bool:
    """短超时探测 llm-service 是否可用（结果缓存 10 秒，避免每次请求都探测）。

    /health 返回 {"status": "ok", "loaded": true} 且模型已加载才算可用；
    模型加载中（loaded=false）时回退 extractive，避免请求卡住。
    """
    url = settings.llm_service_url
    now = time.time()
    with _probe_lock:
        if (
            not force
            and _probe_cache["url"] == url
            and now - float(_probe_cache["checked_at"]) < _PROBE_TTL_SECONDS
        ):
            return bool(_probe_cache["ok"])
    ok = False
    try:
        response = _requests().get(
            url + "/health",
            headers={"X-Internal-Token": settings.llm_service_token},
            timeout=float(settings.llm_ping_timeout),
        )
        if response.status_code == 200:
            try:
                data = response.json()
            except ValueError:
                data = {}
            if isinstance(data, dict):
                status_ok = str(data.get("status", "ok")) == "ok"
                loaded = data.get("loaded", True)
                ok = bool(status_ok and loaded)
            else:
                ok = True
    except Exception as exc:
        logger.debug("llm-service 探测失败: %s", exc)
        ok = False
    with _probe_lock:
        _probe_cache.update(url=url, checked_at=time.time(), ok=ok)
    return ok


def local_model_available() -> bool:
    """检查 RAG_MODEL_DIR 下是否有可加载的本地模型（默认不装 torch/transformers，故为 False）。"""
    model_dir = Path(settings.rag_model_dir) if settings.rag_model_dir else None
    if not model_dir or not model_dir.is_dir():
        return False
    has_weights = any(model_dir.glob("*.safetensors")) or any(model_dir.glob("*.bin"))
    if not has_weights:
        return False
    has_transformers = importlib.util.find_spec("transformers") is not None
    has_torch = importlib.util.find_spec("torch") is not None
    return bool(has_transformers and has_torch)


def resolve_provider() -> str:
    """根据配置与可用性解析实际 provider（用于 /health 与 /v1/chat 展示）。"""
    configured = (settings.llm_provider or "auto").strip().lower()
    if configured in {"http", "http_llm", "local_http", "llm", "llm_service"}:
        if ping_llm_service():
            return "local_http"
        return "deepseek" if settings.deepseek_api_key else "extractive"
    if configured == "deepseek":
        return "deepseek" if settings.deepseek_api_key else "extractive"
    if configured == "local":
        return "local" if local_model_available() else "extractive"
    if configured == "extractive":
        return "extractive"
    # auto：llm-service > DeepSeek > 本地模型 > 抽取式
    if ping_llm_service():
        return "local_http"
    if settings.deepseek_api_key:
        return "deepseek"
    if local_model_available():
        return "local"
    return "extractive"


def provider_status() -> Dict[str, Any]:
    resolved = resolve_provider()
    if resolved == "deepseek":
        model = settings.deepseek_model
    elif resolved in {"local_http", "local"}:
        model = "Qwen2.5-0.5B-Instruct"
    else:
        model = "extractive"
    return {
        "configured": settings.llm_provider,
        "resolved": resolved,
        "model": model,
        "llm_service_url": settings.llm_service_url,
        "llm_service_online": ping_llm_service(),
        "deepseek_configured": bool(settings.deepseek_api_key),
        "local_model_dir": settings.rag_model_dir,
        "local_model_available": local_model_available(),
    }


# ---------------------------------------------------------------------------
# prompt 组装
# ---------------------------------------------------------------------------
def _trim(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def _clean_history(history: Optional[Sequence[Any]]) -> List[Dict[str, str]]:
    """只保留最近 N 轮对话（默认 6 轮 = 最多 12 条消息）。"""
    if not history:
        return []
    messages: List[Dict[str, str]] = []
    for item in history:
        if isinstance(item, dict):
            role = str(item.get("role", "")).strip().lower()
            content = item.get("content", "")
        else:  # 兼容 pydantic 对象
            role = str(getattr(item, "role", "")).strip().lower()
            content = getattr(item, "content", "")
        if role not in {"user", "assistant"}:
            continue
        content = str(content or "").strip()
        if not content:
            continue
        messages.append({"role": role, "content": _trim(content, 300)})
    max_messages = max(2, settings.chat_history_rounds * 2)
    return messages[-max_messages:]


def build_messages(
    question: str,
    context_texts: Sequence[str],
    history: Optional[Sequence[Any]] = None,
    graph_context: str = "",
    mode: str = "rag",
) -> List[Dict[str, str]]:
    """拼装发给大模型的 messages。资料编号 [1][2] 与 citations 顺序一一对应。"""
    parts: List[str] = []
    if context_texts:
        lines = []
        for index, text in enumerate(context_texts, start=1):
            lines.append(f"[{index}] {_trim(text, settings.max_context_chars)}")
        parts.append("【知识库资料】\n" + "\n".join(lines))
    else:
        parts.append("【知识库资料】\n（无检索结果）")

    if graph_context:
        parts.append(
            "【知识图谱关联信息】\n" + _trim(graph_context, settings.max_graph_context_chars)
        )

    history_messages = _clean_history(history)
    if history_messages:
        lines = []
        for message in history_messages:
            speaker = "用户" if message["role"] == "user" else "助手"
            lines.append(f"{speaker}：{message['content']}")
        parts.append("【最近对话】\n" + "\n".join(lines))

    parts.append("【问题】\n" + question)
    parts.append(
        "回答要求：\n"
        "1) [1] 是与问题最相关的资料；只要 [1] 或任一资料包含答案，必须直接回答并用 [1][2] 标注引用，"
        "不得因为其他资料无关而回答“未找到”；\n"
        "2) 只有所有资料都与问题完全无关时，才回答“知识库中未找到相关资料”；\n"
        "3) 只依据资料作答，禁止编造资料之外的事实。"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


# ---------------------------------------------------------------------------
# 各 provider 调用
# ---------------------------------------------------------------------------
def _call_llm_service(messages: List[Dict[str, str]]) -> str:
    url = settings.llm_service_url + "/v1/generate"
    payload = {
        "messages": messages,
        "max_tokens": settings.llm_max_tokens,
        "temperature": settings.llm_temperature,
    }
    headers = {
        "Content-Type": "application/json",
        "X-Internal-Token": settings.llm_service_token,
    }
    response = _requests().post(
        url, headers=headers, json=payload, timeout=settings.llm_service_timeout
    )
    response.raise_for_status()
    data = response.json()
    text = ""
    if isinstance(data, dict):
        for key in ("text", "answer", "content", "output"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                text = value.strip()
                break
        if not text and isinstance(data.get("data"), dict):
            value = data["data"].get("text") or data["data"].get("answer")
            if isinstance(value, str):
                text = value.strip()
    if not text:
        raise RuntimeError(f"llm-service 返回内容为空: {str(data)[:200]}")
    return text


def _call_deepseek(messages: List[Dict[str, str]]) -> str:
    url = settings.deepseek_base_url + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.deepseek_model,
        "messages": messages,
        "max_tokens": settings.llm_max_tokens,
        "temperature": settings.llm_temperature,
        "stream": False,
    }
    response = _requests().post(
        url, headers=headers, json=payload, timeout=settings.deepseek_timeout
    )
    response.raise_for_status()
    data = response.json()
    try:
        return str(data["choices"][0]["message"]["content"]).strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"DeepSeek 返回格式异常: {str(data)[:200]}") from exc


_local_lock = threading.Lock()
_local_state: Dict[str, Any] = {"model": None, "tokenizer": None, "error": None}


def _load_local_model():
    """懒加载本地 transformers 模型；默认环境未安装 torch/transformers 时不会被调用。"""
    with _local_lock:
        if _local_state["model"] is not None:
            return _local_state["model"], _local_state["tokenizer"]
        if _local_state["error"]:
            raise RuntimeError(_local_state["error"])
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            logger.info("正在加载本地模型: %s", settings.rag_model_dir)
            tokenizer = AutoTokenizer.from_pretrained(settings.rag_model_dir)
            model = AutoModelForCausalLM.from_pretrained(
                settings.rag_model_dir,
                torch_dtype=torch.float32,
                low_cpu_mem_usage=True,
            )
            model.eval()
            _local_state.update(model=model, tokenizer=tokenizer)
            logger.info("本地模型加载完成")
        except Exception as exc:
            _local_state["error"] = f"本地模型加载失败: {exc}"
            logger.warning(_local_state["error"])
            raise
    return _local_state["model"], _local_state["tokenizer"]


def _call_local(messages: List[Dict[str, str]]) -> str:
    model, tokenizer = _load_local_model()
    import torch

    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt, return_tensors="pt")
    with torch.no_grad():
        output = model.generate(
            **inputs,
            max_new_tokens=settings.local_max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
    new_tokens = output[0][inputs["input_ids"].shape[1]:]
    return tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


# ---------------------------------------------------------------------------
# 抽取式回退
# ---------------------------------------------------------------------------
_EXTRACT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])")
_EXCERPT_LIMIT = 160


def _sentence_relevance(sentence: str, question_tokens: set) -> float:
    if not question_tokens:
        return 0.0
    tokens = tokenize(sentence)
    if not tokens:
        return 0.0
    overlap = sum(1 for token in tokens if token in question_tokens)
    return overlap / max(1, len(question_tokens))


def _best_sentences(text: str, question_tokens: set, max_sentences: int = 2) -> List[str]:
    candidates: List[Tuple[float, int, str]] = []
    sentences = [part.strip() for part in _EXTRACT_SPLIT_RE.split(text or "")]
    for index, sentence in enumerate(sentences):
        if len(sentence) < 6:
            continue
        score = _sentence_relevance(sentence, question_tokens)
        # 位置略作加成，避免选到完全无关的长句
        score += max(0.0, 0.05 - index * 0.005)
        candidates.append((score, index, sentence))
    if not candidates:
        cleaned = re.sub(r"\s+", " ", (text or "")).strip()
        return [cleaned[:_EXCERPT_LIMIT]] if cleaned else []
    candidates.sort(key=lambda item: (-item[0], item[1]))
    chosen = sorted(candidates[:max_sentences], key=lambda item: item[1])
    result: List[str] = []
    for _, _, sentence in chosen:
        sentence = re.sub(r"\s+", " ", sentence).strip()
        if not sentence:
            continue
        if len(sentence) > _EXCERPT_LIMIT:
            sentence = sentence[:_EXCERPT_LIMIT].rstrip() + "…"
        result.append(sentence)
    return result


def _select_extractive_results(results: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """抽取式回答只保留与 top1 得分接近的块（避免把明显不相关的块也摘进来）。"""
    if not results:
        return []
    candidates = list(results)[:3]
    top_score = float(candidates[0].get("score", 0.0) or 0.0)
    threshold = max(0.02, top_score * 0.3)
    selected = [
        result
        for result in candidates
        if float(result.get("score", 0.0) or 0.0) >= threshold
    ]
    if not selected:
        selected = [candidates[0]]
    return selected


def _extractive_answer(
    question: str, results: Sequence[Dict[str, Any]]
) -> Tuple[str, List[Dict[str, Any]]]:
    """无大模型时：从 top chunks 摘 2-3 段原文，组装带 [1][2] 引用的回答。

    返回 (answer, used_results)，used_results 与回答中的 [n] 一一对应。
    """
    if not results:
        return NOT_FOUND_ANSWER, []
    selected = _select_extractive_results(results)
    question_tokens = set(tokenize(question))
    excerpts: List[Tuple[str, Dict[str, Any]]] = []
    for result in selected:
        sentences = _best_sentences(str(result.get("text", "")), question_tokens, max_sentences=2)
        if not sentences:
            continue
        excerpts.append(("".join(sentences), result))
    if not excerpts:
        return NOT_FOUND_ANSWER, []
    lines = [f"根据知识库资料，关于「{question.strip()}」可以确认："]
    for index, (excerpt, _result) in enumerate(excerpts, start=1):
        lines.append(f"[{index}] {excerpt}")
    sources = "；".join(
        f"[{index}] {item[1].get('filename', '未知文档')}（块 {int(item[1].get('index', 0)) + 1}）"
        for index, item in enumerate(excerpts, start=1)
    )
    lines.append("")
    lines.append(f"以上内容摘自知识库原文，未使用大模型生成。来源：{sources}。")
    return "\n".join(lines), [item[1] for item in excerpts]


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------
def generate_rag_answer(
    *,
    question: str,
    results: Sequence[Dict[str, Any]],
    history: Optional[Sequence[Any]] = None,
    graph_context: str = "",
    mode: str = "rag",
) -> Dict[str, Any]:
    """生成 RAG 回答，返回 {answer, provider, contexts}；任何异常都回退 extractive。"""
    question = (question or "").strip()
    result_list = list(results)
    context_results = result_list[: max(1, settings.llm_context_k)]
    context_texts = [str(result.get("text", "")) for result in context_results]
    if not result_list:
        return {
            "answer": NOT_FOUND_ANSWER,
            "provider": "extractive",
            "contexts": [],
            "citations": [],
        }

    messages = build_messages(
        question=question,
        context_texts=context_texts,
        history=history,
        graph_context=graph_context if (mode or "rag").lower() == "graph" else "",
        mode=mode,
    )
    provider = resolve_provider()
    answer: Optional[str] = None
    used = provider

    if provider == "local_http":
        try:
            answer = _call_llm_service(messages)
        except Exception as exc:
            logger.warning("llm-service 调用失败，尝试回退: %s", exc)
    elif provider == "deepseek":
        try:
            answer = _call_deepseek(messages)
        except Exception as exc:
            logger.warning("DeepSeek 调用失败，尝试回退: %s", exc)
        if not answer and local_model_available():
            try:
                answer = _call_local(messages)
                used = "local"
            except Exception as exc:
                logger.warning("本地模型调用失败，尝试回退: %s", exc)
    elif provider == "local":
        try:
            answer = _call_local(messages)
        except Exception as exc:
            logger.warning("本地模型调用失败，尝试回退: %s", exc)

    citations: List[Dict[str, Any]] = context_results
    if answer is None and provider in {"local_http", "deepseek", "local"}:
        # 远程/本地模型均不可用时，最后尝试 DeepSeek（若配置了 key 且尚未用过）
        if settings.deepseek_api_key and provider != "deepseek":
            try:
                answer = _call_deepseek(messages)
                used = "deepseek"
            except Exception as exc:
                logger.warning("DeepSeek 回退失败: %s", exc)
    if answer is None:
        answer, citations = _extractive_answer(question, result_list)
        used = "extractive"

    answer = (answer or "").strip()
    if not answer:
        answer, citations = _extractive_answer(question, result_list)
        used = "extractive"

    # 高置信兜底：top1 与问题高度相关（score >= HIGH_CONFIDENCE_SCORE），但小模型仍回答
    # “未找到”——直接改用抽取式原文回答，避免把高置信命中误判成无资料。
    top_score = float(result_list[0].get("score", 0.0) or 0.0)
    not_found_markers = ("未找到", "没有找到", "未收录", "无法找到", "未检索到")
    # 退化回答检测：只剩引用编号/标点（如 "[1][2]"）或极短无实质内容，也视为生成失败
    answer_meaningful = re.sub(r"[\s\[\]0-9,，。;；、:：()（）-]", "", answer)
    degenerate_answer = (
        not answer_meaningful
        or (len(answer_meaningful) <= 2 and top_score >= 0.2)
    )
    high_confidence_miss = (
        top_score >= float(settings.high_confidence_score)
        and any(marker in answer for marker in not_found_markers)
    )
    if used in {"local_http", "deepseek", "local"} and (high_confidence_miss or degenerate_answer):
        fallback_answer, fallback_citations = _extractive_answer(question, result_list)
        logger.warning(
            "模型回答质量不足（未找到或退化），top1.score=%.3f，改用抽取式兜底：%s",
            top_score,
            answer[:60],
        )
        answer = fallback_answer
        citations = fallback_citations or context_results
        # provider 仍保留模型标记（local_http）：模型确实被调用，只是答案由抽取式兜底保证可读
    if not citations:
        citations = context_results
    return {
        "answer": answer,
        "provider": used,
        "contexts": [str(item.get("text", "")) for item in citations],
        "citations": citations,
    }
