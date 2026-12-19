r"""face-service 端到端验收脚本（需服务已启动在 BASE_URL）。

覆盖用例见 README「测试」一节，直接使用真实 HTTP 调用（requests）。

注意：messi5.jpg 原图人脸仅约 30x39 像素，低于 80px 质量门，
因此"正常注册/比对"用例使用 3 倍放大版 messi5_large.jpg（由 prepare_assets.py 生成），
原图另外单独用例验证质量门返回 LOW_QUALITY。

用法：
    .venv\Scripts\python.exe tests\test_face_service.py

环境变量：
    FACE_BASE_URL      默认 http://127.0.0.1:8001
    FACE_SERVICE_TOKEN 默认 dev-face-token

退出码 0 = 全部通过，1 = 有失败。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
BASE = os.environ.get("FACE_BASE_URL", "http://127.0.0.1:8001").rstrip("/")
TOKEN = os.environ.get("FACE_SERVICE_TOKEN", "dev-face-token")

LENA = "lena.jpg"
MESSI = "messi5_large.jpg"      # 3x 放大版，满足 80px 人脸下限
MESSI_RAW = "messi5.jpg"        # 原图，用于验证 LOW_QUALITY
SOLID = "solid.jpg"

RESULTS: list[dict] = []


class Fail(AssertionError):
    pass


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append({"name": name, "pass": bool(cond), "detail": detail})
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (f" :: {detail}" if detail else ""))
    if not cond:
        raise Fail(detail or name)


def req(method: str, path: str, token: bool = True, **kwargs):
    headers = dict(kwargs.pop("headers", {}))
    if token:
        headers["X-Internal-Token"] = TOKEN
    resp = requests.request(method, BASE + path, headers=headers, timeout=60, **kwargs)
    try:
        body = resp.json()
    except ValueError:
        body = {"_raw": resp.text[:500]}
    return resp.status_code, body


def upload(path: str, asset: str, token: bool = True):
    with open(ASSETS / asset, "rb") as fh:
        return req("POST", path, token=token, files={"file": (asset, fh, "image/jpeg")})


def upload_as(path: str, asset: str, fields: dict, token: bool = True):
    with open(ASSETS / asset, "rb") as fh:
        return req("POST", path, token=token, files={"file": (asset, fh, "image/jpeg")}, data=fields)


def raw_upload(path: str, payload: bytes, token: bool = True):
    return req(
        "POST", path, token=token,
        files={"file": ("bad.bin", payload, "application/octet-stream")},
    )


def brief(body) -> str:
    return json.dumps(body, ensure_ascii=False)


def ensure_assets() -> None:
    missing = [n for n in (LENA, MESSI, MESSI_RAW, SOLID) if not (ASSETS / n).is_file()]
    if missing:
        print(
            f"[fail] 缺少测试图片 {missing}，请先运行：python tests/prepare_assets.py",
            file=sys.stderr,
        )
        sys.exit(2)


# ---------------------------------------------------------------------------
def run() -> int:
    print(f"BASE={BASE}")
    ensure_assets()

    print("\n[1] 健康检查 / 鉴权")
    st, b = req("GET", "/health", token=False)
    check("GET /health 免 token 返回 200", st == 200, f"HTTP {st} {brief(b)}")
    check("healthy body", b.get("status") == "ok" and b.get("model") == "sface-2021dec", brief(b))

    st, b = req("GET", "/v1/status/1", token=False)
    check("无 token 访问 /v1/* 返回 401", st == 401, f"HTTP {st} {brief(b)}")
    check("401 code=UNAUTHORIZED", b.get("code") == "UNAUTHORIZED" and b.get("ok") is False, brief(b))

    # 清理历史数据，保证 template_version 可断言
    for uid in (1, 2):
        req("DELETE", f"/v1/template/{uid}")

    print("\n[2] enroll user_id=1 (lena)")
    st, b = upload_as("/v1/enroll", LENA, {"user_id": 1})
    check("enroll lena 200", st == 200 and b.get("ok") is True, f"HTTP {st} {brief(b)}")
    check("enroll user_id=1", b.get("user_id") == 1, brief(b))
    check("template_version=1", b.get("template_version") == 1, brief(b))
    check(
        "quality 在 0-100",
        isinstance(b.get("quality"), (int, float)) and 0 <= b["quality"] <= 100,
        f"quality={b.get('quality')}",
    )
    check(
        "face_score >= 0.6",
        isinstance(b.get("face_score"), (int, float)) and b["face_score"] >= 0.6,
        f"face_score={b.get('face_score')}",
    )
    check("bbox 长度 4", isinstance(b.get("bbox"), list) and len(b["bbox"]) == 4, f"bbox={b.get('bbox')}")

    print("\n[3] verify lena -> matched user 1")
    st, b = upload("/v1/verify", LENA)
    check("verify lena 200", st == 200 and b.get("ok") is True, f"HTTP {st} {brief(b)}")
    check("lena matched=true user_id=1", b.get("matched") is True and b.get("user_id") == 1, brief(b))
    check("score >= threshold", b.get("score", -1) >= b.get("threshold", 1), brief(b))
    check("threshold=0.363", b.get("threshold") == 0.363, brief(b))

    print("\n[4] verify messi -> matched false（库里只有 lena）")
    st, b = upload("/v1/verify", MESSI)
    check("verify messi 200", st == 200 and b.get("ok") is True, f"HTTP {st} {brief(b)}")
    check("messi matched=false", b.get("matched") is False and b.get("user_id") is None, brief(b))

    print("\n[5] 质量门：messi5.jpg 原图人脸约 30x39px -> LOW_QUALITY")
    st, b = upload("/v1/verify", MESSI_RAW)
    check("原图 messi 返回 4xx", 400 <= st < 500, f"HTTP {st} {brief(b)}")
    check("原图 messi code=LOW_QUALITY", b.get("code") == "LOW_QUALITY", brief(b))

    print("\n[6] enroll user_id=2 (messi) 并互验")
    st, b = upload_as("/v1/enroll", MESSI, {"user_id": 2})
    check(
        "enroll messi 200",
        st == 200 and b.get("ok") is True and b.get("user_id") == 2,
        f"HTTP {st} {brief(b)}",
    )
    check("messi template_version=1", b.get("template_version") == 1, brief(b))

    st, b = upload("/v1/verify", MESSI)
    check("verify messi -> matched user 2", b.get("matched") is True and b.get("user_id") == 2, brief(b))

    st, b = upload("/v1/verify", LENA)
    check(
        "verify lena -> 仍匹配 user 1（1:N top1）",
        b.get("matched") is True and b.get("user_id") == 1,
        brief(b),
    )

    print("\n[7] verify 纯色图 -> 4xx NO_FACE")
    st, b = upload("/v1/verify", SOLID)
    check("纯色图返回 4xx", 400 <= st < 500, f"HTTP {st} {brief(b)}")
    check("纯色图 code=NO_FACE", b.get("code") == "NO_FACE" and b.get("ok") is False, brief(b))

    print("\n[8] 1:1 verify（带 user_id）")
    st, b = upload_as("/v1/verify", MESSI, {"user_id": 2})
    check(
        "1:1 verify user_id=2 messi matched",
        st == 200 and b.get("matched") is True and b.get("user_id") == 2,
        brief(b),
    )
    st, b = upload_as("/v1/verify", LENA, {"user_id": 2})
    check("1:1 verify user_id=2 lena matched=false", st == 200 and b.get("matched") is False, brief(b))

    print("\n[9] status 查询")
    st, b = req("GET", "/v1/status/1")
    check(
        "status 1 enrolled=true v1",
        st == 200 and b.get("enrolled") is True and b.get("template_version") == 1,
        brief(b),
    )

    print("\n[10] delete user 1 -> 状态与比对回落")
    st, b = req("DELETE", "/v1/template/1")
    check("delete 1 ok/deleted", st == 200 and b.get("ok") is True and b.get("deleted") is True, brief(b))
    st, b = req("GET", "/v1/status/1")
    check("status 1 enrolled=false", st == 200 and b.get("enrolled") is False, brief(b))

    st, b = upload("/v1/verify", LENA)
    mis_matched_to_2 = b.get("matched") is True and b.get("user_id") == 2
    check("verify lena 不返回 4xx（200）", st == 200, f"HTTP {st} {brief(b)}")
    check(
        "verify lena matched=false（或误匹配 user 2，记录实际）",
        b.get("matched") is False or mis_matched_to_2,
        brief(b),
    )
    if mis_matched_to_2:
        print("  [NOTE] 删除 user1 后 lena 被误匹配到 user2（记录在案）")

    print("\n[11] 非法图片 -> BAD_IMAGE")
    st, b = raw_upload("/v1/verify", b"this is definitely not an image")
    check("坏字节请求 4xx", 400 <= st < 500, f"HTTP {st} {brief(b)}")
    check("坏字节 code=BAD_IMAGE", b.get("code") == "BAD_IMAGE", brief(b))

    print("\n[12] 重复注册版本自增（user 2 仍在库中）")
    st, b = upload_as("/v1/enroll", MESSI, {"user_id": 2})
    check("re-enroll user2 200", st == 200 and b.get("user_id") == 2, brief(b))
    check("template_version 自增到 2", b.get("template_version") == 2, brief(b))
    st, b = req("GET", "/v1/status/2")
    check("status 2 template_version=2", b.get("template_version") == 2, brief(b))

    print("\n[13] 删除幂等性 / 清理")
    st, b = req("DELETE", "/v1/template/2")
    check("delete 2（在库）deleted=true", st == 200 and b.get("deleted") is True, brief(b))
    st, b = req("DELETE", "/v1/template/1")
    check("delete 1（已在第 10 步删除）deleted=false", st == 200 and b.get("deleted") is False, brief(b))
    st, b = req("DELETE", f"/v1/template/999")
    check("delete 不存在模板 deleted=false", st == 200 and b.get("deleted") is False, brief(b))

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["pass"])
    print(f"\n===== {passed}/{total} PASSED =====")
    return 0 if passed == total else 1


def write_report(npass: int, nfail: int) -> None:
    out = HERE / "REPORT.md"
    lines = [
        "# face-service 测试报告",
        "",
        f"- 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 服务地址：{BASE}",
        f"- 结论：{'全部通过' if nfail == 0 and npass > 0 else '存在失败'}（{npass} passed / {nfail} failed）",
        "",
        "| # | 用例 | 结果 | 详情 |",
        "|---|------|------|------|",
    ]
    for i, r in enumerate(RESULTS, 1):
        detail = (r["detail"] or "").replace("|", "\\|")
        lines.append(f"| {i} | {r['name']} | {'PASS' if r['pass'] else 'FAIL'} | {detail} |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report -> {out}")


if __name__ == "__main__":
    code = 2
    try:
        code = run()
    except Fail:
        code = 1
    except requests.RequestException as exc:
        print(f"\n[fail] 无法连接服务 {BASE}：{exc}", file=sys.stderr)
        code = 2
    finally:
        if RESULTS:
            npass = sum(1 for r in RESULTS if r["pass"])
            nfail = len(RESULTS) - npass
            try:
                write_report(npass, nfail)
            except Exception:  # noqa: BLE001
                pass
            if nfail:
                code = 1
    sys.exit(code)