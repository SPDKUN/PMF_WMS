"""OpenCV YuNet + SFace 人脸检测/对齐/特征提取引擎。

- 检测：cv2.FaceDetectorYN（face_detection_yunet_2023mar.onnx）
- 识别：cv2.FaceRecognizerSF（face_recognition_sface_2021dec.onnx）
- 特征：alignCrop 对齐后 feature() 得到 128 维向量，再做 L2 归一化
- 相似度：归一化向量点积 = 余弦相似度

质量门与错误码见 README「质量门」一节。检测器不是线程安全的，
所有 OpenCV 调用都在锁内串行执行。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import config


class FaceError(Exception):
    """业务错误，code 即 HTTP 契约中的错误码。"""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class FaceResult:
    """一张图片的分析结果。"""

    bbox: tuple[int, int, int, int]   # x, y, w, h
    det_score: float                  # 检测置信度 0-1
    quality: float                    # 综合质量分 0-100
    embedding: np.ndarray             # 128 维，L2 归一化
    laplacian_var: float
    face_area_ratio: float
    face_count: int
    landmarks: np.ndarray | None = None


class FaceEngine:
    """YuNet 检测 + SFace 识别的组合引擎。"""

    def __init__(self, detect_model: str | Path, recog_model: str | Path):
        self.detect_model = str(detect_model)
        self.recog_model = str(recog_model)
        for p in (self.detect_model, self.recog_model):
            if not Path(p).is_file():
                raise RuntimeError(f"模型文件不存在: {p}（请先运行 download_models.py）")

        # score_threshold 设为 0.5：低于业务门限 0.6 的人脸也能被检出并给出 LOW_QUALITY，
        # 而不是直接变成 NO_FACE，便于 Java 端区分失败原因。
        self._detector = cv2.FaceDetectorYN.create(
            model=self.detect_model,
            config="",
            input_size=(320, 320),
            score_threshold=0.5,
            nms_threshold=0.3,
            top_k=5000,
        )
        self._recognizer = cv2.FaceRecognizerSF.create(model=self.recog_model, config="")
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 解码
    def decode(self, data: bytes) -> np.ndarray:
        if not data:
            raise FaceError("BAD_IMAGE", "图片数据为空")
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise FaceError("BAD_IMAGE", f"图片过大（{len(data)} 字节，上限 {config.MAX_UPLOAD_BYTES} 字节）")
        img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            raise FaceError("BAD_IMAGE", "图片解码失败：不是有效的图片格式或文件已损坏")
        return img

    # ------------------------------------------------------------ 检测 + 特征
    def analyze(self, img: np.ndarray) -> FaceResult:
        """检测人脸并提取特征；不合格时抛出 FaceError。"""
        with self._lock:
            h, w = img.shape[:2]
            self._detector.setInputSize((w, h))
            _, faces = self._detector.detect(img)

            if faces is None or len(faces) == 0:
                raise FaceError("NO_FACE", "未检测到人脸")

            rows = np.asarray(faces, dtype=np.float32)
            face_count = int(rows.shape[0])

            # 多张脸时取面积最大的一张
            areas = rows[:, 2] * rows[:, 3]
            face = rows[int(np.argmax(areas))]

            x, y, fw, fh = (float(v) for v in face[:4])
            det_score = float(face[14])

            # 最大脸置信度不足：多张脸 -> MULTI_FACE；单张脸 -> LOW_QUALITY
            if det_score < config.MIN_DET_SCORE:
                if face_count > 1:
                    raise FaceError(
                        "MULTI_FACE",
                        f"检测到 {face_count} 张人脸，且最大人脸置信度仅 {det_score:.2f}，无法确认目标人脸",
                    )
                raise FaceError(
                    "LOW_QUALITY",
                    f"人脸检测置信度过低（{det_score:.2f} < {config.MIN_DET_SCORE}）",
                )

            if fw < config.MIN_FACE_SIZE or fh < config.MIN_FACE_SIZE:
                raise FaceError(
                    "LOW_QUALITY",
                    f"人脸过小（{int(round(fw))}x{int(round(fh))}），宽高需不小于 {config.MIN_FACE_SIZE} 像素",
                )

            x0 = max(0, int(round(x)))
            y0 = max(0, int(round(y)))
            x1 = min(w, int(round(x + fw)))
            y1 = min(h, int(round(y + fh)))
            if x1 <= x0 or y1 <= y0:
                raise FaceError("BAD_IMAGE", "人脸区域超出图像范围")

            gray = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
            lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if lap_var < config.MIN_LAPLACIAN_VAR:
                raise FaceError(
                    "LOW_QUALITY",
                    f"图像过于模糊（拉普拉斯方差 {lap_var:.1f} < {config.MIN_LAPLACIAN_VAR}）",
                )

            aligned = self._recognizer.alignCrop(img, face.reshape(1, -1))
            feat = np.asarray(self._recognizer.feature(aligned), dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(feat))
            if norm < 1e-8:
                raise FaceError("BAD_IMAGE", "人脸特征提取失败")
            feat = feat / norm

        area_ratio = (fw * fh) / float(w * h) if w and h else 0.0
        sharp_score = min(lap_var / config.QUALITY_SHARP_FULL, 1.0)
        area_score = min(area_ratio / config.QUALITY_AREA_FULL, 1.0)
        quality = 100.0 * (
            config.QUALITY_W_DET * det_score
            + config.QUALITY_W_SHARP * sharp_score
            + config.QUALITY_W_AREA * area_score
        )
        quality = round(min(100.0, max(0.0, quality)), 1)

        return FaceResult(
            bbox=(int(round(x)), int(round(y)), int(round(fw)), int(round(fh))),
            det_score=det_score,
            quality=quality,
            embedding=feat,
            laplacian_var=lap_var,
            face_area_ratio=area_ratio,
            face_count=face_count,
            landmarks=face[4:14].copy(),
        )

    # ------------------------------------------------------------- 活体检测
    def check_liveness(self, images: list[np.ndarray]) -> dict:
        """多帧动作活体检测：缓慢左右转头。

        不是训练级反欺骗模型，而是基于 YuNet 5 点几何的轻量动作检测：
        - 每帧必须恰好检测到一张合格人脸；
        - 多帧特征保持同一个人；
        - 鼻子相对双眼/嘴部的位置必须发生明显变化；
        - 人脸中心也要有轻微位移。
        静态照片重复提交、只平移照片通常过不了；录屏/视频回放仍可能绕过。
        """
        if len(images) < 3:
            return {
                "passed": False, "score": 0.0, "best_index": 0,
                "reason": "活体帧数不足，请重新采集",
                "frames": len(images), "quality": 0.0,
                "consistency": 0.0, "motion": 0.0, "pose": 0.0,
            }

        results: list[FaceResult] = []
        dims: list[tuple[int, int]] = []
        for idx, img in enumerate(images):
            try:
                results.append(self.analyze(img))
                dims.append((int(img.shape[1]), int(img.shape[0])))
            except FaceError as exc:
                return {
                    "passed": False, "score": 0.0, "best_index": idx,
                    "reason": f"第 {idx + 1} 帧：{exc.message}",
                    "frames": len(images), "quality": 0.0,
                    "consistency": 0.0, "motion": 0.0, "pose": 0.0,
                }

        # 1) 同一个人：多帧特征的最小两两余弦相似度
        embeddings = [r.embedding for r in results]
        min_cos = 1.0
        for i in range(len(embeddings)):
            for j in range(i + 1, len(embeddings)):
                min_cos = min(min_cos, self.cosine(embeddings[i], embeddings[j]))

        # 2) 人脸中心位移（按画面尺寸归一化）
        centers = []
        for r, (w, h) in zip(results, dims):
            x, y, bw, bh = r.bbox
            centers.append(((x + bw / 2.0) / max(w, 1), (y + bh / 2.0) / max(h, 1)))
        mean_x = sum(p[0] for p in centers) / len(centers)
        mean_y = sum(p[1] for p in centers) / len(centers)
        center_range = max(
            ((x - mean_x) ** 2 + (y - mean_y) ** 2) ** 0.5 for x, y in centers
        )

        # 3) 头部姿态：鼻子相对眼睛中点的位置变化
        nose_ratios = []
        for r in results:
            lm = np.asarray(r.landmarks, dtype=np.float32).reshape(5, 2)
            eye_mid = (lm[0] + lm[1]) / 2.0
            interocular = float(np.linalg.norm(lm[1] - lm[0])) + 1e-6
            nose = lm[2]
            nose_ratios.append(((nose[0] - eye_mid[0]) / interocular,
                                (nose[1] - eye_mid[1]) / interocular))
        pose_x = max(p[0] for p in nose_ratios) - min(p[0] for p in nose_ratios)
        pose_y = max(p[1] for p in nose_ratios) - min(p[1] for p in nose_ratios)
        pose_range = float(max(pose_x, pose_y))

        best_index = max(range(len(results)), key=lambda i: results[i].quality)
        best_quality = results[best_index].quality
        consistency = max(0.0, min(1.0, min_cos))
        motion_score = min(1.0, center_range / 0.03)
        pose_score = min(1.0, pose_range / 0.10)
        score = round(float(0.20 * consistency + 0.25 * motion_score + 0.55 * pose_score), 3)

        passed = bool(
            min_cos >= 0.25
            and center_range >= 0.006
            and pose_range >= 0.035
            and score >= 0.45
        )
        if passed:
            reason = "活体检测通过"
        elif min_cos < 0.25:
            reason = "多帧人脸不是同一个人，请重新采集"
        elif pose_range < 0.035:
            reason = "没有检测到转头动作，请正对摄像头后缓慢左右转头"
        elif center_range < 0.006:
            reason = "画面变化太小，请让脸部在画面中轻微移动"
        else:
            reason = "动作幅度不足，请重新采集"

        return {
            "passed": passed,
            "score": score,
            "best_index": best_index,
            "reason": reason,
            "frames": len(images),
            "quality": best_quality,
            "consistency": round(float(consistency), 3),
            "motion": round(float(center_range), 4),
            "pose": round(float(pose_range), 4),
        }

    # ------------------------------------------------------------- 相似度
    @staticmethod
    def cosine(a: np.ndarray, b: np.ndarray) -> float:
        """两个 L2 归一化向量的余弦相似度。"""
        return float(np.dot(a, b))


_engine: FaceEngine | None = None


def init_engine() -> FaceEngine:
    global _engine
    if _engine is None:
        _engine = FaceEngine(config.DETECT_MODEL, config.RECOG_MODEL)
    return _engine


def get_engine() -> FaceEngine:
    if _engine is None:
        return init_engine()
    return _engine
