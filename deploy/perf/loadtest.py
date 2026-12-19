#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4.15 性能压测脚本：固定并发 + 固定时长，输出单行 JSON + 中文可读汇总（仅用标准库）。

用途：
    - 优化前后对比：同一台机器、同一组参数各跑一次（--label before / --label after）；
    - 支持 Windows 自带 python 与 WSL python3，无第三方依赖（http.client + threading）；
    - 默认先预热 2 秒（不计入统计），再正式压 --duration 秒，避免首次 JIT/连接/缓存冷启动污染结果；
    - 每个并发 worker 复用 HTTP keep-alive 连接（连接被服务端关闭时自动重连）。

典型用法（Windows 或 WSL 均可）：
    # 1) 默认：压 Nginx 入口的仓库列表（需要登录时加 --token）
    python deploy/perf/loadtest.py --path /api/warehouse/list --concurrency 20 --duration 15 --label before
    # 2) 压免登录大屏接口，并保存 JSON（追加到 jsonl，便于优化前后对比）
    python deploy/perf/loadtest.py --path /api/dashboard/screen --concurrency 50 --duration 30 --label after --json-out deploy/perf/results.jsonl
    # 3) 带登录 token（Authorization: Bearer <token>）
    python deploy/perf/loadtest.py --path /api/inventory/list --token "<JWT>" --concurrency 20 --duration 15
    # 4) POST JSON 场景（如入库创建；注意会真实写库，演示时谨慎）
    python deploy/perf/loadtest.py --method POST --path /api/inbound/create --data '{"...":"..."}' --token "<JWT>"

输出：
    第 1 行：单行 JSON（以 { 开头，字段固定，供脚本/报告读取）；
    随后：中文可读汇总（目标、并发/时长、总请求、QPS、错误数/错误率、平均/P50/P95/P99/Max 毫秒、状态码分布、错误类型）。

统计口径：
    - 错误：HTTP 状态码 >= 400，或网络异常（timeout / connection / other）；
    - 耗时统计包含本轮全部已完成请求（含失败请求的耗时），另附成功请求的平均/P95；
    - QPS = 总请求数 / 实际观测时长（正式阶段，不含预热）；
    - P50/P95/P99 采用线性插值（与 analyze_logs.py、numpy 默认一致）。

退出码：0 压测完成（即使有错误）；2 参数/连接配置错误；130 用户中断。
"""
import argparse
import http.client
import json
import socket
import ssl
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit


# --------------------------------------------------------------------------- #
# 工具函数
# --------------------------------------------------------------------------- #
def _bootstrap_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def percentile(values: Sequence[float], p: float) -> Optional[float]:
    """线性插值百分位（p 取 0~1）。"""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (len(ordered) - 1) * p
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    if lo == hi:
        return float(ordered[lo])
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo))


def _round(value: Optional[float], digits: int = 3) -> Optional[float]:
    return None if value is None else round(float(value), digits)


def _parse_target(base_url: str, path: str) -> Tuple[str, str, int, str, str]:
    """解析目标地址，返回 (scheme, host, port, request_path, full_url)。"""
    base_url = (base_url or "").strip()
    if not base_url:
        raise ValueError("--base-url 不能为空")
    parts = urlsplit(base_url if "://" in base_url else "http://" + base_url)
    scheme = (parts.scheme or "http").lower()
    if scheme not in ("http", "https"):
        raise ValueError("--base-url 只支持 http/https：%s" % base_url)
    host = parts.hostname
    if not host:
        raise ValueError("--base-url 缺少主机名：%s" % base_url)
    port = parts.port or (443 if scheme == "https" else 80)
    base_path = parts.path or ""
    path = (path or "").strip()
    if path.startswith("http://") or path.startswith("https://"):
        raise ValueError("--path 请填写相对路径（如 /api/warehouse/list），不要带协议和主机")
    if not path.startswith("/"):
        path = "/" + path
    request_path = (base_path.rstrip("/") + path) if base_path and base_path != "/" else path
    if parts.query:
        request_path += ("&" if "?" in request_path else "?") + parts.query
    full_url = "%s://%s%s%s" % (scheme, host, "" if port in (80, 443) else ":%d" % port, request_path)
    return scheme, host, int(port), request_path, full_url


def _build_headers(args) -> Dict[str, str]:
    method = args.method.upper()
    headers: Dict[str, str] = {
        "User-Agent": "PMF-WMS-loadtest/1.0",
        "Accept": "application/json, text/plain, */*",
        "Connection": "keep-alive",
    }
    token = (args.token or "").strip()
    if token:
        if token.lower().startswith("bearer "):
            headers["Authorization"] = token
        else:
            headers["Authorization"] = "Bearer " + token
    if args.data is not None:
        headers["Content-Type"] = args.content_type or "application/json"
    if method in ("POST", "PUT", "PATCH") and args.data is None:
        headers["Content-Length"] = "0"
    for item in args.header or []:
        if ":" not in item:
            raise ValueError("--header 格式应为 'Key: Value'：%s" % item)
        key, value = item.split(":", 1)
        headers[key.strip()] = value.strip()
    return headers


# --------------------------------------------------------------------------- #
# 统计与压测执行
# --------------------------------------------------------------------------- #
class PhaseStats:
    """线程安全的阶段统计：耗时列表 + 状态码/错误类型计数。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.latencies: List[float] = []
        self.ok_latencies: List[float] = []
        self.status_counts: Counter = Counter()
        self.error_types: Counter = Counter()
        self.total = 0
        self.success = 0
        self.errors = 0
        self.bytes_read = 0

    def record(self, latency_ms: float, status: Optional[int], error: Optional[str], nbytes: int = 0) -> None:
        is_error = error is not None or status is None or status >= 400
        with self._lock:
            self.total += 1
            self.latencies.append(latency_ms)
            self.bytes_read += nbytes
            if status is not None:
                self.status_counts[status] += 1
            if is_error:
                self.errors += 1
                self.error_types[error or ("http_%dxx" % (status // 100))] += 1
            else:
                self.success += 1
                self.ok_latencies.append(latency_ms)


def _make_connection(scheme: str, host: str, port: int, timeout: float, tls_context):
    if scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=timeout, context=tls_context)
    return http.client.HTTPConnection(host, port, timeout=timeout)


def _worker(
    scheme: str,
    host: str,
    port: int,
    request_path: str,
    method: str,
    headers: Dict[str, str],
    body: Optional[bytes],
    timeout: float,
    end_time: float,
    stats: PhaseStats,
    stop_event: threading.Event,
    tls_context,
) -> None:
    conn = None
    while not stop_event.is_set() and time.monotonic() < end_time:
        started = time.perf_counter()
        status: Optional[int] = None
        error: Optional[str] = None
        nbytes = 0
        try:
            if conn is None:
                conn = _make_connection(scheme, host, port, timeout, tls_context)
            conn.request(method, request_path, body=body, headers=headers)
            response = conn.getresponse()
            payload = response.read()
            status = int(response.status)
            nbytes = len(payload)
            if response.will_close:
                conn.close()
                conn = None
        except (socket.timeout, TimeoutError):
            error = "timeout"
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None
        except (http.client.HTTPException, ConnectionError, OSError):
            error = "connection"
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None
        except Exception:
            error = "other"
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None
        latency_ms = (time.perf_counter() - started) * 1000.0
        stats.record(latency_ms, status, error, nbytes)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def run_phase(
    scheme: str,
    host: str,
    port: int,
    request_path: str,
    method: str,
    headers: Dict[str, str],
    body: Optional[bytes],
    concurrency: int,
    duration: float,
    timeout: float,
    tls_context,
    phase_name: str,
) -> Tuple[PhaseStats, float]:
    """启动 concurrency 个线程持续请求 duration 秒，返回 (统计, 实际耗时秒)。"""
    stats = PhaseStats()
    stop_event = threading.Event()
    start = time.monotonic()
    end_time = start + duration
    threads: List[threading.Thread] = []
    for idx in range(concurrency):
        thread = threading.Thread(
            target=_worker,
            args=(scheme, host, port, request_path, method, headers, body, timeout, end_time,
                  stats, stop_event, tls_context),
            name="loadtest-%s-%d" % (phase_name, idx + 1),
            daemon=True,
        )
        thread.start()
        threads.append(thread)
    try:
        for thread in threads:
            thread.join()
    except KeyboardInterrupt:
        stop_event.set()
        for thread in threads:
            thread.join(timeout=2.0)
        raise
    elapsed = time.monotonic() - start
    return stats, elapsed


def summarize(
    label: str,
    full_url: str,
    method: str,
    path: str,
    args,
    stats: PhaseStats,
    elapsed: float,
    warmup_requests: int,
    warmup_elapsed: float,
) -> Dict[str, Any]:
    latencies = stats.latencies
    ok_latencies = stats.ok_latencies
    total = stats.total
    errors = stats.errors
    qps = (total / elapsed) if elapsed > 0 else 0.0
    error_rate_pct = (errors / total * 100.0) if total else 0.0
    avg_ms = (sum(latencies) / len(latencies)) if latencies else None
    ok_avg_ms = (sum(ok_latencies) / len(ok_latencies)) if ok_latencies else None
    return {
        "tool": "pmf-wms-loadtest",
        "version": "1.0",
        "label": label,
        "baseUrl": args.base_url,
        "method": method,
        "path": path,
        "url": full_url,
        "concurrency": int(args.concurrency),
        "durationSec": round(float(args.duration), 3),
        "warmupSec": round(float(args.warmup), 3),
        "actualDurationSec": round(elapsed, 4),
        "warmupRequests": int(warmup_requests),
        "warmupElapsedSec": round(warmup_elapsed, 4),
        "total": total,
        "success": stats.success,
        "errors": errors,
        "errorRatePct": round(error_rate_pct, 3),
        "qps": round(qps, 3),
        "avgMs": _round(avg_ms),
        "p50Ms": _round(percentile(latencies, 0.50)),
        "p95Ms": _round(percentile(latencies, 0.95)),
        "p99Ms": _round(percentile(latencies, 0.99)),
        "maxMs": _round(max(latencies) if latencies else None),
        "minMs": _round(min(latencies) if latencies else None),
        "successAvgMs": _round(ok_avg_ms),
        "successP95Ms": _round(percentile(ok_latencies, 0.95)),
        "statusCodes": {str(k): int(v) for k, v in sorted(stats.status_counts.items())},
        "errorTypes": {k: int(v) for k, v in sorted(stats.error_types.items())},
        "avgResponseBytes": round(stats.bytes_read / total, 1) if total else None,
        "startedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target": full_url,
        "note": "错误=HTTP>=400或网络异常；耗时含全部已完成请求；QPS=total/actualDurationSec；百分位为线性插值",
    }


def build_summary_text(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    add = lines.append
    add("=" * 84)
    add("PMF_WMS 性能压测结果（4.15 性能分析）  label=%s" % result["label"])
    add("=" * 84)
    add("  目标：%s %s" % (result["method"], result["url"]))
    add("  参数：并发=%d，预热=%.2fs（%d 请求，不计入），正式=%.2fs（实际 %.3fs），超时=%.1fs"
        % (result["concurrency"], result["warmupSec"], result["warmupRequests"], result["durationSec"],
           result["actualDurationSec"], float(result.get("timeoutSec", 0) or 0) or 0.0))
    add("  请求：总数=%d，成功=%d，失败=%d，错误率=%.3f%%"
        % (result["total"], result["success"], result["errors"], result["errorRatePct"]))
    add("  吞吐：QPS=%.2f req/s（= %d / %.3fs）" % (result["qps"], result["total"], result["actualDurationSec"]))
    add("  耗时(ms)：平均=%s | P50=%s | P95=%s | P99=%s | Max=%s | Min=%s"
        % tuple(_fmt(v) for v in (result["avgMs"], result["p50Ms"], result["p95Ms"], result["p99Ms"],
                                  result["maxMs"], result["minMs"])))
    if result["success"]:
        add("  成功请求耗时(ms)：平均=%s | P95=%s" % (_fmt(result["successAvgMs"]), _fmt(result["successP95Ms"])))
    add("  状态码分布：%s" % (", ".join("%s=%d" % (k, v) for k, v in result["statusCodes"].items()) or "无"))
    if result["errors"]:
        add("  错误类型：%s" % ", ".join("%s=%d" % (k, v) for k, v in result["errorTypes"].items()))
        if any(k.startswith("http_4") for k in result["errorTypes"]):
            add("  [!] 出现 4xx：请检查 --token 是否有效/是否过期、--path 是否正确；4xx 也会计入错误率。")
        if any(k.startswith("http_5") for k in result["errorTypes"]):
            add("  [!] 出现 5xx：请结合后端日志（analyze_logs.py）与 traceId 排查；压测时避免打 AI 接口。")
    else:
        add("  错误类型：无（全部请求成功）")
    if result["avgResponseBytes"] is not None:
        add("  平均响应体：%.1f 字节" % result["avgResponseBytes"])
    add("")
    add("  优化前后对比建议：")
    add("    python deploy/perf/loadtest.py --path %s --concurrency %d --duration %.0f --label after --json-out deploy/perf/results.jsonl"
        % (result["path"], result["concurrency"], result["durationSec"]))
    add("    对比 JSON 中的 qps / p95Ms / p99Ms / errorRatePct 即可；压测期间不要同时跑其它重负载任务。")
    add("=" * 84)
    return "\n".join(lines)


def _fmt(value: Optional[float]) -> str:
    return "-" if value is None else ("%.2f" % value)


# --------------------------------------------------------------------------- #
# 命令行入口
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="4.15 压测脚本：固定并发 + 固定时长，输出单行 JSON 与中文汇总（仅标准库）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python deploy/perf/loadtest.py --path /api/warehouse/list --concurrency 20 --duration 15 --label before\n"
            "  python deploy/perf/loadtest.py --path /api/dashboard/screen --concurrency 50 --duration 30 --label after --json-out deploy/perf/results.jsonl\n"
        ),
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:18080",
                        help="被测服务根地址（默认 http://127.0.0.1:18080，即 Nginx 入口；也可直连 8088/8089）")
    parser.add_argument("--path", default="/api/warehouse/list",
                        help="请求路径（默认 /api/warehouse/list；走 Nginx 时带 /api 前缀，直连后端时去掉 /api）")
    parser.add_argument("--method", default="GET", help="HTTP 方法（默认 GET；支持 POST/PUT/DELETE 等）")
    parser.add_argument("--token", default="", help="可选：JWT token，自动加 Authorization: Bearer <token>")
    parser.add_argument("--data", default=None, help="可选：请求体字符串（如 JSON；配合 --method POST）")
    parser.add_argument("--content-type", default="application/json", help="--data 的 Content-Type（默认 application/json）")
    parser.add_argument("--header", action="append", default=[], metavar="KEY:VALUE",
                        help="可选：附加请求头，可重复（如 --header 'X-Trace-Id: abc'）")
    parser.add_argument("--concurrency", type=int, default=20, help="并发线程数（默认 20）")
    parser.add_argument("--duration", type=float, default=15.0, help="正式压测时长，秒（默认 15）")
    parser.add_argument("--warmup", type=float, default=2.0, help="预热时长，秒（默认 2；0 表示不预热）")
    parser.add_argument("--timeout", type=float, default=10.0, help="单请求超时，秒（默认 10）")
    parser.add_argument("--label", default="", help="场景标签，如 before/after/baseline（默认 METHOD path）")
    parser.add_argument("--json-out", default="", help="可选：把单行 JSON 追加写入该文件（.jsonl），便于前后对比")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    _bootstrap_stdout()
    args = parse_args(argv)
    args.method = (args.method or "GET").upper()
    if args.concurrency < 1:
        print("[loadtest][ERROR] --concurrency 必须 >= 1", file=sys.stderr)
        return 2
    if args.duration <= 0:
        print("[loadtest][ERROR] --duration 必须 > 0", file=sys.stderr)
        return 2
    if args.warmup < 0:
        print("[loadtest][ERROR] --warmup 必须 >= 0", file=sys.stderr)
        return 2
    if args.timeout <= 0:
        print("[loadtest][ERROR] --timeout 必须 > 0", file=sys.stderr)
        return 2
    try:
        scheme, host, port, request_path, full_url = _parse_target(args.base_url, args.path)
        headers = _build_headers(args)
    except ValueError as exc:
        print("[loadtest][ERROR] %s" % exc, file=sys.stderr)
        return 2
    body = args.data.encode("utf-8") if args.data is not None else None
    label = args.label.strip() or ("%s %s" % (args.method, request_path))
    tls_context = ssl.create_default_context() if scheme == "https" else None

    # 预热阶段（结果丢弃；目的：建连、JVM/缓存/连接池预热）
    warmup_requests = 0
    warmup_elapsed = 0.0
    if args.warmup > 0:
        print("[loadtest] 预热 %.1f 秒（%d 并发，不计入统计）..." % (args.warmup, args.concurrency), file=sys.stderr)
        try:
            warm_stats, warmup_elapsed = run_phase(
                scheme, host, port, request_path, args.method, headers, body,
                args.concurrency, args.warmup, args.timeout, tls_context, "warmup",
            )
            warmup_requests = warm_stats.total
            print("[loadtest] 预热完成：%d 请求，耗时 %.2fs，错误 %d（已丢弃）"
                  % (warm_stats.total, warmup_elapsed, warm_stats.errors), file=sys.stderr)
        except KeyboardInterrupt:
            print("\n[loadtest] 已中断（预热阶段）", file=sys.stderr)
            return 130

    print("[loadtest] 开始正式压测：%s %s，并发 %d，时长 %.1fs ..."
          % (args.method, full_url, args.concurrency, args.duration), file=sys.stderr)
    try:
        stats, elapsed = run_phase(
            scheme, host, port, request_path, args.method, headers, body,
            args.concurrency, args.duration, args.timeout, tls_context, "run",
        )
    except KeyboardInterrupt:
        print("\n[loadtest] 已中断（正式压测阶段）", file=sys.stderr)
        return 130

    if stats.total == 0 and stats.errors == 0:
        print("[loadtest][ERROR] 本轮未完成任何请求：请检查目标地址是否可达（%s）" % full_url, file=sys.stderr)
        print("[loadtest] 提示：确认 Nginx/后端已启动（curl %s）；并发过高时先从 --concurrency 1 --duration 3 试起。" % full_url, file=sys.stderr)
        return 2

    result = summarize(label, full_url, args.method, request_path, args, stats, elapsed, warmup_requests, warmup_elapsed)
    result["timeoutSec"] = args.timeout
    # 第 1 行：单行 JSON（字段固定；可直接 tee 保存或用 --json-out 追加）
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    print(build_summary_text(result))

    if args.json_out:
        try:
            with open(args.json_out, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
            print("[loadtest] 结果已追加到：%s" % args.json_out, file=sys.stderr)
        except Exception as exc:
            print("[loadtest][WARN] 写入 --json-out 失败：%s" % exc, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
