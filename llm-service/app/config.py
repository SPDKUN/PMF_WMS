import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
# 模型目录：优先环境变量；默认取项目工作目录同级的 llm-models/（模型文件不入库，请自行下载或指定 LLM_MODEL_DIR）
MODEL_DIR = os.environ.get("LLM_MODEL_DIR", str(BASE_DIR.parents[2] / "llm-models" / "qwen2.5-0.5b-instruct"))
BGE_MODEL_DIR = os.environ.get("BGE_MODEL_DIR", str(BASE_DIR.parents[2] / "llm-models" / "bge-small-zh-v1.5"))
HOST = "127.0.0.1"
PORT = 8004
TOKEN = os.environ.get("LLM_SERVICE_TOKEN", "dev-llm-token")
TOKEN_HEADER = "X-Internal-Token"
MAX_NEW_TOKENS = int(os.environ.get("LLM_MAX_NEW_TOKENS", "512"))