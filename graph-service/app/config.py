"""graph-service 配置（环境变量可覆盖，默认值适配本地演示环境）。"""
import os
from pathlib import Path

# ---------- 基础信息 ----------
SERVICE_NAME = "graph-service"
SERVICE_VERSION = "1.1.0"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("GRAPH_DATA_DIR", str(BASE_DIR / "data")))

HOST = os.getenv("GRAPH_HOST", "127.0.0.1")
PORT = int(os.getenv("GRAPH_PORT", "8003"))

# 内部调用 token：Spring Boot 调 graph-service 时放在 X-Internal-Token 头
INTERNAL_TOKEN = os.getenv("GRAPH_INTERNAL_TOKEN", "dev-graph-token").strip()

# ---------- Neo4j（默认后端） ----------
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "")
NEO4J_CONNECT_TIMEOUT = float(os.getenv("NEO4J_CONNECT_TIMEOUT", "3.0"))

# 图存储后端：auto（默认，先 Neo4j，失败回退 SQLite）| neo4j（强制）| sqlite（强制回退实现）
GRAPH_BACKEND = os.getenv("GRAPH_BACKEND", "auto").strip().lower()

# SQLite 回退存储文件
SQLITE_PATH = Path(os.getenv("GRAPH_SQLITE_PATH", str(DATA_DIR / "graph.db")))

# Neo4j 标签：默认严格使用契约模型 Entity/Document。
# 若共享 Neo4j 上已存在其他模块的 (:Entity).name 唯一约束，服务会自动改用隔离标签
# KbEntity/KbDocument，避免破坏其他模块数据；也可用环境变量强制指定。
ENTITY_LABEL = os.getenv("GRAPH_ENTITY_LABEL", "").strip()
DOCUMENT_LABEL = os.getenv("GRAPH_DOCUMENT_LABEL", "").strip()
ISOLATED_ENTITY_LABEL = os.getenv("GRAPH_ISOLATED_ENTITY_LABEL", "KbEntity").strip()
ISOLATED_DOCUMENT_LABEL = os.getenv("GRAPH_ISOLATED_DOCUMENT_LABEL", "KbDocument").strip()

# ---------- 实体抽取参数 ----------
MIN_ENTITY_LEN = int(os.getenv("GRAPH_MIN_ENTITY_LEN", "2"))
MAX_ENTITY_LEN = int(os.getenv("GRAPH_MAX_ENTITY_LEN", "30"))
# 句子长度超过该值时按逗号/顿号切分为窗口，避免长句共现爆炸
SENTENCE_WINDOW_CHARS = int(os.getenv("GRAPH_SENTENCE_WINDOW_CHARS", "120"))
MAX_ENTITIES_PER_WINDOW = int(os.getenv("GRAPH_MAX_ENTITIES_PER_WINDOW", "40"))
MAX_QUERY_TERMS = int(os.getenv("GRAPH_MAX_QUERY_TERMS", "40"))
MAX_QUERY_NGRAM = int(os.getenv("GRAPH_MAX_QUERY_NGRAM", "6"))

# ---------- HTTP 接口限制 ----------
MAX_CHUNKS_PER_INGEST = int(os.getenv("GRAPH_MAX_CHUNKS_PER_INGEST", "500"))
DEFAULT_RETRIEVE_TOP_K = int(os.getenv("GRAPH_DEFAULT_TOP_K", "10"))
MAX_RETRIEVE_TOP_K = int(os.getenv("GRAPH_MAX_TOP_K", "30"))
DEFAULT_GRAPH_LIMIT = int(os.getenv("GRAPH_DEFAULT_LIMIT", "300"))
MAX_GRAPH_LIMIT = int(os.getenv("GRAPH_MAX_LIMIT", "1000"))
MAX_CONTEXT_CHARS = int(os.getenv("GRAPH_MAX_CONTEXT_CHARS", "2400"))

# ---------- 高级功能（v2）：多跳检索 / 路径 / 统计 ----------
DEFAULT_RETRIEVE_HOPS = int(os.getenv("GRAPH_DEFAULT_RETRIEVE_HOPS", "1"))
MAX_RETRIEVE_HOPS = int(os.getenv("GRAPH_MAX_RETRIEVE_HOPS", "2"))
MAX_RETRIEVE_PATHS = int(os.getenv("GRAPH_MAX_RETRIEVE_PATHS", "10"))


def neo4j_auth():
    """本地演示 Neo4j 已关闭认证，此时返回 None（使用 auth=None 连接）。"""
    if NEO4J_USER or NEO4J_PASSWORD:
        return (NEO4J_USER, NEO4J_PASSWORD)
    return None
