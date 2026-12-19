"""rag-service 配置。

全部配置项都可以在启动前通过环境变量覆盖，默认值面向本地开发
（127.0.0.1:8002，内部 token 固定为 dev-rag-token，与 docs/stage2_ai_contract.md 一致）。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = BASE_DIR / ".env"


def _load_env_file() -> None:
    """读取 rag-service/.env（演示环境把 DeepSeek 配置放在这里，避免每次启动手写环境变量）。"""
    try:
        if not _ENV_FILE.is_file():
            return
        for raw in _ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                os.environ[key] = value
    except Exception:
        pass


_load_env_file()


def _env(name: str, default: str = "") -> str:
    """读取环境变量，空字符串视为未设置。"""
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value if value else default


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except (TypeError, ValueError):
        return default


class Settings:
    """运行时配置（单例，import 时读取环境变量）。"""

    def __init__(self) -> None:
        # ------- 服务 -------
        self.host: str = _env("RAG_HOST", "127.0.0.1")
        self.port: int = _env_int("RAG_PORT", 8002)
        self.internal_token: str = _env("INTERNAL_TOKEN", "dev-rag-token")
        self.log_level: str = _env("RAG_LOG_LEVEL", "INFO").upper()

        # ------- 存储 -------
        self.data_dir: Path = Path(_env("RAG_DATA_DIR", str(BASE_DIR / "data"))).resolve()
        self.db_path: Path = Path(_env("RAG_DB_PATH", str(self.data_dir / "rag.db"))).resolve()

        # ------- 向量 -------
        # hash 向量名称（BGE 名称固定为 bge-small-zh-v1.5）；chunk/document 记录 embedding 名称，
        # 切换 embedding 后可用 POST /v1/reindex 重新编码。
        self.embedding_name: str = _env("EMBEDDING_NAME", "hash-512")
        self.embedding_dim: int = _env_int("EMBEDDING_DIM", 512)
        # 高级功能：BGE 语义向量（走 llm-service /v1/embed）
        # auto：BGE 可用则用 BGE，否则 hash；http_bge：优先 BGE 但不可用时仍回退 hash；hash：只用 hash
        self.embedding_provider: str = _env("EMBEDDING_PROVIDER", "auto").lower()
        # 默认复用 llm-service 地址与 token，也可单独覆盖（EMBED_SERVICE_URL/EMBED_SERVICE_TOKEN）
        self.embed_service_url: str = _env(
            "EMBED_SERVICE_URL", _env("LLM_SERVICE_URL", "http://127.0.0.1:8004")
        ).rstrip("/")
        self.embed_service_token: str = _env(
            "EMBED_SERVICE_TOKEN", _env("LLM_SERVICE_TOKEN", "dev-llm-token")
        )
        self.embed_timeout: int = _env_int("EMBED_TIMEOUT", 120)
        self.embed_probe_timeout: float = _env_float("EMBED_PROBE_TIMEOUT", 2.0)
        self.embed_probe_ttl: float = _env_float("EMBED_PROBE_TTL", 10.0)
        self.embed_batch_size: int = _env_int("EMBED_BATCH_SIZE", 16)

        # ------- 分块 -------
        self.chunk_size: int = _env_int("CHUNK_SIZE", 500)
        self.chunk_overlap: int = _env_int("CHUNK_OVERLAP", 80)

        # ------- 检索 / 问答 -------
        self.default_top_k: int = _env_int("DEFAULT_TOP_K", 5)
        self.chat_top_k: int = _env_int("CHAT_TOP_K", 3)  # Lead 联调：上下文从 5 降到 3
        self.llm_context_k: int = _env_int("LLM_CONTEXT_K", 3)
        # 高置信兜底：top1 得分 >= 该值但模型却回答“未找到”时，改用抽取式结果
        self.high_confidence_score: float = _env_float("HIGH_CONFIDENCE_SCORE", 0.45)
        self.chat_history_rounds: int = _env_int("CHAT_HISTORY_ROUNDS", 6)
        self.max_chunks_data: int = _env_int("MAX_CHUNKS_DATA", 300)
        self.max_upload_mb: int = _env_int("MAX_UPLOAD_MB", 50)
        self.max_context_chars: int = _env_int("MAX_CONTEXT_CHARS", 600)
        self.max_graph_context_chars: int = _env_int("MAX_GRAPH_CONTEXT_CHARS", 1200)

        # ------- LLM provider -------
        # auto | http(别名 local_http) | local | deepseek | extractive
        self.llm_provider: str = _env("LLM_PROVIDER", "auto").lower()
        # Lead 单独部署的 llm-service（8004）：POST /v1/generate
        self.llm_service_url: str = _env("LLM_SERVICE_URL", "http://127.0.0.1:8004").rstrip("/")
        self.llm_service_token: str = _env("LLM_SERVICE_TOKEN", "dev-llm-token")
        self.llm_service_timeout: int = _env_int("LLM_SERVICE_TIMEOUT", 120)
        self.llm_ping_timeout: float = _env_float("LLM_PING_TIMEOUT", 1.5)
        self.llm_max_tokens: int = _env_int("LLM_MAX_TOKENS", 512)
        self.llm_temperature: float = _env_float("LLM_TEMPERATURE", 0.2)
        # DeepSeek 云端（有 key 时可用）
        self.deepseek_api_key: str = _env("DEEPSEEK_API_KEY", "")
        self.deepseek_base_url: str = _env(
            "DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"
        ).rstrip("/")
        self.deepseek_model: str = _env("DEEPSEEK_MODEL", "deepseek-chat")
        self.deepseek_timeout: int = _env_int("DEEPSEEK_TIMEOUT", 60)
        # 轻量本地模型（可选，正常由 llm-service 承担；仅当自装 torch/transformers 时才生效）
        self.rag_model_dir: str = _env(
            "RAG_MODEL_DIR", str(BASE_DIR / "models" / "qwen2.5-0.5b-instruct")
        )
        self.local_max_new_tokens: int = _env_int("LOCAL_MAX_NEW_TOKENS", 512)

    # ------------------------------------------------------------------
    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def describe(self) -> Dict[str, Any]:
        """给日志/README 用的可公开配置快照（不含密钥）。"""
        return {
            "host": self.host,
            "port": self.port,
            "data_dir": str(self.data_dir),
            "db_path": str(self.db_path),
            "embedding": self.embedding_name,
            "embedding_dim": self.embedding_dim,
            "embedding_provider": self.embedding_provider,
            "embed_service_url": self.embed_service_url,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "llm_provider_config": self.llm_provider,
            "llm_service_url": self.llm_service_url,
            "llm_service_token_configured": bool(self.llm_service_token),
            "deepseek_configured": bool(self.deepseek_api_key),
            "rag_model_dir": self.rag_model_dir,
        }


settings = Settings()
