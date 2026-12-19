#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4.14 日志分析脚本：解析后端 ACCESS 日志与 WARN/ERROR 日志，输出中文运维报表。

背景：
    be-core-dev 新增的 AccessLogFilter 对每个进入 Controller 的 HTTP 请求输出一行：
        ACCESS method=GET uri=/dashboard/screen status=200 costMs=37
    经 Log4j2 pattern 输出后，整行形如：
        2026-12-19 08:42:10.123 INFO  [a1b2c3d4e5f60718] c.n.p.filter.AccessLogFilter - ACCESS method=GET uri=... status=200 costMs=37
    本脚本兼容：
        - docker compose logs 导出的行（带 "backend-a-1  | " 前缀）；
        - 应用直接落盘的 logs/pmf-wms.log（无前缀）；
        - 无 traceId（[]）或 traceId 不在标准位置的行（宽松提取行内第一个 [16位hex]）；
        - .gz 轮转日志、UTF-8（带/不带 BOM）、UTF-16、GB18030 编码。

用法（Windows 项目根目录或 WSL 均可，仅用 Python 标准库）：
    # 1) 从容器导出日志（在 WSL 里执行，输出到 Windows 目录）
    wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose logs --no-color backend-a backend-b > deploy/log-analysis/logs-backend.txt"
    # 2) 分析
    python deploy/log-analysis/analyze_logs.py --input deploy/log-analysis/logs-backend.txt --out deploy/log-analysis/report.txt
    # 也可直接分析多个文件（backend-a + backend-b 分开导出）或 logs/pmf-wms.log / *.log.gz
    python deploy/log-analysis/analyze_logs.py --input a.log b.log --out report.txt --json-out report.json

输出内容：
    总请求数、成功/失败数、状态码分布、QPS 估算、平均/P50/P95/P99/Max 耗时、
    按 URI 统计（次数/失败/平均/P95/Max）、Top10 慢请求（含 traceId/时间/uri）、
    按小时请求量、WARN/ERROR 行数、Top 错误、异常类型 Top、错误日志关联请求、结论建议。

退出码：0 成功（即使没有 ACCESS 行也会输出 WARN/ERROR 统计并提示）；2 参数/输入错误。
"""
import argparse
import glob
import gzip
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- #
# 正则与常量
# --------------------------------------------------------------------------- #
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# docker compose logs 前缀：如 "backend-a-1  | "、"backend-b-1  | "
DOCKER_PREFIX_RE = re.compile(r"^[A-Za-z0-9_.\-]+\s+\|\s?")
# Log4j2 统一 pattern：%d{yyyy-MM-dd HH:mm:ss.SSS} %-5level [%X{traceId}] %logger{36} - %msg%n
LOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?(?:Z|[+-]\d{2}:?\d{2})?)"
    r"\s+(?P<level>TRACE|DEBUG|INFO|WARN|ERROR|FATAL)"
    r"\s+\[(?P<trace>[^\]]*)\]"
    r"\s+(?P<logger>\S+)"
    r"\s+-\s+(?P<msg>.*)$"
)
# 兜底 pattern：时间戳 + 级别 + 任意剩余内容（如 Spring Boot 默认控制台格式）
LOG_ALT_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?(?:Z|[+-]\d{2}:?\d{2})?)"
    r"\s+(?P<level>TRACE|DEBUG|INFO|WARN|ERROR|FATAL)\s+(?P<rest>.*)$"
)
TRACE_IN_LINE_RE = re.compile(r"\[([0-9a-fA-F]{16})\]")
ACCESS_RE = re.compile(r"\bACCESS\b(?P<rest>.*)$")
KV_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)")
# 异常行（堆栈第一行 / Caused by）：java.lang.NullPointerException: xxx
EXCEPTION_RE = re.compile(
    r"^(?:Caused by:\s*)?(?P<exc>[A-Za-z_$][\w.$]*(?:Exception|Error|Throwable))(?::\s*(?P<detail>.*))?$"
)
# URI 中的动态数字段（仅用于可选 --normalize-uri，默认不启用）
NUM_SEG_RE = re.compile(r"/\d+(?=/|$)")
TIME_FMT = "%Y-%m-%d %H:%M:%S"
TZ_CN = timezone(timedelta(hours=8))


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def _bootstrap_stdout() -> None:
    """Windows 控制台重定向时尽量以 UTF-8 输出中文。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def parse_timestamp(text: str) -> Optional[datetime]:
    """解析日志时间戳为 naive datetime（Asia/Shanghai 本地时间）。"""
    if not text:
        return None
    value = text.strip().replace(",", ".")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    # 处理 +0800 -> +08:00
    value = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value)
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
            try:
                dt = datetime.strptime(value, fmt)
                break
            except ValueError:
                dt = None
        if dt is None:
            return None
    # 带时区的时间统一换算到东八区，并按本地墙上时间分组（与日志里其它行一致）
    if dt.tzinfo is not None:
        dt = dt.astimezone(TZ_CN).replace(tzinfo=None)
    return dt


def percentile(values: Sequence[float], p: float) -> Optional[float]:
    """线性插值百分位（与 numpy 默认一致）；p 取 0~1。"""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (len(ordered) - 1) * p
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return float(ordered[lo])
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo))


def fmt_num(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "-"
    return ("{:.%df}" % digits).format(value)


def fmt_ms(value: Optional[float]) -> str:
    return "-" if value is None else ("{:.2f}".format(value))


def fmt_int(value: int) -> str:
    return "{:,}".format(int(value))


def normalize_message(msg: str, max_len: int = 150) -> str:
    """把动态 ID/数字归一化，便于对同类错误聚合计数。"""
    text = (msg or "").strip()
    text = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", "<uuid>", text)
    text = re.sub(r"\b[0-9a-fA-F]{16,}\b", "<id>", text)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?\b", "<time>", text)
    text = re.sub(r"\b\d+(?:\.\d+)?\b", "<n>", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1] + "…"
    return text


def decode_bytes(raw: bytes) -> str:
    """按 BOM/内容猜测编码：UTF-8(-SIG) → UTF-16 → GB18030。"""
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("gb18030", errors="replace")


def read_log_lines(path: Path) -> List[str]:
    """读取日志文件（支持 .gz、UTF-8/UTF-16/GB18030），返回去掉行尾换行符的行列表。"""
    if path.suffix.lower() == ".gz":
        with gzip.open(str(path), "rb") as fh:
            raw = fh.read()
    else:
        with path.open("rb") as fh:
            raw = fh.read()
    text = decode_bytes(raw)
    return [line.rstrip("\r\n") for line in text.splitlines()]


def expand_inputs(inputs: Sequence[str]) -> List[Path]:
    """展开 --input：支持文件、目录、通配符；目录内取所有常规文件（按名称排序）。"""
    result: List[Path] = []
    seen = set()
    for item in inputs:
        candidates: List[Path] = []
        if any(ch in item for ch in "*?["):
            candidates = [Path(p) for p in sorted(glob.glob(item, recursive=True))]
        else:
            p = Path(item)
            if p.is_dir():
                candidates = sorted([c for c in p.iterdir() if c.is_file()])
            elif p.is_file():
                candidates = [p]
            else:
                raise FileNotFoundError("输入不存在：%s" % item)
        for c in candidates:
            key = str(c.resolve())
            if key not in seen:
                seen.add(key)
                result.append(c)
    if not result:
        raise FileNotFoundError("没有找到任何可分析的日志文件")
    return result


# --------------------------------------------------------------------------- #
# 日志解析
# --------------------------------------------------------------------------- #
def parse_lines(lines: Iterable[str], source: str) -> Dict[str, Any]:
    """解析单个文件的日志行，返回 ACCESS 记录、级别计数、错误/告警聚合等。"""
    accesses: List[Dict[str, Any]] = []
    levels = Counter()
    error_counter: Counter = Counter()       # 归一化 ERROR/FATAL 消息 -> 次数
    error_samples: Dict[str, Dict[str, Any]] = {}
    warn_counter: Counter = Counter()
    warn_samples: Dict[str, Dict[str, Any]] = {}
    exception_counter: Counter = Counter()   # 异常类型（堆栈/Caused by）-> 次数
    error_trace_counter: Counter = Counter()  # ERROR 日志的 traceId -> 次数
    stack_lines = 0
    malformed_access = 0
    malformed_samples: List[str] = []
    last_level: Optional[str] = None
    last_trace: str = ""
    last_context: Optional[Dict[str, Any]] = None

    for lineno, raw_line in enumerate(lines, 1):
        line = ANSI_RE.sub("", raw_line).rstrip("\r")
        if not line.strip():
            continue
        line = DOCKER_PREFIX_RE.sub("", line, count=1)

        match = LOG_RE.match(line)
        if match:
            ts = parse_timestamp(match.group("ts"))
            level = match.group("level").upper()
            trace_raw = (match.group("trace") or "").strip()
            trace_match = TRACE_IN_LINE_RE.search("[" + trace_raw + "]") if trace_raw else None
            trace = trace_match.group(1) if trace_match else ""
            if not trace:
                inline = TRACE_IN_LINE_RE.search(line)
                trace = inline.group(1) if inline else ""
            logger = match.group("logger")
            msg = match.group("msg")
        else:
            alt = LOG_ALT_RE.match(line)
            if alt:
                ts = parse_timestamp(alt.group("ts"))
                level = alt.group("level").upper()
                rest = alt.group("rest")
                trace_match = TRACE_IN_LINE_RE.search(line)
                trace = trace_match.group(1) if trace_match else ""
                # 尝试从剩余内容拆出 "logger - msg"；拆不出就把剩余内容整体当消息
                body = rest
                m_body = re.match(r"^\[[^\]]*\]\s+(?P<logger>\S+)\s+-\s+(?P<msg>.*)$", rest)
                if m_body:
                    logger = m_body.group("logger")
                    msg = m_body.group("msg")
                else:
                    m_body2 = re.match(r"^(?P<logger>\S+)\s+-\s+(?P<msg>.*)$", rest)
                    if m_body2:
                        logger = m_body2.group("logger")
                        msg = m_body2.group("msg")
                    else:
                        logger = ""
                        msg = body
            else:
                # 非结构化行：可能是异常堆栈续行 / Caused by / 启动脚本输出
                stripped = line.strip()
                if last_context is not None:
                    stack_lines += 1
                    exc_match = EXCEPTION_RE.match(stripped)
                    if exc_match:
                        exc_name = exc_match.group("exc")
                        detail = normalize_message(exc_match.group("detail") or "", 100)
                        signature = exc_name + (": " + detail if detail else "")
                        exception_counter[signature] += 1
                        if last_context.get("level") in ("ERROR", "FATAL"):
                            trace = last_context.get("trace") or ""
                            if trace:
                                error_trace_counter[trace] += 1
                    if stripped.startswith("Caused by:") and last_context.get("level") in ("ERROR", "FATAL"):
                        # Caused by 头已计入 exception_counter；这里不重复计 ERROR 消息
                        pass
                continue

        if ts is None:
            ts = None
        levels[level] += 1
        last_level = level
        last_trace = trace
        last_context = {"level": level, "trace": trace, "logger": logger, "ts": ts, "msg": msg}

        # ---------- ACCESS 行 ----------
        access_match = ACCESS_RE.search(msg)
        if access_match:
            fields: Dict[str, str] = {}
            for key, value in KV_RE.findall(access_match.group("rest") or ""):
                fields[key] = value
            method = fields.get("method", fields.get("Method", "")).upper()
            uri = fields.get("uri", fields.get("URI", ""))
            status_text = fields.get("status", fields.get("Status", ""))
            cost_text = (
                fields.get("costMs")
                or fields.get("costms")
                or fields.get("cost_ms")
                or fields.get("cost")
                or fields.get("elapsedMs")
                or ""
            )
            try:
                status = int(float(status_text))
            except Exception:
                status = -1
            try:
                cost_ms = float(cost_text)
            except Exception:
                cost_ms = None
            if not uri or status < 0 or cost_ms is None:
                malformed_access += 1
                if len(malformed_samples) < 5:
                    malformed_samples.append("第 %d 行：%s" % (lineno, msg[:160]))
                continue
            accesses.append({
                "source": source,
                "line": lineno,
                "ts": ts,
                "trace": trace,
                "method": method or "?",
                "uri": uri,
                "status": status,
                "costMs": cost_ms,
                "logger": logger,
            })
            continue

        # ---------- WARN / ERROR 日志 ----------
        if level == "WARN":
            key = normalize_message(msg)
            warn_counter[key] += 1
            if key not in warn_samples:
                warn_samples[key] = {"sample": msg.strip()[:200], "logger": logger, "trace": trace, "ts": ts}
        elif level in ("ERROR", "FATAL"):
            key = normalize_message(msg)
            error_counter[key] += 1
            if key not in error_samples:
                error_samples[key] = {"sample": msg.strip()[:200], "logger": logger, "trace": trace, "ts": ts}
            if trace:
                error_trace_counter[trace] += 1

    return {
        "source": source,
        "accesses": accesses,
        "levels": levels,
        "error_counter": error_counter,
        "error_samples": error_samples,
        "warn_counter": warn_counter,
        "warn_samples": warn_samples,
        "exception_counter": exception_counter,
        "error_trace_counter": error_trace_counter,
        "stack_lines": stack_lines,
        "malformed_access": malformed_access,
        "malformed_samples": malformed_samples,
    }


# --------------------------------------------------------------------------- #
# 汇总分析
# --------------------------------------------------------------------------- #
def aggregate(parsed_files: List[Dict[str, Any]], top_n: int = 10, normalize_uri: bool = False) -> Dict[str, Any]:
    accesses: List[Dict[str, Any]] = []
    levels = Counter()
    error_counter: Counter = Counter()
    error_samples: Dict[str, Dict[str, Any]] = {}
    warn_counter: Counter = Counter()
    warn_samples: Dict[str, Dict[str, Any]] = {}
    exception_counter: Counter = Counter()
    error_trace_counter: Counter = Counter()
    stack_lines = 0
    malformed_access = 0
    malformed_samples: List[str] = []

    for item in parsed_files:
        accesses.extend(item["accesses"])
        levels.update(item["levels"])
        error_counter.update(item["error_counter"])
        warn_counter.update(item["warn_counter"])
        exception_counter.update(item["exception_counter"])
        error_trace_counter.update(item["error_trace_counter"])
        stack_lines += item["stack_lines"]
        malformed_access += item["malformed_access"]
        malformed_samples.extend(item["malformed_samples"])
        for key, value in item["error_samples"].items():
            error_samples.setdefault(key, value)
        for key, value in item["warn_samples"].items():
            warn_samples.setdefault(key, value)
        for access in item["accesses"]:
            if normalize_uri:
                access["uri"] = NUM_SEG_RE.sub("/{id}", access["uri"])

    # 排序：按时间（无时间戳的放最后），保持稳定
    accesses.sort(key=lambda a: (a["ts"] is None, a["ts"] or datetime.min))

    total = len(accesses)
    failures = [a for a in accesses if a["status"] >= 400 or a["status"] == 0]
    successes = total - len(failures)
    costs = [float(a["costMs"]) for a in accesses]
    timestamps = [a["ts"] for a in accesses if a["ts"] is not None]
    time_min = min(timestamps) if timestamps else None
    time_max = max(timestamps) if timestamps else None
    span_seconds = (time_max - time_min).total_seconds() if timestamps else 0.0
    qps = None
    if total and timestamps:
        qps = total / max(span_seconds, 1.0)

    # 状态码分布
    status_counter = Counter(a["status"] for a in accesses)
    class_counter = Counter()
    for status in status_counter:
        if status == 0:
            class_counter["其他/未记录"] += status_counter[status]
        else:
            class_counter["%dxx" % (status // 100)] += status_counter[status]

    # 按 URI 统计
    uri_groups: Dict[str, Dict[str, Any]] = {}
    for a in accesses:
        group = uri_groups.get(a["uri"])
        if group is None:
            group = {
                "uri": a["uri"],
                "count": 0,
                "fail": 0,
                "costs": [],
                "methods": Counter(),
                "statuses": Counter(),
            }
            uri_groups[a["uri"]] = group
        group["count"] += 1
        if a["status"] >= 400 or a["status"] == 0:
            group["fail"] += 1
        group["costs"].append(float(a["costMs"]))
        group["methods"][a["method"]] += 1
        group["statuses"][a["status"]] += 1

    uri_stats: List[Dict[str, Any]] = []
    for group in uri_groups.values():
        costs_g = group["costs"]
        uri_stats.append({
            "uri": group["uri"],
            "count": group["count"],
            "fail": group["fail"],
            "avgMs": sum(costs_g) / len(costs_g) if costs_g else None,
            "p50Ms": percentile(costs_g, 0.50),
            "p95Ms": percentile(costs_g, 0.95),
            "maxMs": max(costs_g) if costs_g else None,
            "methods": "/".join("%s(%d)" % (m, c) for m, c in group["methods"].most_common()),
            "statuses": dict(group["statuses"]),
        })
    uri_stats.sort(key=lambda x: (-x["count"], -(x["avgMs"] or 0), x["uri"]))
    slow_uri_stats = sorted(uri_stats, key=lambda x: (-(x["p95Ms"] or 0), -x["count"]))

    # Top 慢请求
    slow_sorted = sorted(accesses, key=lambda a: (-float(a["costMs"]), a["ts"] or datetime.min))
    top_slow = [
        {
            "rank": idx + 1,
            "costMs": round(float(a["costMs"]), 2),
            "time": a["ts"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] if a["ts"] else "-",
            "traceId": a["trace"] or "-",
            "method": a["method"],
            "status": a["status"],
            "uri": a["uri"],
            "source": a["source"],
        }
        for idx, a in enumerate(slow_sorted[:top_n])
    ]

    # 按小时请求量（补齐中间空小时；跨度超过 168 小时则只列有数据的小时）
    hourly_map: Dict[datetime, Dict[str, Any]] = {}
    for a in accesses:
        if a["ts"] is None:
            continue
        hour = a["ts"].replace(minute=0, second=0, microsecond=0)
        bucket = hourly_map.get(hour)
        if bucket is None:
            bucket = {"count": 0, "fail": 0, "costs": []}
            hourly_map[hour] = bucket
        bucket["count"] += 1
        if a["status"] >= 400 or a["status"] == 0:
            bucket["fail"] += 1
        bucket["costs"].append(float(a["costMs"]))
    hourly: List[Dict[str, Any]] = []
    if hourly_map:
        start_hour = min(hourly_map.keys())
        end_hour = max(hourly_map.keys())
        hours_span = int((end_hour - start_hour).total_seconds() // 3600) + 1
        cursor = start_hour
        while cursor <= end_hour:
            bucket = hourly_map.get(cursor)
            if bucket is not None or hours_span <= 168:
                costs_h = bucket["costs"] if bucket else []
                hourly.append({
                    "hour": cursor.strftime("%Y-%m-%d %H:00"),
                    "count": bucket["count"] if bucket else 0,
                    "fail": bucket["fail"] if bucket else 0,
                    "avgMs": (sum(costs_h) / len(costs_h)) if costs_h else None,
                    "p95Ms": percentile(costs_h, 0.95),
                })
            cursor += timedelta(hours=1)
    peak_hour = max(hourly, key=lambda h: h["count"]) if hourly else None

    # 失败状态码 / 失败 URI
    fail_status_counter = Counter(a["status"] for a in failures)
    fail_uri_counter = Counter(a["uri"] for a in failures)

    # ERROR 日志关联的 ACCESS 请求
    access_by_trace: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in accesses:
        if a["trace"]:
            access_by_trace[a["trace"]].append(a)
    error_trace_rows: List[Dict[str, Any]] = []
    error_logs_without_access = 0
    for trace, err_count in error_trace_counter.items():
        linked = access_by_trace.get(trace)
        if not linked:
            error_logs_without_access += err_count
            continue
        for a in linked:
            error_trace_rows.append({
                "traceId": trace,
                "errorLogLines": err_count,
                "time": a["ts"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] if a["ts"] else "-",
                "status": a["status"],
                "costMs": round(float(a["costMs"]), 2),
                "method": a["method"],
                "uri": a["uri"],
            })
    error_trace_rows.sort(key=lambda r: (-r["costMs"], -r["errorLogLines"], r["traceId"]))
    error_trace_rows = error_trace_rows[:top_n]

    def top_counter(counter: Counter, samples: Dict[str, Dict[str, Any]], limit: int = 10) -> List[Dict[str, Any]]:
        rows = []
        for key, count in counter.most_common(limit):
            sample = samples.get(key, {})
            rows.append({
                "key": key,
                "count": count,
                "sample": sample.get("sample", key),
                "logger": sample.get("logger", ""),
                "traceId": sample.get("trace", ""),
                "time": sample["ts"].strftime("%Y-%m-%d %H:%M:%S") if sample.get("ts") else "-",
            })
        return rows

    return {
        "total": total,
        "success": successes,
        "fail": len(failures),
        "failRate": (len(failures) / total * 100.0) if total else None,
        "statusCounter": status_counter,
        "classCounter": class_counter,
        "latency": {
            "avgMs": (sum(costs) / len(costs)) if costs else None,
            "p50Ms": percentile(costs, 0.50),
            "p95Ms": percentile(costs, 0.95),
            "p99Ms": percentile(costs, 0.99),
            "maxMs": max(costs) if costs else None,
            "minMs": min(costs) if costs else None,
        },
        "timeMin": time_min,
        "timeMax": time_max,
        "spanSeconds": span_seconds,
        "qps": qps,
        "uriStats": uri_stats,
        "slowUriStats": slow_uri_stats,
        "topSlow": top_slow,
        "hourly": hourly,
        "peakHour": peak_hour,
        "levels": levels,
        "warnCount": levels.get("WARN", 0),
        "errorCount": levels.get("ERROR", 0) + levels.get("FATAL", 0),
        "stackLines": stack_lines,
        "topErrors": top_counter(error_counter, error_samples, top_n),
        "topWarnings": top_counter(warn_counter, warn_samples, top_n),
        "topExceptions": [{"exception": key, "count": count} for key, count in exception_counter.most_common(top_n)],
        "errorTraces": error_trace_rows,
        "errorLogsWithoutAccess": error_logs_without_access,
        "failStatusCounter": fail_status_counter,
        "failUriCounter": fail_uri_counter,
        "malformedAccess": malformed_access,
        "malformedSamples": malformed_samples[:5],
        "accesses": accesses,
    }


# --------------------------------------------------------------------------- #
# 报表生成（中文可读文本）
# --------------------------------------------------------------------------- #
def build_report(
    result: Dict[str, Any],
    files: List[Path],
    file_line_counts: Dict[str, int],
    top_n: int = 10,
    normalize_uri: bool = False,
) -> str:
    lines: List[str] = []
    add = lines.append
    bar = "=" * 88

    add(bar)
    add("PMF_WMS 后端访问日志分析报告（4.14 日志分析）")
    add("生成时间：%s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    add("输入文件：%d 个，共 %s 行" % (len(files), fmt_int(sum(file_line_counts.values()))))
    for path in files:
        add("  - %s（%s 行）" % (path, fmt_int(file_line_counts.get(str(path), 0))))
    if normalize_uri:
        add("URI 统计已开启归一化：数字路径段替换为 {id}")
    add(bar)

    # ---------------- 一、总览 ----------------
    add("")
    add("一、总览")
    add("-" * 88)
    add("  ACCESS 请求总数：%s（成功 %s / 失败 %s，失败率 %s）"
        % (fmt_int(result["total"]), fmt_int(result["success"]), fmt_int(result["fail"]),
           (fmt_num(result["failRate"]) + "%") if result["failRate"] is not None else "-"))
    if result["total"] == 0:
        add("  [!] 未解析到 ACCESS 行：请确认后端已加入 AccessLogFilter 并重新构建镜像；")
        add("      容器日志导出命令（WSL）：docker compose logs --no-color backend-a backend-b > deploy/log-analysis/logs-backend.txt")
        add("      应用日志文件通常位于容器内 /app/logs/pmf-wms.log（或 backend/PMF/logs/pmf-wms.log）。")
    if result["timeMin"] and result["timeMax"]:
        add("  时间范围：%s ~ %s（观测跨度 %.2f 秒）"
            % (result["timeMin"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
               result["timeMax"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
               result["spanSeconds"]))
        add("  QPS 估算：%s req/s（= 请求总数 / 观测跨度；跨度不足 1 秒时按 1 秒计）"
            % (fmt_num(result["qps"]) if result["qps"] is not None else "-"))
    elif result["total"]:
        add("  时间范围：日志行缺少可解析时间戳，无法估算 QPS")
    if result["total"]:
        add("  状态码分布：%s"
            % "，".join("%s=%s" % (code, fmt_int(count)) for code, count in sorted(result["statusCounter"].items())))
        add("  状态码大类：%s"
            % "，".join("%s=%s" % (cls, fmt_int(count)) for cls, count in sorted(result["classCounter"].items())))
    add("  日志级别行数：WARN=%s，ERROR/FATAL=%s（另有异常堆栈续行 %s 行）"
        % (fmt_int(result["warnCount"]), fmt_int(result["errorCount"]), fmt_int(result["stackLines"])))
    add("  口径说明：失败率只统计 ACCESS 行 HTTP status>=400 的请求；后端 GlobalExceptionHandler 会把部分业务/参数异常"
        "转成 HTTP 200 + body.code（如 500/400/403），这类请求不计入失败率，需结合 ERROR/WARN 日志与 traceId 归并（见第六节）；"
        "JWT 鉴权失败请求不产生 ACCESS 行，只产生 WARN 日志；WebSocket 握手（101）与 SSE 异步请求按一次 ACCESS 计入。")
    if result["malformedAccess"]:
        add("  [!] ACCESS 行字段缺失/无法解析：%s 行（已跳过，示例：%s）"
            % (result["malformedAccess"], result["malformedSamples"][0] if result["malformedSamples"] else ""))

    # ---------------- 二、耗时 ----------------
    add("")
    add("二、耗时统计（单位 ms；基于已解析的 ACCESS 行，含失败请求）")
    add("-" * 88)
    lat = result["latency"]
    add("  平均 = %s | P50 = %s | P95 = %s | P99 = %s | Max = %s | Min = %s"
        % (fmt_ms(lat["avgMs"]), fmt_ms(lat["p50Ms"]), fmt_ms(lat["p95Ms"]), fmt_ms(lat["p99Ms"]),
           fmt_ms(lat["maxMs"]), fmt_ms(lat["minMs"])))
    add("  说明：百分位按线性插值计算；%s" % ("含全部 ACCESS 请求" if result["fail"] else "本轮无失败请求"))
    if result["fail"]:
        fail_costs = [float(a["costMs"]) for a in result["accesses"] if a["status"] >= 400 or a["status"] == 0]
        ok_costs = [float(a["costMs"]) for a in result["accesses"] if not (a["status"] >= 400 or a["status"] == 0)]
        add("  其中成功请求：平均 %s / P95 %s / Max %s；失败请求：平均 %s / P95 %s"
            % (fmt_ms(sum(ok_costs) / len(ok_costs) if ok_costs else None),
               fmt_ms(percentile(ok_costs, 0.95)), fmt_ms(max(ok_costs) if ok_costs else None),
               fmt_ms(sum(fail_costs) / len(fail_costs) if fail_costs else None),
               fmt_ms(percentile(fail_costs, 0.95))))

    # ---------------- 三、按 URI ----------------
    add("")
    add("三、按 URI 统计（按请求次数降序；最多列出全部 URI）")
    add("-" * 88)
    if result["uriStats"]:
        add("  %-4s %8s %6s %9s %9s %9s  %-12s %s" % ("#", "次数", "失败", "平均ms", "P95ms", "Maxms", "方法", "URI"))
        for idx, stat in enumerate(result["uriStats"], 1):
            add("  %-4d %8s %6s %9s %9s %9s  %-12s %s"
                % (idx, fmt_int(stat["count"]), fmt_int(stat["fail"]), fmt_ms(stat["avgMs"]),
                   fmt_ms(stat["p95Ms"]), fmt_ms(stat["maxMs"]), stat["methods"], stat["uri"]))
    else:
        add("  （无 ACCESS 数据）")

    # ---------------- 四、Top 慢请求 ----------------
    add("")
    add("四、Top%d 慢请求（按 costMs 降序；含 traceId / 时间 / URI）" % top_n)
    add("-" * 88)
    if result["topSlow"]:
        add("  %-4s %9s  %-23s  %-16s %-6s %-5s %s" % ("#", "耗时ms", "时间", "traceId", "方法", "状态", "URI"))
        for row in result["topSlow"]:
            add("  %-4d %9s  %-23s  %-16s %-6s %-5s %s"
                % (row["rank"], fmt_ms(row["costMs"]), row["time"], row["traceId"], row["method"], row["status"], row["uri"]))
        add("  提示：按 traceId 可在原始日志中检索该请求的完整链路（JWT 鉴权 / SQL / 业务日志）。")
    else:
        add("  （无 ACCESS 数据）")

    # ---------------- 五、按小时 ----------------
    add("")
    add("五、按小时请求量")
    add("-" * 88)
    if result["hourly"]:
        max_count = max(h["count"] for h in result["hourly"]) or 1
        add("  %-18s %8s %6s %8s %9s %9s  %s" % ("小时", "请求数", "失败", "平均ms", "P95ms", "", "请求量"))
        for row in result["hourly"]:
            bar_len = int(round(row["count"] / max_count * 30)) if row["count"] else 0
            add("  %-18s %8s %6s %8s %9s %9s  %s"
                % (row["hour"], fmt_int(row["count"]), fmt_int(row["fail"]), fmt_ms(row["avgMs"]),
                   fmt_ms(row["p95Ms"]), "", "#" * bar_len))
        if result["peakHour"]:
            add("  流量峰值小时：%s（%s 次请求）" % (result["peakHour"]["hour"], fmt_int(result["peakHour"]["count"])))
        if result["timeMin"] and result["timeMax"] and result["spanSeconds"] > 86400:
            add("  提示：日志跨多天时 QPS 为整段平均；压测 QPS 建议只传入压测时间段的日志。")
    else:
        add("  （无可解析时间戳的 ACCESS 数据）")

    # ---------------- 六、WARN/ERROR ----------------
    add("")
    add("六、告警与错误")
    add("-" * 88)
    add("  6.1 ACCESS 失败请求")
    if result["fail"]:
        add("    失败状态码：%s"
            % "，".join("%s=%s" % (code, fmt_int(count)) for code, count in sorted(result["failStatusCounter"].items())))
        add("    失败最多的 URI：%s"
            % "，".join("%s(%s)" % (uri, fmt_int(count)) for uri, count in result["failUriCounter"].most_common(5)))
        add("    失败率最高的 URI（请求数>=1）：%s"
            % "，".join("%s(%.1f%%)" % (s["uri"], s["fail"] / s["count"] * 100.0)
                       for s in sorted(result["uriStats"], key=lambda x: (-(x["fail"] / x["count"]), -x["count"]))[:5]
                       if s["fail"] > 0))
        add("    提示：JWT 鉴权失败不进入 Controller、没有 ACCESS 行（仅有 WARN，见 6.3）；业务异常若被转成 HTTP 200 + body.code，"
            "需看 6.2/6.5 的 ERROR 日志与 traceId。")
    else:
        add("    无 ACCESS 失败请求（或未解析到 ACCESS 行）")

    add("  6.2 ERROR/FATAL 日志 Top 错误（按归一化消息聚合；共 %s 行）" % fmt_int(result["errorCount"]))
    if result["topErrors"]:
        for idx, row in enumerate(result["topErrors"], 1):
            add("    %2d) 次数=%-4s 级别=ERROR  logger=%s" % (idx, fmt_int(row["count"]), row["logger"] or "-"))
            add("        消息：%s" % row["sample"])
            add("        时间：%s  traceId：%s" % (row["time"], row["traceId"] or "-"))
    else:
        add("    （无 ERROR/FATAL 日志）")

    add("  6.3 WARN 日志 Top（共 %s 行）" % fmt_int(result["warnCount"]))
    if result["topWarnings"]:
        for idx, row in enumerate(result["topWarnings"], 1):
            add("    %2d) 次数=%-4s logger=%s  消息：%s（示例 traceId=%s）"
                % (idx, fmt_int(row["count"]), row["logger"] or "-", row["sample"], row["traceId"] or "-"))
    else:
        add("    （无 WARN 日志）")

    add("  6.4 异常类型 Top（堆栈首行 / Caused by 聚合；堆栈续行共 %s 行）" % fmt_int(result["stackLines"]))
    if result["topExceptions"]:
        for idx, row in enumerate(result["topExceptions"], 1):
            add("    %2d) 次数=%-4s %s" % (idx, fmt_int(row["count"]), row["exception"]))
    else:
        add("    （未解析到异常类型行）")

    add("  6.5 ERROR 日志关联的请求（通过 traceId 关联 ACCESS；最多 %d 条）" % top_n)
    if result["errorTraces"]:
        add("     %-16s %-23s %-6s %-5s %9s  %s" % ("traceId", "时间", "状态", "方法", "耗时ms", "URI"))
        for row in result["errorTraces"]:
            add("     %-16s %-23s %-6s %-5s %9s  %s"
                % (row["traceId"], row["time"], row["status"], row["method"], fmt_ms(row["costMs"]), row["uri"]))
        add("     提示：status=200 但带 ERROR 日志的请求，多为 GlobalExceptionHandler 捕获的业务异常（HTTP 200 + body.code）；"
            "可按 traceId 在原始日志中查看异常堆栈与业务上下文。")
        if result["errorLogsWithoutAccess"]:
            add("     另有 %s 条 ERROR 日志没有对应的 ACCESS 行（多为 JWT 鉴权失败或过滤器/启动异常，不进入 Controller）。"
                % fmt_int(result["errorLogsWithoutAccess"]))
    elif result["errorCount"]:
        add("     未找到 ERROR 日志与 ACCESS 行共享的 traceId（JWT 鉴权失败请求不会产生 ACCESS 行）。")
    else:
        add("     （无 ERROR 日志）")

    # ---------------- 七、结论与建议 ----------------
    add("")
    add("七、结论与建议（自动生成，仅供排查参考）")
    add("-" * 88)
    insights: List[str] = []
    if result["total"]:
        if result["slowUriStats"]:
            slowest = result["slowUriStats"][0]
            insights.append("P95 最慢 URI：%s（P95=%s ms，平均=%s ms，请求数=%s）；可结合慢 SQL / 缓存命中 / 下游调用排查。"
                            % (slowest["uri"], fmt_ms(slowest["p95Ms"]), fmt_ms(slowest["avgMs"]), fmt_int(slowest["count"])))
        if result["topSlow"]:
            top = result["topSlow"][0]
            insights.append("最慢单请求：%s（%s ms，%s %s，traceId=%s），可按 traceId 检索完整链路日志。"
                            % (top["uri"], fmt_ms(top["costMs"]), top["method"], top["status"], top["traceId"]))
        if result["fail"]:
            worst_status = sorted(result["failStatusCounter"].items(), key=lambda kv: -kv[1])[0]
            worst_uri = result["failUriCounter"].most_common(1)[0]
            insights.append("失败请求 %s 条（失败率 %s%%），主要是 HTTP %s（%s 次），集中在 %s（%s 次）；"
                            "4xx 多为鉴权/参数问题，5xx 需结合 6.2/6.5 排查。"
                            % (fmt_int(result["fail"]), fmt_num(result["failRate"]), worst_status[0],
                               fmt_int(worst_status[1]), worst_uri[0], fmt_int(worst_uri[1])))
        else:
            insights.append("本轮无 ACCESS 失败请求（错误率 0%）。")
        if result["peakHour"]:
            insights.append("流量峰值小时：%s（%s 次请求）；可据此安排压测与缓存预热时间。"
                            % (result["peakHour"]["hour"], fmt_int(result["peakHour"]["count"])))
        if result["qps"] is not None:
            insights.append("平均 QPS ≈ %s req/s（总请求 %s / 观测跨度 %.2f 秒）；峰值 QPS 需结合压测脚本或更细粒度时间窗。"
                            % (fmt_num(result["qps"]), fmt_int(result["total"]), max(result["spanSeconds"], 1.0)))
    else:
        insights.append("当前日志未解析到 ACCESS 行：请确认 AccessLogFilter 已随最新后端镜像生效，再重新导出日志；"
                        "此报告的 WARN/ERROR 部分仍可用于排查启动/鉴权/业务异常。")
    if result["errorCount"]:
        if result["topErrors"]:
            insights.append("ERROR 日志 Top1：%s（%s 次），建议优先定位。"
                            % (result["topErrors"][0]["sample"][:80], fmt_int(result["topErrors"][0]["count"])))
        if result["errorTraces"]:
            insights.append("有 %d 条 ERROR 日志可通过 traceId 关联到具体 ACCESS 请求（见 6.5），适合做故障诊断演练证据。"
                            % len(result["errorTraces"]))
    if result["warnCount"]:
        insights.append("WARN 日志 %s 行，Top1 为 %s（%s 次）。"
                        % (fmt_int(result["warnCount"]),
                           result["topWarnings"][0]["sample"][:70] if result["topWarnings"] else "-",
                           fmt_int(result["topWarnings"][0]["count"]) if result["topWarnings"] else 0))
    for idx, text in enumerate(insights, 1):
        add("  %d) %s" % (idx, text))
    add("")
    add("复现命令：")
    add("  WSL 导出日志：cd <PROJECT_ROOT> && docker compose logs --no-color backend-a backend-b > deploy/log-analysis/logs-backend.txt")
    add("  分析：python deploy/log-analysis/analyze_logs.py --input deploy/log-analysis/logs-backend.txt --out deploy/log-analysis/report.txt")
    add(bar)
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 命令行入口
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="4.14 日志分析：解析 ACCESS 行与 WARN/ERROR 日志，输出中文可读报表（仅用标准库）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python deploy/log-analysis/analyze_logs.py --input deploy/log-analysis/logs-backend.txt --out deploy/log-analysis/report.txt\n"
            "  python deploy/log-analysis/analyze_logs.py --input a.log b.log --json-out report.json\n"
            "  python deploy/log-analysis/analyze_logs.py --input backend/PMF/logs/pmf-wms.log --normalize-uri\n"
        ),
    )
    parser.add_argument("--input", nargs="+", required=True,
                        help="日志文件/目录/通配符（可多个；支持 .gz 与 docker compose logs 导出文本）")
    parser.add_argument("--out", default="", help="把中文报表同时写入该文本文件（UTF-8）")
    parser.add_argument("--json-out", default="", help="可选：把结构化统计结果写入 JSON 文件（便于 ECharts/二次分析）")
    parser.add_argument("--top", type=int, default=10, help="慢请求/URI/错误等榜单条数（默认 10）")
    parser.add_argument("--normalize-uri", action="store_true",
                        help="把 URI 中的数字段归一化为 {id}（如 /goods/1 -> /goods/{id}）；默认不归一化")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    _bootstrap_stdout()
    args = parse_args(argv)
    if args.top <= 0:
        print("[analyze-logs][ERROR] --top 必须为正整数", file=sys.stderr)
        return 2
    try:
        files = expand_inputs(args.input)
    except FileNotFoundError as exc:
        print("[analyze-logs][ERROR] %s" % exc, file=sys.stderr)
        return 2

    parsed_files: List[Dict[str, Any]] = []
    file_line_counts: Dict[str, int] = {}
    for path in files:
        try:
            lines = read_log_lines(path)
        except Exception as exc:
            print("[analyze-logs][ERROR] 读取 %s 失败：%s" % (path, exc), file=sys.stderr)
            return 2
        file_line_counts[str(path)] = len(lines)
        parsed_files.append(parse_lines(lines, str(path)))

    result = aggregate(parsed_files, top_n=args.top, normalize_uri=args.normalize_uri)
    report = build_report(result, files, file_line_counts, top_n=args.top, normalize_uri=args.normalize_uri)
    print(report)

    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(report + "\n", encoding="utf-8")
            print("[analyze-logs] 报告已写入：%s" % out_path.resolve())
        except Exception as exc:
            print("[analyze-logs][ERROR] 写入 --out 失败：%s" % exc, file=sys.stderr)
            return 2

    if args.json_out:
        json_path = Path(args.json_out)
        try:
            json_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "inputs": [str(p) for p in files],
                "total": result["total"],
                "success": result["success"],
                "fail": result["fail"],
                "failRatePct": round(result["failRate"], 2) if result["failRate"] is not None else None,
                "timeRange": {
                    "start": result["timeMin"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] if result["timeMin"] else None,
                    "end": result["timeMax"].strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] if result["timeMax"] else None,
                    "spanSeconds": round(result["spanSeconds"], 3),
                },
                "qps": round(result["qps"], 3) if result["qps"] is not None else None,
                "latencyMs": {k: (round(v, 3) if v is not None else None) for k, v in result["latency"].items()},
                "statusCodes": {str(k): v for k, v in sorted(result["statusCounter"].items())},
                "uriStats": [
                    {
                        "uri": s["uri"], "count": s["count"], "fail": s["fail"],
                        "avgMs": round(s["avgMs"], 3) if s["avgMs"] is not None else None,
                        "p50Ms": round(s["p50Ms"], 3) if s["p50Ms"] is not None else None,
                        "p95Ms": round(s["p95Ms"], 3) if s["p95Ms"] is not None else None,
                        "maxMs": round(s["maxMs"], 3) if s["maxMs"] is not None else None,
                        "methods": s["methods"],
                    }
                    for s in result["uriStats"]
                ],
                "topSlow": result["topSlow"],
                "hourly": [
                    {"hour": h["hour"], "count": h["count"], "fail": h["fail"],
                     "avgMs": round(h["avgMs"], 3) if h["avgMs"] is not None else None,
                     "p95Ms": round(h["p95Ms"], 3) if h["p95Ms"] is not None else None}
                    for h in result["hourly"]
                ],
                "levels": dict(result["levels"]),
                "warnCount": result["warnCount"],
                "errorCount": result["errorCount"],
                "stackLines": result["stackLines"],
                "topErrors": result["topErrors"],
                "topWarnings": result["topWarnings"],
                "topExceptions": result["topExceptions"],
                "errorTraces": result["errorTraces"],
                "failStatusCodes": {str(k): v for k, v in sorted(result["failStatusCounter"].items())},
                "malformedAccess": result["malformedAccess"],
            }
            json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print("[analyze-logs] JSON 统计已写入：%s" % json_path.resolve())
        except Exception as exc:
            print("[analyze-logs][ERROR] 写入 --json-out 失败：%s" % exc, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
