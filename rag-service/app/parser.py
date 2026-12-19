"""文档解析：把上传的二进制文件转成纯文本。

支持 txt / md / pdf / docx / xlsx / csv，编码兼容 UTF-8（含 BOM）与 GBK/GB18030。
失败时抛出 ParseError(code=PARSE_ERROR|EMPTY_TEXT|UNSUPPORTED_TYPE, message=中文原因)，
与 docs/stage2_ai_contract.md 的错误码一致。
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Dict, Tuple

SUPPORTED_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".pdf",
    ".docx",
    ".xlsx",
    ".csv",
}

# 文本类文件按纯文本处理
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv"}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


class ParseError(Exception):
    """文档解析失败，code 与契约中的错误码一一对应。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# 编码识别
# ---------------------------------------------------------------------------
def decode_text(raw: bytes) -> Tuple[str, str]:
    """按 UTF-8(BOM) -> GBK -> GB18030 的顺序解码，返回 (文本, 编码名)。

    注意：GB18030 是 GBK 的超集，先试 GBK 能让报告里的编码名更贴近实际。
    """
    if not raw:
        return "", "utf-8"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    for encoding in ("utf-8", "gbk", "gb18030"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    # 最后兜底：尽量保留可读内容，不因为个别脏字节直接失败
    return raw.decode("utf-8", errors="ignore"), "utf-8(ignore)"


# ---------------------------------------------------------------------------
# 文件类型判断
# ---------------------------------------------------------------------------
def _guess_extension(raw: bytes, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix in SUPPORTED_EXTENSIONS:
        return suffix
    if suffix and suffix not in SUPPORTED_EXTENSIONS:
        raise ParseError(
            "UNSUPPORTED_TYPE",
            f"暂不支持的文件类型：{suffix}（支持 txt/md/pdf/docx/xlsx/csv）",
        )
    # 没有扩展名时按文件头猜测
    if raw.startswith(b"%PDF"):
        return ".pdf"
    if raw.startswith(b"PK\x03\x04"):
        head = raw[:8192]
        if b"word/" in head:
            return ".docx"
        if b"xl/" in head:
            return ".xlsx"
    # 纯文本兜底
    sample = raw[:2048]
    if b"\x00" not in sample:
        return ".txt"
    raise ParseError("UNSUPPORTED_TYPE", "无法识别文件类型（文件名缺少扩展名且不是文本文件）")


def _normalize(raw_text: str) -> str:
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# 各类型解析
# ---------------------------------------------------------------------------
def _parse_plain_text(raw: bytes) -> Tuple[str, str]:
    return decode_text(raw)


def _parse_pdf(raw: bytes) -> Tuple[str, str]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise ParseError("PARSE_ERROR", f"缺少 pypdf 依赖，无法解析 PDF：{exc}") from exc
    try:
        reader = PdfReader(io.BytesIO(raw))
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception as exc:
                raise ParseError("PARSE_ERROR", "PDF 已加密，无法解析") from exc
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                pages.append("")
        text = "\n\n".join(pages)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("PARSE_ERROR", f"PDF 解析失败：{exc}") from exc
    if not text.strip():
        raise ParseError("EMPTY_TEXT", "PDF 未提取到文本（可能是扫描件/图片型 PDF）")
    return text, "pdf"


def _parse_docx(raw: bytes) -> Tuple[str, str]:
    try:
        import docx  # python-docx
    except ImportError as exc:  # pragma: no cover
        raise ParseError("PARSE_ERROR", f"缺少 python-docx 依赖，无法解析 docx：{exc}") from exc
    try:
        document = docx.Document(io.BytesIO(raw))
        parts = []
        for paragraph in document.paragraphs:
            text = (paragraph.text or "").strip()
            if text:
                parts.append(text)
        for table in document.tables:
            for row in table.rows:
                cells = [(cell.text or "").strip() for cell in row.cells]
                line = " | ".join(cell for cell in cells if cell)
                if line:
                    parts.append(line)
        text = "\n".join(parts)
    except Exception as exc:
        raise ParseError("PARSE_ERROR", f"docx 解析失败（文件可能损坏）：{exc}") from exc
    if not text.strip():
        raise ParseError("EMPTY_TEXT", "docx 中未提取到文本内容")
    return text, "docx"


def _parse_xlsx(raw: bytes) -> Tuple[str, str]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise ParseError("PARSE_ERROR", f"缺少 openpyxl 依赖，无法解析 xlsx：{exc}") from exc
    try:
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        lines = []
        for sheet in workbook.worksheets:
            lines.append(f"# Sheet: {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                cells = [str(cell).strip() for cell in row if cell not in (None, "")]
                if cells:
                    lines.append(" | ".join(cells))
        workbook.close()
        text = "\n".join(lines)
    except Exception as exc:
        raise ParseError("PARSE_ERROR", f"xlsx 解析失败（文件可能损坏）：{exc}") from exc
    if not text.strip():
        raise ParseError("EMPTY_TEXT", "xlsx 中未提取到文本内容")
    return text, "xlsx"


def _parse_csv(raw: bytes) -> Tuple[str, str]:
    text, encoding = decode_text(raw)
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except Exception:
        # CSV 解析失败时退化为纯文本
        return text, encoding
    lines = []
    for row in rows:
        cells = [cell.strip() for cell in row if cell and cell.strip()]
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join(lines), f"csv/{encoding}"


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------
def parse_document(raw: bytes, filename: str = "") -> Dict[str, object]:
    """解析文档并返回 {text, ext, encoding, filename}。

    Raises:
        ParseError: UNSUPPORTED_TYPE / EMPTY_TEXT / PARSE_ERROR
    """
    filename = (filename or "").strip()
    if not raw:
        raise ParseError("EMPTY_TEXT", "上传文件为空")
    extension = _guess_extension(raw, filename)

    if extension == ".pdf":
        text, encoding = _parse_pdf(raw)
    elif extension == ".docx":
        text, encoding = _parse_docx(raw)
    elif extension == ".xlsx":
        text, encoding = _parse_xlsx(raw)
    elif extension == ".csv":
        text, encoding = _parse_csv(raw)
    else:
        text, encoding = _parse_plain_text(raw)

    text = _normalize(text)
    if not text.strip():
        raise ParseError("EMPTY_TEXT", "文件中未提取到有效文本内容")

    return {
        "text": text,
        "ext": extension,
        "encoding": encoding,
        "filename": filename or f"upload{extension}",
    }
