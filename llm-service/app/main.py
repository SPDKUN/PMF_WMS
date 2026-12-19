"""llm-service：本地小模型 Qwen2.5-0.5B-Instruct 的 HTTP 推理服务（CPU）。

供 rag-service 调用：POST /v1/generate {messages:[{role,content}], max_tokens, temperature}
"""
from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import List, Dict

import torch
from fastapi import Depends, FastAPI, Header, HTTPException
import uuid
from pydantic import BaseModel
from transformers import AutoModel, AutoModelForCausalLM, AutoTokenizer

from . import config

# --------------------------------------------------------------------------
# 日志：控制台 + 按大小轮转的文件（服务目录下 logs/llm-service.log，10MB x 5 份）
# --------------------------------------------------------------------------
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FORMAT = "%(asctime)s [%(levelname)s] [llm-service] %(name)s: %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(),  # 控制台输出（保持原有行为）
        RotatingFileHandler(
            LOG_DIR / "llm-service.log",
            maxBytes=10 * 1024 * 1024,  # 单文件 10MB
            backupCount=5,              # 最多保留 5 个轮转备份
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("llm-service")

_tokenizer = None
_model = None
_load_error = None
_bge_tokenizer = None
_bge_model = None
_bge_error = None
_bge_lock = threading.Lock()
_lock = threading.Lock()


def load_model():
    global _tokenizer, _model, _load_error
    if _model is not None:
        return
    if not os.path.isdir(config.MODEL_DIR):
        raise RuntimeError(f"模型目录不存在: {config.MODEL_DIR}")
    logger.info("加载本地模型: %s", config.MODEL_DIR)
    t0 = time.time()
    _tokenizer = AutoTokenizer.from_pretrained(config.MODEL_DIR, trust_remote_code=True)
    _model = AutoModelForCausalLM.from_pretrained(
        config.MODEL_DIR,
        torch_dtype=torch.float32,
        low_cpu_mem_usage=True,
        trust_remote_code=True,
    )
    _model.eval()
    logger.info("模型加载完成，耗时 %.1f 秒", time.time() - t0)


def load_bge_model():
    global _bge_tokenizer, _bge_model, _bge_error
    if _bge_model is not None:
        return
    with _bge_lock:
        if _bge_model is not None:
            return
        import os
        if not os.path.isdir(config.BGE_MODEL_DIR):
            _bge_error = "BGE model dir not found: " + config.BGE_MODEL_DIR
            raise RuntimeError(_bge_error)
        logger.info("加载 BGE 向量模型: %s", config.BGE_MODEL_DIR)
        _bge_tokenizer = AutoTokenizer.from_pretrained(config.BGE_MODEL_DIR, trust_remote_code=True)
        _bge_model = AutoModel.from_pretrained(config.BGE_MODEL_DIR, trust_remote_code=True)
        _bge_model.eval()
        logger.info("BGE 模型加载完成")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        load_model()
    except Exception as e:  # 允许启动后重试
        global _load_error
        _load_error = str(e)
        logger.error("模型加载失败: %s", e)
    yield


app = FastAPI(title="PMF WMS local LLM service", version="1.0.0", lifespan=lifespan)


async def require_token(
    x_internal_token: str | None = Header(default=None, alias=config.TOKEN_HEADER),
    authorization: str | None = Header(default=None),
    api_key: str | None = Header(default=None, alias="api-key"),
):
    # 同时兼容内部调用（X-Internal-Token）与 Dify / OpenAI 兼容客户端的 Bearer/api-key
    ok = x_internal_token == config.TOKEN
    ok = ok or authorization == f"Bearer {config.TOKEN}"
    ok = ok or api_key == config.TOKEN
    if not ok:
        raise HTTPException(status_code=401, detail="unauthorized")


class GenerateRequest(BaseModel):
    messages: List[Dict[str, str]]
    max_tokens: int = config.MAX_NEW_TOKENS
    temperature: float = 0.2


class ChatCompletionRequest(BaseModel):
    model: str = "qwen2.5-0.5b-instruct"
    messages: List[Dict[str, str]]
    max_tokens: int = config.MAX_NEW_TOKENS
    temperature: float = 0.2


@app.get("/health")
def health():
    return {
        "status": "ok" if _model is not None else "loading",
        "model": "Qwen2.5-0.5B-Instruct",
        "model_dir": config.MODEL_DIR,
        "loaded": _model is not None,
        "error": _load_error,
        "bge_loaded": _bge_model is not None,
        "bge_model": "bge-small-zh-v1.5",
    }


@app.post("/v1/generate", dependencies=[Depends(require_token)])
def generate(req: GenerateRequest):
    if _model is None:
        try:
            load_model()
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"model not ready: {e}")
    if not req.messages:
        raise HTTPException(status_code=400, detail="messages empty")
    messages = req.messages
    try:
        text = _tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    except Exception:
        text = "\n".join(f"{m.get('role')}: {m.get('content')}" for m in messages) + "\nassistant:"
    max_new = max(16, min(int(req.max_tokens), 1024))
    temperature = max(0.0, min(float(req.temperature), 1.5))
    with _lock:
        inputs = _tokenizer([text], return_tensors="pt")
        with torch.no_grad():
            output = _model.generate(
                **inputs,
                max_new_tokens=max_new,
                do_sample=temperature > 0,
                temperature=max(temperature, 0.01),
                top_p=0.9,
                repetition_penalty=1.05,
                pad_token_id=_tokenizer.eos_token_id,
            )
        new_tokens = output[0][inputs["input_ids"].shape[1]:]
        answer = _tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
    return {"text": answer}

@app.post("/v1/chat/completions", dependencies=[Depends(require_token)])
def chat_completions(req: ChatCompletionRequest):
    """OpenAI 兼容接口，便于 Dify / 其他工作流编排工具直接接入本地模型。"""
    result = generate(GenerateRequest(messages=req.messages, max_tokens=req.max_tokens, temperature=req.temperature))
    text = result.get("text", "")
    return {
        "id": "chatcmpl-" + uuid.uuid4().hex[:12],
        "object": "chat.completion",
        "model": req.model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }

class EmbedRequest(BaseModel):
    texts: List[str]
    is_query: bool = False


@app.get("/v1/embed/status")
def embed_status():
    return {"loaded": _bge_model is not None, "model": "bge-small-zh-v1.5", "dim": 512, "error": _bge_error}


@app.post("/v1/embed", dependencies=[Depends(require_token)])
def embed(req: EmbedRequest):
    if not req.texts:
        raise HTTPException(status_code=400, detail="texts empty")
    try:
        load_bge_model()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"embedding model not ready: {exc}")
    prefix = "为这个句子生成表示以用于检索相关文章：" if req.is_query else ""
    texts = [(prefix + t) if prefix else t for t in req.texts[:64]]
    with torch.no_grad():
        inputs = _bge_tokenizer(texts, padding=True, truncation=True, max_length=512, return_tensors="pt")
        outputs = _bge_model(**inputs)
        last = outputs.last_hidden_state
        mask = inputs["attention_mask"].unsqueeze(-1).float()
        pooled = (last * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        pooled = torch.nn.functional.normalize(pooled, p=2, dim=1)
    return {
        "embeddings": pooled.cpu().tolist(),
        "dim": int(pooled.shape[1]),
        "model": "bge-small-zh-v1.5",
        "is_query": bool(req.is_query),
    }
