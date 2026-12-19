"""全局配置与算法阈值常量（README 中有逐项说明）。"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

MODELS_DIR = BASE_DIR / "models"
DATA_DIR = BASE_DIR / "data"

DETECT_MODEL = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
RECOG_MODEL = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
DB_PATH = DATA_DIR / "face.db"

# ---- 服务监听 ----
HOST = "127.0.0.1"          # 只绑定本机回环，不对外暴露
PORT = 8001

# ---- 内部鉴权 ----
TOKEN_HEADER = "X-Internal-Token"
TOKEN = os.environ.get("FACE_SERVICE_TOKEN", "dev-face-token")

# ---- 模型标识（/health 返回，Java 端可用于校验）----
MODEL_TAG = "sface-2021dec"

# ---- 质量门（基础版）----
MIN_DET_SCORE = 0.6        # 最大人脸检测置信度下限
MIN_FACE_SIZE = 80         # 人脸框宽/高下限（像素）
MIN_LAPLACIAN_VAR = 20.0   # 人脸区域拉普拉斯方差下限（低于即为严重模糊）
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 单张图片上限 8MB

# ---- 质量分（0-100）权重 ----
QUALITY_W_DET = 0.5        # 检测置信度
QUALITY_W_SHARP = 0.3      # 清晰度（拉普拉斯方差归一化）
QUALITY_W_AREA = 0.2       # 人脸面积占图比例归一化
QUALITY_SHARP_FULL = 300.0     # 拉普拉斯方差达到该值即清晰度满分
QUALITY_AREA_FULL = 0.06       # 人脸面积占图比例达到 6% 即面积满分

# ---- 匹配 ----
SIMILARITY_THRESHOLD = 0.363   # SFace 余弦相似度阈值（官方推荐值）
MATCH_MARGIN = 0.02            # 1:N 时 top1 与 top2 的最小间距
