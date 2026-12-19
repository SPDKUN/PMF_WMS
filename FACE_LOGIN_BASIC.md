# 基础版人脸识别登录模块（已完成）

> 目标：在现有 PMF_WMS 上先跑通“能注册、能刷脸登录、能管理、能删除”的基础闭环。
> 本文对应实现包含**基础版多帧动作活体**（缓慢左右转头）；不包含 CVPR2026 的隐私/活体高级功能（FreM、LDP、训练级反欺骗、Milvus 等），这些留到后续迭代。
> 代码位置：backend/PMF、front、face-service；数据库脚本：backend/PMF/sql/face_login.sql。

---

## 1. 实现了什么

- **人脸注册**：登录后进入“个人中心 → 人脸管理”，摄像头拍照或上传照片，后端调用 Python 人脸服务提取 128 维特征并保存。
- **人脸登录（含活体检测）**：登录页新增“人脸登录”页签，先采集 6 帧左右转头画面，通过动作活体检测后再做 1:N 检索；匹配成功签发与密码登录**同一套 JWT**。
- **人脸状态**：个人中心显示是否已录入、模板版本、质量分、更新时间。
- **重新录入/更新**：重新采集后模板版本 +1，旧模板被覆盖。
- **删除人脸**：删除 Python 侧模板 + MySQL 档案，删除后该人脸无法再登录。
- **主管管理页面**：主管在“个人中心 → 全部人脸管理”查看全部用户，可为任意用户录入、更新、删除人脸；普通员工不显示该区域。
- **防重复绑定**：同一张脸注册第二个账号时拒绝（1109）。
- **审计**：注册/登录/更新/删除写 face_audit_log（只记动作、结果、分数、IP/UA，不记图片和向量）。
- **隐私基础版**：不保存原始人脸图片，只保存特征向量（Python SQLite）与元数据（MySQL）；登录响应不返回密码哈希。

### 技术方案

- 前端：Vue3 getUserMedia + canvas 抽帧（JPEG 0.85），摄像头不可用时上传照片兜底。
- 后端：Spring Boot 复用现有 JwtUtil/JWT 过滤器/ResultData/MyBatis，新增 FaceController、FaceService、FaceClient。
- 人脸服务：独立 Python FastAPI（127.0.0.1:8001），OpenCV **YuNet** 检测 + **SFace** 识别（128 维，余弦阈值 0.363），SQLite 存模板。
- 数据库：MySQL 新增 face_profile（档案）与 face_audit_log（审计）。

> 为什么用 Python 侧车：检测/对齐/特征提取一条龙，CPU 可跑；Spring Boot 仍是唯一对外入口，Java 不接触明文向量，后续换 ArcFace/Milvus 只改 Python 侧。

---

## 2. 新增/修改文件

### 新增

| 路径 | 作用 |
|---|---|
| face-service/ | Python 人脸微服务（FastAPI + YuNet + SFace + SQLite） |
| face-service/README.md | 人脸服务启动、HTTP 契约、质量门、测试说明 |
| backend/PMF/src/main/java/com/neuedu/pmf/controller/FaceController.java | 人脸接口 |
| backend/PMF/src/main/java/com/neuedu/pmf/service/FaceService.java + service/impl/FaceServiceImpl.java | 业务编排、审计、权限、模板登记 |
| backend/PMF/src/main/java/com/neuedu/pmf/client/FaceClient.java | 调用 Python 服务的 OkHttp 客户端 |
| backend/PMF/src/main/java/com/neuedu/pmf/entity/FaceProfile.java、FaceAuditLog.java、vo/FaceProfileVO.java | 实体/VO |
| backend/PMF/src/main/java/com/neuedu/pmf/mapper/FaceProfileMapper.java + .xml、FaceAuditLogMapper.java + .xml | MyBatis Mapper |
| backend/PMF/sql/face_login.sql | 两张新表 DDL |
| front/src/components/FaceCapture.vue | 摄像头/上传照片采集组件 |

### 修改

| 路径 | 改动 |
|---|---|
| backend/PMF/src/main/java/com/neuedu/pmf/filter/JwtAuthenticationFilter.java | 放行 /face/login（其余 /face/** 仍需 JWT） |
| backend/PMF/src/main/resources/application.yaml | 增加 face.service.base-url 与内部 token 配置 |
| front/src/pages/login/index.vue | 增加“密码登录 / 人脸登录”页签 |
| front/src/pages/profile/index.vue | 增加“人脸管理”卡片与采集弹窗 |

---

## 3. 启动步骤（本机 demo）

### 3.0 前置

- MySQL 已启动，pmf 库可连接（application.yaml 已配置）。
- Redis 建议启动（不启动不影响人脸登录，只影响原密码登录缓存）。
- JDK 17+（本机是 JDK 24）、Node.js、Python 3.12。
- 浏览器用 http://localhost:8080 打开（摄像头只在 localhost/https 可用）。

### 3.1 建表（只需一次）

用 Navicat / MySQL 客户端执行：

~~~sql
source <PROJECT_ROOT>/backend/PMF/sql/face_login.sql
~~~

或直接打开 backend/PMF/sql/face_login.sql 全选执行。会创建 face_profile（一人一条）与 face_audit_log（审计）。

### 3.2 启动 Python 人脸服务（8001）

~~~powershell
cd <PROJECT_ROOT>\face-service
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
~~~

健康检查：

~~~powershell
curl.exe http://127.0.0.1:8001/health
# {"status":"ok","model":"sface-2021dec"}
~~~

> 如果换电脑/删了 .venv：先 python -m venv .venv，再 .\.venv\Scripts\python.exe -m pip install -r requirements.txt，然后 .\.venv\Scripts\python.exe download_models.py。模型下载失败时脚本会自动试镜像。

### 3.3 启动 Spring Boot（8088）

IDEA 直接运行 PmfApplication，或命令行：

~~~powershell
cd <PROJECT_ROOT>\backend\PMF
$env:JAVA_HOME='D:\IDEA\jdk-24_windows-x64_bin\jdk-24.0.1'
.\mvnw.cmd spring-boot:run
~~~

看到 Tomcat started on port 8088 即成功。

### 3.4 启动前端（8080）

~~~powershell
cd <PROJECT_ROOT>\front
npm run dev
~~~

打开 http://localhost:8080。

---

## 4. 使用步骤

1. **录入人脸**：用密码登录 → 个人中心 → “人脸管理” → “录入人脸” → 允许摄像头 → 拍照 → 确认提交。显示“已录入”、模板版本 v1、质量分即成功。
2. **人脸登录**：退出登录 → 登录页点击“人脸登录” → 点“开始活体检测” → 按提示缓慢左右转头 → 采集完成后点“开始人脸登录” → 进入首页。
3. **更新人脸**：个人中心 → “重新录入” → 提交，模板版本变 v2。
4. **删除人脸**：个人中心 → “删除人脸” → 确认；之后该人脸登录会提示“未匹配到人脸”。
5. **主管管理**：主管登录 → 个人中心 → 全部人脸管理 → 未录入用户点“录入人脸”，已录入用户点“更新人脸/删除”；支持 17 个用户全量展示。

---

## 5. 接口一览（前端统一加 /api 前缀）

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| POST | /face/register | JWT | multipart file，注册人脸 |
| POST | /face/login | 公开 | multipart file，1:N 刷脸登录，返回 token |
| GET | /face/status | JWT | 当前用户人脸状态 |
| PUT | /face/me | JWT | 重新录入 |
| DELETE | /face/me | JWT | 删除自己的人脸 |
| GET | /face/admin/list | JWT + 主管 | 全部用户（含未录入）人脸状态 |
| POST | /face/admin/{userId}/update | JWT + 主管 | 为指定用户录入/替换人脸（multipart file） |
| DELETE | /face/admin/{userId} | JWT + 主管 | 删除指定用户人脸 |

业务码：200 成功；1101 未检测到人脸；1103 质量不合格/图片问题；1104 未匹配；1108 无权限；1109 人脸已绑定其他账号；1107 人脸服务不可用。

---

## 6. 已验证的结果（2026-11-14）

- **face-service 自测**：39/39 断言通过（见 face-service/tests/REPORT.md）。
- **Spring Boot + MySQL + face-service 端到端**：19/19 通过，覆盖：
  - 注册（奥巴马测试图）→ 状态已录入 → 登录返回 user_id 37 + token；
  - 同一张脸注册第二个账号 → 1109 拒绝；
  - 另一张脸（拜登）注册 user38 → 各自登录正确；
  - 更新模板 → 版本 v2；
  - 主管列表成功、普通员工列表 1108；主管为未注册用户 apitest01 录入 messi 人脸成功（质量 60.7，版本 v1），再次更新版本 v2，删除后恢复未录入；
  - 主管删除、本人删除后登录失败；
  - 无人脸图 → 1101；
  - 登录响应 password: null（不回传哈希）；
  - 人脸登录 token 可正常访问 /face/status；
  - 审计表记录 REGISTER/LOGIN/UPDATE/DELETE。
- **前端**：npm run build 成功（Vite 8.1.3），产物正常；无头浏览器实测：人脸登录页签可渲染，上传照片 → 点击“开始人脸登录” → 跳转 /home 且 token 写入 localStorage。

---

## 7. 已知限制（基础版）

1. **活体检测是动作活体基础版**：登录页采集 6 帧并检测左右转头；静态照片重复帧会被拒绝，但录屏/视频回放仍可能绕过。下一步建议加眨眼/红外/3D 结构光或 MiniFASNet。
2. **没有向量数据库**：模板存在 face-service 的 SQLite 里（一人一条）。后续可换 Milvus Lite / pgvector，接口不变。
3. **主管管理页面已做**：个人中心 → 全部人脸管理；支持录入、更新、删除，本人操作仍需密码验证。
4. **没有原图留存**：只存特征，后台无法查看人脸照片；如果需要人工复核，后续加加密图片存储 + 脱敏展示。
5. **SFace 精度低于 ArcFace**：课堂 demo 够用；后续可换 InsightFace buffalo_l（512 维）提升准确率。
6. **模型许可证**：OpenCV Zoo 模型使用前请确认许可证；课程项目注明来源。
7. **HTTP/局域网**：摄像头需要 localhost 或 HTTPS；不要用“局域网 IP + http”演示刷脸。

---

## 8. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 人脸登录返回 1107 | Python 服务没启动/端口不是 8001 | 先启动 face-service，curl http://127.0.0.1:8001/health |
| 摄像头打不开 | 非 localhost/https 或权限拒绝 | 用 http://localhost:8080；或点“上传照片” |
| 注册提示 1103 质量不合格 | 人脸太小/太糊/太暗 | 靠近、正对、光线均匀；至少 80×80 像素 |
| 注册提示 1109 | 这张脸已绑定其他账号 | 用管理员接口先删除旧绑定，或换人 |
| 后端启动报数据库错误 | 没执行 face_login.sql | 先执行建表脚本 |
| 端口占用 | 8001/8088/8080 被占 | netstat -ano 查 PID 后处理 |
| 模型下载慢/失败 | GitHub 直连不稳 | 重跑 download_models.py（自动镜像回退），或手动放到 face-service/models/ |

---

## 9. 后续升级路线（对应 CVPR2026 调研文档）

- 隐私：FreM 混淆图入库、LDP-Slicing 高隐私模式、脱敏后台展示（人脸识别登录系统/CVPR2026调研/02）。
- 活体：当前为 6 帧左右转头动作检测；后续升级眨眼/红外/3D 结构光 + MiniFASNet，并按 FaceCoT 攻击矩阵做验收（03）。
- 验收：Goldilocks 三规则测试集 + FAR/FRR/置信区间（03）。
- 向量库：Milvus Lite（把 face-service/store.py 的 SQLite 换掉即可）。
- 管理端：在 manage/index.vue 增加“人脸管理”页签，接 /face/admin/list。

> 详细设计见 人脸识别登录系统/CVPR2026调研/00_CVPR2026技术选型与学习指南.md 与 01_项目现状与集成方案.md。