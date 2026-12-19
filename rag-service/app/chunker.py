"""文本分块。

策略：先按空行切段落；超长段落按中文句末标点切句；再按约 500 字符打包，
相邻块保留 80 字符重叠（同一段落被拆开时保证上下文连续）。

返回结构：[{chunk_index: 0, text: "...", char_count: 123}, ...]
"""

from __future__ import annotations

import re
from typing import Dict, List

from .config import settings

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])\s*")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    """统一换行、去掉多余空白，保留段落边界（空行）。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def _split_sentences(unit: str) -> List[str]:
    parts = [part.strip() for part in _SENTENCE_SPLIT_RE.split(unit)]
    return [part for part in parts if part]


def _split_paragraph(paragraph: str, max_len: int) -> List[str]:
    """把单个段落切成 <= max_len 的片段：优先按句子，句子仍超长则硬切。"""
    if len(paragraph) <= max_len:
        return [paragraph]
    pieces: List[str] = []
    current = ""
    for sentence in _split_sentences(paragraph):
        while len(sentence) > max_len:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:max_len])
            sentence = sentence[max_len:]
        if not sentence:
            continue
        if len(current) + len(sentence) <= max_len:
            current += sentence
        else:
            if current:
                pieces.append(current)
            current = sentence
    if current:
        pieces.append(current)
    # 兜底：极端情况下（没有标点的超长段落）硬切
    result: List[str] = []
    for piece in pieces:
        if len(piece) <= max_len:
            result.append(piece)
        else:
            for index in range(0, len(piece), max_len):
                result.append(piece[index:index + max_len])
    return [piece for piece in result if piece.strip()]


def _tail(text: str, overlap: int) -> str:
    if overlap <= 0 or not text:
        return ""
    tail = text[-overlap:].lstrip()
    return tail


def chunk_text(
    text: str,
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> List[Dict[str, object]]:
    """把长文本切成带重叠的块。"""
    size = int(chunk_size or settings.chunk_size)
    ov = int(settings.chunk_overlap if overlap is None else overlap)
    size = max(120, size)
    ov = max(0, min(ov, size // 2))

    normalized = normalize_text(text)
    if not normalized:
        return []

    # 1) 段落 -> 单元（每个单元 <= size）
    units: List[str] = []
    for paragraph in normalized.split("\n\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        units.append(paragraph)
    expanded: List[str] = []
    for unit in units:
        expanded.extend(_split_paragraph(unit, size))

    # 2) 打包 + 重叠
    chunks: List[str] = []
    buffer = ""
    for unit in expanded:
        remaining = unit
        while remaining:
            space = size - len(buffer) - (1 if buffer else 0)
            if space <= 0:
                chunks.append(buffer)
                buffer = _tail(buffer, ov)
                continue
            if len(remaining) <= space:
                buffer = (buffer + "\n" + remaining) if buffer else remaining
                remaining = ""
            else:
                take = remaining[:space]
                buffer = (buffer + "\n" + take) if buffer else take
                remaining = remaining[space:]
                chunks.append(buffer)
                buffer = _tail(buffer, ov)
    if buffer.strip():
        chunks.append(buffer)

    # 3) 清理空块、生成 chunk_index
    result: List[Dict[str, object]] = []
    for chunk in chunks:
        cleaned = chunk.strip()
        if not cleaned:
            continue
        result.append(
            {
                "chunk_index": len(result),
                "text": cleaned,
                "char_count": len(cleaned),
            }
        )
    return result
