r"""下载 YuNet 检测模型与 SFace 识别模型（支持断点续传、自动重试、镜像回退）。

GitHub 直连不稳时按顺序尝试备用镜像，流量会保留在 *.part 文件中，
反复运行本脚本即可续传，不会从头再来。

用法：
    .venv\Scripts\python.exe download_models.py
"""

from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "face-service/1.0"}
CHUNK = 256 * 1024
MAX_ATTEMPTS = 80         # 每个地址的最大重试次数（网络抖动时靠断点续传慢慢补齐）
RETRY_SLEEP = 1.0
READ_TIMEOUT = 15         # 单次 socket 读超时（秒）：连接假死时快速失败并续传

GITHUB_RAW = "https://github.com/opencv/opencv_zoo/raw/main/models"
CDN = "https://raw.githubusercontent.com/opencv/opencv_zoo/main/models"

# 主地址 + 备用镜像（含国内可达的 ghfast.top / gh-proxy.com）
MODELS = {
    "face_detection_yunet_2023mar.onnx": [
        f"{GITHUB_RAW}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        f"{CDN}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "https://ghfast.top/" + f"{GITHUB_RAW}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    ],
    "face_recognition_sface_2021dec.onnx": [
        f"{GITHUB_RAW}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        f"{CDN}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "https://ghfast.top/" + f"{GITHUB_RAW}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "https://gh-proxy.com/" + f"{GITHUB_RAW}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    ],
}

# 已知的模型大小（字节）；下载结果小于该值视为不完整
EXPECTED = {
    "face_detection_yunet_2023mar.onnx": 232589,
    "face_recognition_sface_2021dec.onnx": 38696353,
}

MODELS_DIR = Path(__file__).resolve().parent / "models"


def exists(url: str) -> int | None:
    try:
        req = urllib.request.Request(url, headers=UA, method="HEAD")
        with urllib.request.urlopen(req, timeout=20) as resp:
            size = resp.headers.get("Content-Length")
            return int(size) if size else None
    except Exception:  # noqa: BLE001
        return None


def fetch(urls: list[str], dest: Path, expected: int) -> None:
    if dest.is_file() and dest.stat().st_size >= expected:
        print(f"[skip] {dest.name} 已存在 ({dest.stat().st_size} 字节)")
        return

    part = dest.with_suffix(dest.suffix + ".part")
    if part.is_file() and part.stat().st_size > expected:
        part.unlink()

    for url in urls:
        print(f"[get ] {url}")
        attempts = 0
        last_report = -1
        while attempts < MAX_ATTEMPTS:
            have = part.stat().st_size if part.is_file() else 0
            if have >= expected:
                break
            headers = dict(UA)
            if have:
                headers["Range"] = f"bytes={have}-"
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=READ_TIMEOUT) as resp:
                    if have and resp.status != 206:
                        print("       [warn] 服务器不支持 Range，从头下载")
                        part.unlink(missing_ok=True)
                        have = 0
                    with open(part, "ab" if have else "wb") as fh:
                        while True:
                            chunk = resp.read(CHUNK)
                            if not chunk:
                                break
                            fh.write(chunk)
                            mb = fh.tell() // (1024 * 1024)
                            if mb != last_report and mb % 2 == 0:
                                last_report = mb
                                pct = 100.0 * fh.tell() / expected
                                print(f"       {fh.tell()}/{expected} 字节 ({pct:.1f}%)", flush=True)
            except Exception as exc:  # noqa: BLE001
                attempts += 1
                if attempts % 5 == 0 or attempts <= 3:
                    print(f"       [retry {attempts}/{MAX_ATTEMPTS}] {type(exc).__name__}: {exc}", flush=True)
                time.sleep(RETRY_SLEEP)
                continue

            if part.stat().st_size >= expected:
                break

        size = part.stat().st_size if part.is_file() else 0
        if size >= expected:
            part.replace(dest)
            print(f"[ ok ] {dest.name} -> {dest} ({dest.stat().st_size} 字节)")
            return
        print(f"[warn] {dest.name} 本次未完成（{size}/{expected} 字节），换下一个地址")

    size = part.stat().st_size if part.is_file() else 0
    raise RuntimeError(
        f"{dest.name} 下载未完成（{size}/{expected} 字节）。"
        "网络恢复后重跑本脚本即可续传；也可手动下载后放到 models/ 目录。"
    )


def main() -> int:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for name, urls in MODELS.items():
        fetch(urls, MODELS_DIR / name, EXPECTED[name])
    print("模型已就绪：")
    for name in MODELS:
        print("  ", MODELS_DIR / name)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"[fail] {exc}", file=sys.stderr)
        sys.exit(1)