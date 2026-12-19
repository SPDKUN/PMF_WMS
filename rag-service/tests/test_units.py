"""rag-service 单元级自测（不依赖 HTTP 服务）。

覆盖：
- parser：UTF-8/GBK 解码、txt/md/pdf/docx 解析、UNSUPPORTED_TYPE/EMPTY_TEXT/PARSE_ERROR 错误码
- chunker：分块长度 <= 500、相邻块有 80 字重叠、chunk_index 连续
- embedder：512 维、L2 归一化、确定性、相关文本相似度高于无关文本

用法（在 rag-service 目录）：
    .venv\\Scripts\\python.exe tests\\test_units.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import numpy as np  # noqa: E402

from app.chunker import chunk_text  # noqa: E402
from app.embedder import embed_query, embed_text, embedding_info, tokenize  # noqa: E402
from app.parser import ParseError, parse_document  # noqa: E402

DATA_DIR = BASE_DIR / "tests" / "data"

_FAILED = 0
_PASSED = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global _FAILED, _PASSED
    if condition:
        _PASSED += 1
        print(f"[PASS] {name}")
    else:
        _FAILED += 1
        print(f"[FAIL] {name} {detail}")


def expect_parse_error(name: str, data: bytes, filename: str, code: str) -> None:
    try:
        parse_document(data, filename)
    except ParseError as exc:
        check(f"{name} -> {code}", exc.code == code, f"实际 code={exc.code} message={exc.message}")
    else:
        check(f"{name} -> {code}", False, "未抛出 ParseError")


def main() -> int:
    print("=" * 72)
    print("单元测试 1/3：parser 文档解析")
    print("=" * 72)
    inbound = parse_document((DATA_DIR / "wms_inbound.txt").read_bytes(), "wms_inbound.txt")
    check("txt UTF-8 解析", "入库" in inbound["text"] and inbound["encoding"] == "utf-8")
    gbk = parse_document((DATA_DIR / "wms_inventory_gbk.txt").read_bytes(), "wms_inventory_gbk.txt")
    check("txt GBK 解析", "盘点" in gbk["text"] and gbk["encoding"] == "gbk", f"encoding={gbk['encoding']}")
    pdf = parse_document((DATA_DIR / "wms_temperature.pdf").read_bytes(), "wms_temperature.pdf")
    check("pdf 解析（含中文提取）", "温湿度" in pdf["text"] and "冷藏库" in pdf["text"])
    docx = parse_document((DATA_DIR / "wms_quality.docx").read_bytes(), "wms_quality.docx")
    check("docx 解析", "质检" in docx["text"] and "AQL" in docx["text"])
    bom = parse_document("\ufeff带 BOM 的文本\n".encode("utf-8"), "bom.txt")
    check("txt UTF-8 BOM 解析", "带 BOM" in bom["text"] and bom["encoding"] == "utf-8-sig")
    expect_parse_error("exe 不支持类型", b"MZ\x90\x00\x03", "virus.exe", "UNSUPPORTED_TYPE")
    expect_parse_error("空文件", b"", "empty.txt", "EMPTY_TEXT")
    expect_parse_error("损坏 PDF", b"%PDF-1.4 this is not a real pdf", "broken.pdf", "PARSE_ERROR")

    print()
    print("=" * 72)
    print("单元测试 2/3：chunker 分块")
    print("=" * 72)
    long_text = "".join(
        f"第{i}条，仓库作业必须严格遵守安全规范，确保账实相符。收货员核对数量后录入系统。" for i in range(1, 121)
    )
    chunks = chunk_text(long_text)
    sizes = [len(chunk["text"]) for chunk in chunks]
    check("分块数量 > 1", len(chunks) > 1, f"实际 {len(chunks)}")
    check("每块长度 <= 500", max(sizes) <= 500, f"最大 {max(sizes)}")
    check("chunk_index 连续", [chunk["chunk_index"] for chunk in chunks] == list(range(len(chunks))))
    overlaps = sum(
        1
        for index in range(len(chunks) - 1)
        if chunks[index]["text"][-40:] in chunks[index + 1]["text"]
    )
    check("相邻块存在 80 字重叠（抽查 40 字）", overlaps >= max(1, len(chunks) - 2), f"重叠块 {overlaps}/{len(chunks)-1}")
    check("短文本单块", len(chunk_text("这是一段很短的制度文本。")) == 1)
    check("空白文本返回空列表", chunk_text("   \n\n  ") == [])

    print()
    print("=" * 72)
    print("单元测试 3/3：embedder 哈希向量")
    print("=" * 72)
    info = embedding_info()
    check("embedding 名称 hash-512", info["name"] == "hash-512" and info["dim"] == 512, str(info))
    vector = embed_text("入库验收需要核对数量")
    check("向量维度 512", vector.shape == (512,), str(vector.shape))
    check("L2 归一化", abs(float(np.linalg.norm(vector)) - 1.0) < 1e-5)
    check("确定性（同文本同向量）", bool(np.array_equal(vector, embed_text("入库验收需要核对数量"))))
    related = float(np.dot(embed_text("入库验收需要核对数量"), embed_text("入库时要核对数量并登记")))
    unrelated = float(np.dot(embed_text("入库验收需要核对数量"), embed_text("冷库温度必须保持在2至8摄氏度")))
    check("相关文本相似度高于无关文本", related > unrelated, f"related={related:.4f} unrelated={unrelated:.4f}")
    tokens = tokenize("冷库温度范围是2至8摄氏度")
    check("jieba 分词可用", any("冷库" == token or "温度" == token for token in tokens), str(tokens[:10]))
    corpus = [
        (DATA_DIR / "wms_inbound.txt").read_text(encoding="utf-8"),
        (DATA_DIR / "wms_temperature.pdf").read_bytes(),
    ]
    inbound_text = parse_document((DATA_DIR / "wms_inbound.txt").read_bytes(), "wms_inbound.txt")["text"]
    temperature_text = parse_document((DATA_DIR / "wms_temperature.pdf").read_bytes(), "wms_temperature.pdf")["text"]
    corpus = [inbound_text, temperature_text]
    query_vector = embed_query("入库验收需要经过哪些步骤", corpus)
    check("embed_query 维度 512", query_vector.shape == (512,), str(query_vector.shape))
    check("embed_query L2 归一化", abs(float(np.linalg.norm(query_vector)) - 1.0) < 1e-5)
    score_inbound = float(np.dot(query_vector, embed_text(inbound_text)))
    score_temp = float(np.dot(query_vector, embed_text(temperature_text)))
    check("embed_query 让相关文档得分更高", score_inbound > score_temp, f"inbound={score_inbound:.4f} temp={score_temp:.4f}")
    check("embed_query 确定性", bool(np.array_equal(query_vector, embed_query("入库验收需要经过哪些步骤", corpus))))

    print()
    print("=" * 72)
    print(f"单元测试结果：PASS={_PASSED} FAIL={_FAILED}")
    print("=" * 72)
    return 0 if _FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
