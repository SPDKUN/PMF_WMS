# face-service — 基础版人脸微服务

供 Spring Boot 后端调用的独立 Python 人脸服务：**图片进、JSON 出**，
特征向量只保存在 Python 侧（SQLite），Java 端不接触向量。

- 检测：OpenCV **YuNet**（`face_detection_yunet_2023mar.onnx`）
- 对齐 + 识别：OpenCV **SFace**（`face_recognition_sface_2021dec.onnx`），输出 128 维特征并 L2 归一化
- 存储：**SQLite**（`data/face.db`），余弦相似度检索
- 服务：FastAPI + uvicorn，只监听 `127.0.0.1:8001`，`/v1/*` 强制 `X-Internal-Token`
- 刻意不接 CVPR 高级功能、不接 Milvus（基础版，够用即可）

---

## 1. 目录结构

```
face-service/
├── app/
│   ├── config.py        # 端口、模型路径、质量门与相似度阈值常量
│   ├── face_engine.py   # YuNet 检测 + SFace 对齐/特征 + 质量评分
│   ├── store.py         # SQLite 模板存储
│   └── main.py          # FastAPI 路由与 HTTP 契约
├── models/              # 下载的 ONNX 模型（.gitignore 忽略）
├── data/                # face.db（.gitignore 忽略）
├── tests/
│   ├── prepare_assets.py       # 下载 lena/messi、生成纯色无人脸图
│   ├── test_face_service.py    # 端到端验收脚本（requests）
│   ├── REPORT.md               # 最近一次运行结果（脚本自动生成）
│   └── assets/                 # 测试图片（.gitignore 忽略）
├── download_models.py
├── requirements.txt
└── README.md
```

## 2. 快速开始

使用指定解释器创建 `.venv`（Python 3.12），依赖全部装进 venv：

```powershell
cd <PROJECT_ROOT>\face-service
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

下载模型（YuNet ≈ 0.2MB，SFace ≈ 37MB，幂等，已存在则跳过）：

```powershell
.\.venv\Scripts\python.exe download_models.py
```

启动服务（注意工作目录必须是 face-service）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

健康检查（免 token）：

```powershell
curl.exe http://127.0.0.1:8001/health
# {"status":"ok","model":"sface-2021dec"}
```

## 3. HTTP 契约

通用约定：

- 所有 `/v1/*` 请求必须带请求头 `X-Internal-Token: dev-face-token`
  （环境变量 `FACE_SERVICE_TOKEN` 可覆盖默认值）。
- 失败统一返回 `{"ok": false, "code": "...", "message": "中文原因"}`，HTTP 4xx。
- 成功统一返回 `{"ok": true, ...}`。
- 上传字段名固定为 multipart 的 `file`。

### GET /health（免 token）

`200` → `{"status":"ok","model":"sface-2021dec"}`

### POST /v1/enroll

multipart：`user_id`（int）、`file`（图片）

成功 `200`：

```json
{"ok":true,"user_id":1,"quality":88.0,"face_score":0.99,"template_version":1,"bbox":[180,190,230,230]}
```

失败 `4xx`（code ∈ `NO_FACE | MULTI_FACE | LOW_QUALITY | BAD_IMAGE`）：

```json
{"ok":false,"code":"NO_FACE","message":"未检测到人脸"}
```

重复注册同一 `user_id` 会覆盖模板并把 `template_version` 自增（1 → 2 → ...）。

### POST /v1/verify

multipart：`file`（必填）、`user_id`（可选）

- 不带 `user_id`：1:N 检索全库
- 带 `user_id`：1:1 比对该用户模板（该用户未注册时仍返回 200 且 `matched:false`）

匹配成功 `200`：

```json
{"ok":true,"matched":true,"user_id":1,"score":0.61,"threshold":0.363,"margin":0.2,"quality":88.0}
```

未匹配同样 `200`，只是 `matched:false`、`user_id:null`（**不要用 4xx 表示未匹配**）：

```json
{"ok":true,"matched":false,"user_id":null,"score":0.21,"threshold":0.363,"margin":0.16,"quality":90.0,
 "mode":"1:N","candidates":2,"enrolled":true,"face_score":0.98,"bbox":[180,190,230,230],"margin_min":0.02}
```

图片级失败 `4xx`（code ∈ `NO_FACE | BAD_IMAGE`）。

### POST /v1/liveness

multipart：`files`（4–8 张连续帧，同一张脸）

返回 `200`：

```json
{"ok":true,"passed":true,"score":0.962,"best_index":2,"reason":"活体检测通过",
 "frames":6,"quality":95.5,"consistency":0.81,"motion":0.0466,"pose":0.1318}
```

实现是**动作活体基础版**：要求用户在采集期间缓慢左右转头。服务逐帧检测人脸并提取 5 点关键点，
检查多帧是否为同一人、人脸中心是否有位移、鼻子相对眼睛的位置是否随转头变化。静态照片重复帧会
返回 `passed:false`，不会直接报 4xx；Java 端读到 `passed:false` 后返回业务错误 1113。

> 局限：这是轻量几何动作检测，不是训练级反欺骗模型；录屏/视频回放仍可能绕过。生产环境应加眨眼/红外/3D 结构光或 Silently-Face-Anti-Spoofing 等模型。

### DELETE /v1/template/{user_id}

`200` → `{"ok":true,"user_id":1,"deleted":true}`；模板本来不存在时 `deleted:false`（仍 200）。

### GET /v1/status/{user_id}

已注册：

```json
{"ok":true,"user_id":1,"enrolled":true,"template_version":1,"updated_at":"2026-11-14T08:12:33Z",
 "created_at":"2026-11-14T08:12:33Z","quality":88.0}
```

未注册：`{"ok":true,"user_id":1,"enrolled":false}`

### 鉴权失败

`401` → `{"ok":false,"code":"UNAUTHORIZED","message":"内部令牌缺失或错误"}`

> `message` / `user_id` / `enrolled` / `mode` / `candidates` / `bbox` / `face_score` /
> `created_at` / `quality` 等是**附加字段**，Java 端可忽略；契约要求的字段全部存在且类型稳定。

## 4. 质量门（基础版）

实现位于 `app/face_engine.py::FaceEngine.analyze`，阈值全部是 `app/config.py` 中的常量：

| 规则 | 常量 | 触发错误码 |
|---|---|---|
| 图片无法解码 / 空文件 / 超过 8MB | `MAX_UPLOAD_BYTES` | `BAD_IMAGE` |
| 一张脸都没检测到 | — | `NO_FACE` |
| 人脸框宽或高 < 80px | `MIN_FACE_SIZE = 80` | `LOW_QUALITY` |
| 人脸区域拉普拉斯方差 < 20（严重模糊） | `MIN_LAPLACIAN_VAR = 20.0` | `LOW_QUALITY` |
| 最大人脸置信度 < 0.6 | `MIN_DET_SCORE = 0.6` | 单张脸 → `LOW_QUALITY`；多张脸 → `MULTI_FACE` |

**多张人脸的策略**：检测到多张脸时**取面积最大的一张**继续处理（不直接报错）。
若最大脸置信度也 < 0.6，则说明无法确认目标人脸：多脸场景返回 `MULTI_FACE`，
单脸场景返回 `LOW_QUALITY`。这样 Java 端能区分"画面有干扰"与"这张脸本身不可用"。

**综合质量分 quality（0–100）**：

```
quality = 100 × (0.5 × 检测置信度 + 0.3 × min(拉普拉斯方差/300, 1) + 0.2 × min(人脸面积占比/6%, 1))
```

含义：检测置信度占 5 成、清晰度占 3 成、人脸在画面中的大小占 2 成；
拉普拉斯方差 ≥ 300 视为足够清晰，人脸面积占比 ≥ 6% 视为足够大。结果保留 1 位小数。

**检测阈值说明**：YuNet 创建时 `score_threshold=0.5`（低于业务门限 0.6），
这样"疑似人脸但不够可信"的图会走到业务质量门给出 `LOW_QUALITY`，
而不是被检测器直接丢弃变成 `NO_FACE`，失败原因更准确。

## 5. 相似度与匹配规则

- 特征：SFace `alignCrop` 对齐后 `feature()` → 128 维 float32，L2 归一化后存 BLOB。
- 相似度：两个归一化向量点积 = 余弦相似度，阈值 **`SIMILARITY_THRESHOLD = 0.363`**（SFace 官方推荐值）。
- **1:1**（带 `user_id`）：`score >= 0.363` 即 `matched`。
- **1:N**（不带 `user_id`）：取 top1，需 `top1 >= 0.363`，且
  - 库里只有 1 个模板（N=1）时**不要求 margin**；
  - 多于 1 个模板时要求 `top1 - top2 >= MATCH_MARGIN = 0.02`。
- `margin` 字段：1:N 时为 `top1 - top2`（N=1 时为 `top1 - threshold`）；1:1 时为 `score - threshold`。
- 未匹配时 `user_id` 返回 `null`，`score` 仍给出 top1 分数，便于 Java 端打日志/调阈值。

## 6. 数据库

`data/face.db`（SQLite，WAL 模式）：

```sql
CREATE TABLE template (
    user_id    INTEGER PRIMARY KEY,
    embedding  BLOB    NOT NULL,   -- float32，128 维 × 4 字节 = 512 字节，已 L2 归一化
    dim        INTEGER NOT NULL,
    quality    REAL,
    version    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT    NOT NULL,   -- UTC ISO8601
    updated_at TEXT    NOT NULL
);
```

每次请求单独建立连接（`timeout=10s`），写操作用进程内锁串行化，适合单实例小流量场景。

## 7. 测试

### 7.1 准备测试素材

```powershell
.\.venv\Scripts\python.exe tests\prepare_assets.py
```

- `tests/assets/lena.jpg`、`tests/assets/messi5.jpg`：OpenCV 官方样图（两张不同人脸）
- `tests/assets/solid.jpg`：程序生成的纯色图（无人脸用例）

### 7.2 运行端到端验收

服务启动后（见 §2）另开一个终端：

```powershell
.\.venv\Scripts\python.exe tests\test_face_service.py
```

脚本用 `requests` 直接打真实 HTTP 接口，覆盖：健康检查、鉴权 401、enroll/verify/status/delete、
两份不同人脸的 1:N 互验、纯色图 NO_FACE、坏字节 BAD_IMAGE、1:1 比对、删除后的状态回落。
每次运行会自动覆盖写 `tests/REPORT.md`（逐条 PASS/FAIL + 响应详情），退出码 0 表示全通过。

### 7.3 本次实测结果

**运行环境**：Windows + Python 3.12.14（`.venv`）、opencv-python 4.11.0.86、numpy 2.2.1、
FastAPI 0.115.6、uvicorn 0.34.0。

```powershell
# 终端 1：启动服务
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# 终端 2：跑验收脚本（自动写 tests/REPORT.md）
.\.venv\Scripts\python.exe tests\test_face_service.py
# ===== 39/39 PASSED =====
```

**结论：39 条断言全部通过（exit code 0）**。逐条 PASS/FAIL 与完整响应 JSON 见
[`tests/REPORT.md`](tests/REPORT.md)。

| 用例 | 实际结果 |
|---|---|
| `GET /health`（免 token） | `200 {"status":"ok","model":"sface-2021dec"}` |
| 无 token 访问 `/v1/status/1` | `401 {"ok":false,"code":"UNAUTHORIZED",...}` |
| enroll user 1（lena） | `200`，`quality=95.4`，`face_score=0.909`，`bbox=[208,183,146,207]`，`template_version=1` |
| verify lena（1:N，库中仅 user1） | `matched=true`，`user_id=1`，`score=1.0`，`margin=0.637`（N=1 不要求 margin） |
| verify messi（库中仅 lena） | `200`，`matched=false`，`score=0.0806`，`margin=-0.2824` |
| verify messi5.jpg 原图 | `400`，`code=LOW_QUALITY`（人脸 31x40 < 80px，质量门生效） |
| enroll user 2（messi） | `200`，`quality=60.7`，`face_score=0.9186`，`bbox=[679,278,89,119]` |
| verify messi（1:N，库中 2 人） | `matched=true`，`user_id=2`，`score=1.0`，`margin=0.9194`（N≥2 校验 margin≥0.02） |
| verify lena（库中 2 人） | 仍 `matched=true`，`user_id=1`，`score=1.0`，`margin=0.9194` |
| verify solid.jpg（纯色） | `400`，`code=NO_FACE` |
| 1:1 verify user_id=2（messi） | `matched=true`，`user_id=2`，`score=1.0`，`mode=1:1` |
| 1:1 verify user_id=2（lena） | `matched=false`，`score=0.0806`，`user_id=null` |
| status user 1 | `enrolled=true`，`template_version=1`，`updated_at=2026-11-14T08:09:21Z` |
| delete user 1 | `{"ok":true,"user_id":1,"deleted":true}` |
| delete 后 status user 1 | `enrolled=false` |
| delete 后 verify lena | `200`，`matched=false`，`score=0.0806`（**没有**误匹配到 user 2） |
| 坏字节文件 verify | `400`，`code=BAD_IMAGE` |
| 重复 enroll user 2 | `template_version` 自增 `1 → 2`，status 同步为 2 |
| delete 已删除的模板 / 不存在模板 | `200`，`deleted=false`（幂等，不报错） |

测试后状态：user 1、user 2 的模板均已删除（`data/face.db` 只留空表），uvicorn 已停止，
端口 8001 已释放。

> **测试素材说明**：`messi5.jpg` 原图尺寸 548x342，YuNet 检出的最大人脸只有 31x40 像素，
> 按 §4 的质量门（<80px）会被判 `LOW_QUALITY`，无法用于正常注册/比对用例。
> 因此 `prepare_assets.py` 额外生成 3 倍双三次插值放大版 `messi5_large.jpg`（1644x1026，
> 人脸约 89x119px）用于第 2/6/8/12 组用例；原图单独保留一条用例，验证质量门确实拦截小脸。
> 这是测试素材处理，没有放宽任何线上阈值。

## 8. 偏差与取舍（基础版）

1. **不接 CVPR 高级功能、不接 Milvus**：按任务要求，用 SQLite 全表点积检索；
   模板量在千级以内性能足够，超过后需换向量检索。
2. **多脸策略**：契约里允许"取最大脸"或直接报 `MULTI_FACE`。本实现取最大脸，
   只有在"多脸且最大脸置信度 < 0.6"时才报 `MULTI_FACE`（见 §4），并在 README 写明。
3. **`bbox` 返回检测框**（int x,y,w,h），对齐裁剪由 SFace `alignCrop` 内部完成，不回传关键点。
4. **模型文件与 `.venv` 不入 Git**（`.gitignore`），克隆后用 `download_models.py` 下载。
5. **单进程内并发**：OpenCV 检测器非线程安全，`face_engine` 内用一把锁串行化推理；
   低并发够用，压测需换多 worker（每个 worker 独立加载模型）。
6. **测试环境网络**：SFace 模型（约 37MB，38,696,353 字节）从 GitHub 直连下载时偶发连接重置，
   `download_models.py` 内置镜像回退（ghfast.top / gh-proxy.com）与断点续传，重跑即可补齐；
   也可手动下载后放到 `models/` 目录（文件名不变即可）。
7. **测试素材 messi5.jpg 需放大**：原图人脸仅 31x40px，低于 80px 质量门，
   测试脚本用 3 倍放大版 `messi5_large.jpg` 走正常注册/比对流程，
   原图另设用例验证质量门返回 `LOW_QUALITY`（见 §7.3），线上阈值未放宽。

## 9. 与 Spring Boot 集成

后端 `FaceClient`（`com.neuedu.pmf.client.FaceClient`）默认读取：

```yaml
face:
  service:
    base-url: http://127.0.0.1:8001
    token: dev-face-token
```

- 端口只绑 `127.0.0.1`，不对外暴露；若 Java 与本服务不在同一台机器，
  需自行改 `app/config.py` 的 `HOST` 或加反向代理（基础版不支持）。
- 修改 token：设置环境变量 `FACE_SERVICE_TOKEN` **并同步修改** Java 侧 `face.service.token`。