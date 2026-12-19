"""face-service：基础版人脸微服务（FastAPI）。

HTTP 契约见 README.md，Java 端（Spring Boot）按该契约解析。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, UploadFile
from fastapi.responses import JSONResponse

from . import config
from .face_engine import FaceError, get_engine, init_engine
from .store import get_store, init_store

# --------------------------------------------------------------------------
# 日志：控制台 + 按大小轮转的文件（服务目录下 logs/face-service.log，10MB x 5 份）
# --------------------------------------------------------------------------
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FORMAT = "%(asctime)s [%(levelname)s] [face-service] %(name)s: %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(),  # 控制台输出（保持原有行为）
        RotatingFileHandler(
            LOG_DIR / "face-service.log",
            maxBytes=10 * 1024 * 1024,  # 单文件 10MB
            backupCount=5,              # 最多保留 5 个轮转备份
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("face-service")


# --------------------------------------------------------------------------
# 启动/关闭
# --------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("加载模型: %s / %s", config.DETECT_MODEL, config.RECOG_MODEL)
    init_engine()
    init_store()
    logger.info("face-service 就绪，监听 http://%s:%s", config.HOST, config.PORT)
    yield
    logger.info("face-service 关闭")


app = FastAPI(title="PMF WMS face-service", version="1.1.0", lifespan=lifespan)


# --------------------------------------------------------------------------
# 统一错误返回：{ok:false, code, message}
# --------------------------------------------------------------------------
@app.exception_handler(FaceError)
async def face_error_handler(_request, exc: FaceError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "code": exc.code, "message": exc.message},
    )


# --------------------------------------------------------------------------
# 内部鉴权：所有 /v1/* 校验 X-Internal-Token
# --------------------------------------------------------------------------
async def require_token(
    x_internal_token: str | None = Header(default=None, alias=config.TOKEN_HEADER),
) -> None:
    if x_internal_token != config.TOKEN:
        raise FaceError("UNAUTHORIZED", "内部令牌缺失或错误", status_code=401)


def _check_user_id(user_id: int) -> int:
    if user_id <= 0 or user_id > 2_147_483_647:
        raise FaceError("BAD_REQUEST", "user_id 必须为正整数")
    return user_id


async def _read_image(file: UploadFile) -> "object":
    data = await file.read()
    return get_engine().decode(data)


# --------------------------------------------------------------------------
# 健康检查（免 token）
# --------------------------------------------------------------------------
@app.get("/health")
def health():
    return {"status": "ok", "model": config.MODEL_TAG}


router = APIRouter(prefix="/v1", dependencies=[Depends(require_token)])


# --------------------------------------------------------------------------
# 注册模板
# --------------------------------------------------------------------------
@router.post("/enroll")
async def enroll(user_id: int = Form(...), file: UploadFile = File(...)):
    uid = _check_user_id(user_id)
    img = await _read_image(file)
    result = get_engine().analyze(img)
    info = get_store().upsert(uid, result.embedding, result.quality)
    logger.info(
        "enroll user_id=%s version=%s quality=%s face_score=%.4f bbox=%s",
        uid, info["version"], result.quality, result.det_score, list(result.bbox),
    )
    return {
        "ok": True,
        "user_id": uid,
        "quality": result.quality,
        "face_score": round(result.det_score, 4),
        "template_version": info["version"],
        "bbox": [int(v) for v in result.bbox],
    }


# --------------------------------------------------------------------------
# 1:1 / 1:N 比对
# --------------------------------------------------------------------------
@router.post("/verify")
async def verify(file: UploadFile = File(...), user_id: int | None = Form(default=None)):
    if user_id is not None:
        _check_user_id(user_id)
    img = await _read_image(file)
    result = get_engine().analyze(img)
    store = get_store()
    threshold = config.SIMILARITY_THRESHOLD
    base = {
        "ok": True,
        "threshold": threshold,
        "margin_min": config.MATCH_MARGIN,
        "quality": result.quality,
        "face_score": round(result.det_score, 4),
        "bbox": [int(v) for v in result.bbox],
    }

    # ---- 1:1 ----
    if user_id is not None:
        tpl = store.get(user_id)
        if tpl is None:
            logger.info("verify 1:1 user_id=%s 未注册", user_id)
            return {**base, "matched": False, "user_id": None, "score": 0.0, "margin": 0.0,
                    "mode": "1:1", "candidates": 0, "enrolled": False}
        score = round(get_engine().cosine(result.embedding, tpl["embedding"]), 4)
        matched = score >= threshold
        margin = round(score - threshold, 4)
        logger.info("verify 1:1 user_id=%s score=%.4f matched=%s", user_id, score, matched)
        return {**base, "matched": matched, "user_id": user_id if matched else None,
                "score": score, "margin": margin, "mode": "1:1", "candidates": 1, "enrolled": True}

    # ---- 1:N ----
    templates = store.all()
    if not templates:
        logger.info("verify 1:N 模板库为空")
        return {**base, "matched": False, "user_id": None, "score": 0.0, "margin": 0.0,
                "mode": "1:N", "candidates": 0, "enrolled": False}

    scored = sorted(
        (
            (get_engine().cosine(result.embedding, t["embedding"]), t["user_id"])
            for t in templates
        ),
        key=lambda p: p[0],
        reverse=True,
    )
    top1_score, top1_uid = scored[0]
    top1_score = round(top1_score, 4)
    if len(scored) > 1:
        margin = round(top1_score - scored[1][0], 4)
    else:
        margin = round(top1_score - threshold, 4)

    matched = top1_score >= threshold and (len(scored) == 1 or margin >= config.MATCH_MARGIN)
    logger.info(
        "verify 1:N top1=user_%s score=%.4f margin=%.4f matched=%s candidates=%d",
        top1_uid, top1_score, margin, matched, len(scored),
    )
    return {**base, "matched": matched, "user_id": top1_uid if matched else None,
            "score": top1_score, "margin": margin, "mode": "1:N",
            "candidates": len(scored), "enrolled": True}


# --------------------------------------------------------------------------
# 多帧动作活体检测（登录前）
# --------------------------------------------------------------------------
@router.post("/liveness")
async def liveness(files: list[UploadFile] = File(...)):
    if len(files) < 4 or len(files) > 8:
        raise FaceError("BAD_REQUEST", "活体检测需要 4-8 帧画面")
    images = [await _read_image(f) for f in files]
    result = get_engine().check_liveness(images)
    logger.info(
        "liveness passed=%s score=%s reason=%s frames=%s best=%s pose=%s motion=%s",
        result["passed"], result["score"], result["reason"], result["frames"],
        result["best_index"], result["pose"], result["motion"],
    )
    return {"ok": True, **result}


# --------------------------------------------------------------------------
# 删除模板 / 查询注册状态
# --------------------------------------------------------------------------
@router.delete("/template/{user_id}")
def delete_template(user_id: int):
    uid = _check_user_id(user_id)
    deleted = get_store().delete(uid)
    logger.info("delete user_id=%s deleted=%s", uid, deleted)
    return {"ok": True, "user_id": uid, "deleted": deleted}


@router.get("/status/{user_id}")
def status(user_id: int):
    uid = _check_user_id(user_id)
    tpl = get_store().get(uid)
    if tpl is None:
        return {"ok": True, "user_id": uid, "enrolled": False}
    return {
        "ok": True,
        "user_id": uid,
        "enrolled": True,
        "template_version": tpl["version"],
        "updated_at": tpl["updated_at"],
        "created_at": tpl["created_at"],
        "quality": tpl["quality"],
    }


app.include_router(router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, log_level="info")
