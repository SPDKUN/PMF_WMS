"""基础向量化：确定性哈希向量（不依赖外部模型）。

设计目标（基础版）：
- 无 GPU、无外网、无模型也能稳定地把中文文本变成可比较的向量；
- 使用 jieba 中文分词 + 字符 2/3-gram + 词 bigram 作为特征；
- 用 blake2b 做特征哈希（feature hashing + 符号哈希）映射到 512 维；
- 输出 float32，L2 归一化，余弦相似度等价于点积。

扩展点：
- 所有存储记录都带 embedding 名称字段（默认 "hash-512"），
  以后替换为 BGE / bge-m3 等真实 embedding 时，只需改本文件与 EMBEDDING_NAME，
  存储结构、接口契约、检索代码不用动。
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from typing import Dict, Iterable, List, Tuple

import numpy as np

from .config import settings

logger = logging.getLogger("rag.embedder")

try:  # jieba 是中文分词依赖，缺失时退化为字符切分，保证服务仍可用
    import jieba

    jieba.setLogLevel(logging.WARNING)
    _JIEBA_AVAILABLE = True
except Exception:  # pragma: no cover - 仅在依赖缺失时触发
    jieba = None  # type: ignore[assignment]
    _JIEBA_AVAILABLE = False
    logger.warning("jieba 未安装，中文分词退化为字符切分")

_ALNUM_RE = re.compile(r"[a-z0-9]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
# 词中不允许出现标点/空白（纯中文、纯英文或数字词才保留）
_BAD_TOKEN_RE = re.compile(r"[^\u4e00-\u9fffa-zA-Z0-9_]")
_COMPACT_RE = re.compile(r"[^\u4e00-\u9fffa-zA-Z0-9]")

_init_lock = threading.Lock()
_initialized = False


def initialize() -> None:
    """预热 jieba 词典（启动时调用一次，避免首个请求变慢）。"""
    global _initialized
    if _initialized or not _JIEBA_AVAILABLE:
        return
    with _init_lock:
        if _initialized:
            return
        try:
            jieba.initialize()
            _initialized = True
            logger.info("jieba 词典加载完成")
        except Exception as exc:  # pragma: no cover
            logger.warning("jieba 初始化失败，将使用字符切分: %s", exc)


def tokenize(text: str) -> List[str]:
    """中文分词，过滤空白与含标点的 token。"""
    if not text:
        return []
    if _JIEBA_AVAILABLE:
        raw_tokens = jieba.lcut(text)
    else:  # pragma: no cover
        raw_tokens = _CJK_RE.findall(text) + _ALNUM_RE.findall(text.lower())
    tokens: List[str] = []
    for token in raw_tokens:
        token = token.strip()
        if not token or token.isspace():
            continue
        if _BAD_TOKEN_RE.search(token):
            continue
        if len(token) > 24:
            continue
        tokens.append(token)
    return tokens


def _hash_feature(feature: str) -> Tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "little")
    index = value % settings.embedding_dim
    sign = 1.0 if (value >> 63) & 1 else -1.0
    return index, sign


def _iter_features(text: str) -> Iterable[Tuple[str, float]]:
    """生成 (feature, weight)；同一文本的产出完全确定。"""
    lowered = (text or "").lower()
    tokens = tokenize(text or "")
    for token in tokens:
        # 单字词噪声大，权重降低
        yield "w:" + token, 1.0 if len(token) > 1 else 0.35
    for left, right in zip(tokens, tokens[1:]):
        yield "b:" + left + "\u0001" + right, 0.7
    compact = _COMPACT_RE.sub("", lowered)
    if compact:
        for n, weight in ((2, 0.7), (3, 0.5)):
            if len(compact) < n:
                continue
            for start in range(len(compact) - n + 1):
                gram = compact[start:start + n]
                if gram:
                    yield f"c{n}:" + gram, weight
    for word in _ALNUM_RE.findall(lowered):
        if len(word) >= 2:
            yield "e:" + word, 0.8


def embed_text(text: str) -> np.ndarray:
    """单条文本 -> 512 维 float32 单位向量。"""
    initialize()
    vector = np.zeros(settings.embedding_dim, dtype=np.float32)
    for feature, weight in _iter_features(text or ""):
        index, sign = _hash_feature(feature)
        vector[index] += sign * weight
    norm = float(np.linalg.norm(vector))
    if norm > 0:
        vector /= norm
    return vector.astype(np.float32)


def embed_texts(texts: List[str]) -> np.ndarray:
    """批量向量化，返回 shape=(n, dim) 的 float32 矩阵。"""
    if not texts:
        return np.zeros((0, settings.embedding_dim), dtype=np.float32)
    initialize()
    return np.stack([embed_text(text) for text in texts]).astype(np.float32)


def _feature_surface(feature: str) -> str:
    """取特征的“原文字面”，用于在知识库文本里统计 df。"""
    if feature.startswith("b:"):
        return feature[2:].replace("\u0001", "")
    prefix, _, value = feature.partition(":")
    return value


def _vector_from_weights(weights: Dict[str, float]) -> np.ndarray:
    vector = np.zeros(settings.embedding_dim, dtype=np.float32)
    for feature, weight in weights.items():
        index, sign = _hash_feature(feature)
        vector[index] += sign * weight
    norm = float(np.linalg.norm(vector))
    if norm > 0:
        vector /= norm
    return vector.astype(np.float32)


def embed_query(text: str, corpus_texts: List[str]) -> np.ndarray:
    """检索用 query 向量：在哈希向量基础上做 IDF 重加权 + 未登录特征过滤。

    为什么要这一步：512 维哈希向量在长文档上有大量碰撞噪声，如果 query 里
    有知识库根本不存在的新词（例如问“入库验收步骤”而文档只写“入库流程”），
    这些词的哈希维度只会贡献随机噪声。这里用知识库分块文本统计 df：
    - df=0 的特征直接丢弃（不存在于知识库，保留只会引入噪声）；
    - 其余特征按 idf 加权（越常见的词权重越低），再做 L2 归一化。
    文档侧仍然使用确定性的 embed_text 向量，检索仍是 numpy 余弦点积，
    与“哈希向量存储 + numpy 余弦 top_k”的要求一致。
    """
    initialize()
    raw_weights: Dict[str, float] = {}
    for feature, weight in _iter_features(text or ""):
        raw_weights[feature] = raw_weights.get(feature, 0.0) + weight
    if not raw_weights or not corpus_texts:
        return embed_text(text or "")

    compacts = [_COMPACT_RE.sub("", item.lower()) for item in corpus_texts if item]
    total = max(1, len(compacts))
    weights: Dict[str, float] = {}
    dropped = 0
    for feature, weight in raw_weights.items():
        surface = _feature_surface(feature)
        if not surface:
            dropped += 1
            continue
        df = 0
        for compact in compacts:
            if surface in compact:
                df += 1
        if df == 0:
            dropped += 1
            continue
        idf = float(np.log((total + 1) / (df + 1)) + 1.0)
        weights[feature] = weight * idf
    if not weights:
        # query 特征全部不在知识库中：退回普通哈希向量，保证仍有排序结果
        return embed_text(text or "")
    logger.debug("embed_query 特征数 %s -> %s（未登录过滤 %s）", len(raw_weights), len(weights), dropped)
    return _vector_from_weights(weights)


def embedding_info() -> Dict[str, object]:
    return {
        "name": settings.embedding_name,
        "dim": settings.embedding_dim,
        "tokenizer": "jieba" if _JIEBA_AVAILABLE else "char",
        "algorithm": "feature-hash/char-ngram/word-ngram",
    }
