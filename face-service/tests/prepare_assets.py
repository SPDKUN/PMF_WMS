r"""准备测试图片：lena.jpg / messi5.jpg（OpenCV 官方样图）与纯色无人脸图。

网络不稳时会尝试多个镜像（含国内可达的 gitee / ghfast.top）。

用法：
    .venv\Scripts\python.exe tests\prepare_assets.py
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"

UA = {"User-Agent": "face-service/1.0"}

IMAGES = {
    "lena.jpg": [
        "https://raw.githubusercontent.com/opencv/opencv/master/samples/data/lena.jpg",
        "https://gitee.com/mirrors/opencv/raw/master/samples/data/lena.jpg",
        "https://ghfast.top/https://raw.githubusercontent.com/opencv/opencv/master/samples/data/lena.jpg",
    ],
    "messi5.jpg": [
        "https://raw.githubusercontent.com/opencv/opencv/master/samples/data/messi5.jpg",
        "https://gitee.com/mirrors/opencv/raw/master/samples/data/messi5.jpg",
        "https://ghfast.top/https://raw.githubusercontent.com/opencv/opencv/master/samples/data/messi5.jpg",
    ],
}


def fetch(name: str, urls: list[str]) -> None:
    dest = ASSETS / name
    if dest.is_file() and dest.stat().st_size > 10_000:
        print(f"[skip] {name} 已存在 ({dest.stat().st_size} 字节)")
        return
    for url in urls:
        print(f"[get ] {url}")
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = resp.read()
            if len(data) < 10_000:
                raise RuntimeError(f"返回内容过小（{len(data)} 字节）")
            dest.write_bytes(data)
            print(f"[ ok ] {name} -> {dest} ({len(data)} 字节)")
            return
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] 失败：{type(exc).__name__}: {exc}")
    raise RuntimeError(f"{name} 所有镜像均下载失败，请手动下载到 {ASSETS}")


def upscale_messi() -> None:
    """messi5.jpg 原图人脸仅约 30x39 像素，低于质量门的 80px 下限。

    为了测试"两张不同人脸"的正常注册/比对流程，这里生成 3 倍双三次插值放大版
    messi5_large.jpg（人脸约 90x117 像素）作为测试输入；
    原图仍保留，用于验证质量门会正确返回 LOW_QUALITY。
    """
    src = ASSETS / "messi5.jpg"
    dst = ASSETS / "messi5_large.jpg"
    if not src.is_file():
        print("[skip] messi5.jpg 缺失，无法生成放大版")
        return
    if dst.is_file() and dst.stat().st_size > 10_000:
        print(f"[skip] messi5_large.jpg 已存在 ({dst.stat().st_size} 字节)")
        return
    img = cv2.imread(str(src))
    if img is None:
        raise RuntimeError(f"无法读取 {src}")
    big = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(str(dst), big, [cv2.IMWRITE_JPEG_QUALITY, 95])
    print(f"[ ok ] messi5_large.jpg -> {dst} ({dst.stat().st_size} 字节, {big.shape[1]}x{big.shape[0]})")


def generate_solid() -> None:
    dest = ASSETS / "solid.jpg"
    # 纯色 640x480 灰蓝图，用作"无人脸"用例
    img = np.full((480, 640, 3), (180, 160, 140), dtype=np.uint8)
    cv2.imwrite(str(dest), img)
    print(f"[ ok ] solid.jpg -> {dest} ({dest.stat().st_size} 字节)")


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    errors = []
    for name, urls in IMAGES.items():
        try:
            fetch(name, urls)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
    upscale_messi()
    generate_solid()
    if errors:
        print("[fail] " + "; ".join(errors), file=sys.stderr)
        return 1
    print("测试图片已就绪")
    return 0


if __name__ == "__main__":
    sys.exit(main())