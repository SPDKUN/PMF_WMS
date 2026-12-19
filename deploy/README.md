# PMF_WMS 4-3 容器化部署说明

软件工程专业实训 4-3 第 1 周：把「Spring Boot 后端 + Vue3 前端 + MySQL / Redis / Neo4j」
用 Docker Compose 编排到一台机器上，并保证端口不与本机已有服务冲突。

---

## 1. 交付文件

| 文件 | 作用 |
| --- | --- |
| `docker-compose.yml`（项目根目录） | 编排入口：mysql / redis / neo4j / backend-a / backend-b / nginx |
| `.env.example` + `.env`（项目根目录） | 环境变量模板与本地实例（`.env` 已被 `.gitignore` 忽略，禁止提交） |
| `backend/PMF/Dockerfile` | 后端多阶段构建（maven 构建 + temurin JRE 运行） |
| `backend/PMF/.dockerignore` | 缩小 Docker 构建上下文 |
| `deploy/nginx/nginx.conf` | 前端静态资源托管 + `/api` 反向代理 / 双实例负载均衡 |
| `deploy/mysql/init/01-pmf-data.sql` | 首次启动自动导入的 pmf 库 dump（Lead 生成） |
| `deploy/redis/dump.rdb` | 预置 Redis 数据（可选导入，见 6.2） |
| `start-4-3.ps1`（项目根目录） | Windows 一键启动脚本（本机无 docker CLI 时自动走 WSL） |

## 2. 服务与端口

| 服务 | 镜像 | 宿主机端口 -> 容器端口 | 说明 |
| --- | --- | --- | --- |
| mysql | `mysql:8.0` | 3307 -> 3306 | 库名 pmf，root 密码取 `.env` 的 DB_PASSWORD |
| redis | `redis:7-alpine` | 6380 -> 6379 | 默认无密码；设置 REDIS_PASSWORD 后自动启用 |
| neo4j | `neo4j:5` | 7474 -> 7474 / 7687 -> 7687 | NEO4J_AUTH=none 表示关闭认证 |
| backend-a | 本地构建 `pmf-wms-backend:4-3` | 8088 -> 8088 | Spring Boot 主实例 |
| backend-b | 本地构建 `pmf-wms-backend:4-3` | 8089 -> 8089 | Spring Boot 备实例（Nginx 轮询） |
| nginx | `nginx:1.27-alpine` | 18080 -> 80 | 前端页面 + /api 反向代理 |

**为什么换端口**：本机原有服务已占用 80/443（Dify）、3306（本机 MySQL）、6379（本机 Redis）、
8080（前端开发服务器），因此编排统一改用 3307 / 6380 / 18080 等映射端口，互不干扰。

## 3. 前置条件

1. Docker 引擎 + Compose 可用。本项目环境为 **WSL Ubuntu 内 Docker 29.1.3 + Compose 2.40.3**，
   Windows 宿主机**没有** docker CLI，所以 `start-4-3.ps1` 会自动通过 WSL 调用。
2. 前端构建产物 `front/dist` 已存在（Nginx 直接挂载该目录）。
   如需重新构建：`cd front` -> `npm install` -> `npm run build`。
3. 首次构建需拉取以下镜像（本机已有 `redis:7-alpine`，可复用）：

   | 需拉取 | 用途 |
   | --- | --- |
   | `maven:3.9-eclipse-temurin-17` | 后端构建阶段 |
   | `eclipse-temurin:17-jre` | 后端运行阶段 |
   | `mysql:8.0` | 数据库 |
   | `neo4j:5` | 图数据库 |
   | `nginx:1.27-alpine` | 前端/反代 |

## 4. 一键启动（Windows）

```powershell
# 项目根目录
.\start-4-3.ps1                # 构建并后台启动（默认动作 up）
.\start-4-3.ps1 -Action ps     # 查看容器状态
.\start-4-3.ps1 -Action logs   # 查看最近 100 行日志
.\start-4-3.ps1 -Action restart
.\start-4-3.ps1 -Action down   # 停止并删除容器（保留数据卷）
```

脚本逻辑：
1. 若根目录没有 `.env`，自动从 `.env.example` 复制；
2. 优先使用本机 `docker` 命令；本机没有则通过
   `wsl.exe -d Ubuntu -u root -- bash -lc "systemctl start docker; cd <项目路径> && docker compose up -d --build"` 调用；
3. 执行后打印 `docker compose ps` 与访问地址。

## 5. 手动命令（等价）

```powershell
# 本机有 docker CLI 时
docker compose up -d --build
docker compose ps
# Windows 无 docker CLI 时（WSL）
wsl.exe -d Ubuntu -u root -- bash -lc "systemctl start docker; cd <PROJECT_ROOT> && docker compose up -d --build"
wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose ps"
# 只校验编排语法（不启动）
wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose config -q && echo COMPOSE_OK"
```

## 6. 数据初始化

### 6.1 MySQL
- `deploy/mysql/init/01-pmf-data.sql` 挂载到 `/docker-entrypoint-initdb.d:ro`，
  **仅在数据卷 mysql-data 为空的首次启动**时自动执行（脚本内含 `CREATE DATABASE pmf` / `USE pmf`）。
- 数据持久化在命名卷 `pmf-wms_mysql-data`。
- 需要重新导入初始数据：`docker compose down -v`（会删除所有数据卷，慎用）后重新 up。

### 6.2 Redis（可选导入 dump.rdb）
默认容器使用空库 + 命名卷 `redis-data`（WMS 主流程不依赖预置缓存数据）。
若要导入 `deploy/redis/dump.rdb`，可在容器创建后执行：

```bash
docker compose cp deploy/redis/dump.rdb redis:/data/dump.rdb
docker compose exec redis sh -c "redis-cli CONFIG SET appendonly no && redis-cli CONFIG REWRITE"
docker compose restart redis
```

## 7. 验证清单

```powershell
# 1) 编排语法校验（不启动容器）
wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose config -q && echo COMPOSE_OK"

# 2) 容器状态：mysql/redis/neo4j/backend-a/backend-b 应为 healthy（后端 start_period 90s）
wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose ps"

# 3) 前端页面：应返回 200 且包含「预制菜 WMS」
curl.exe -i http://localhost:18080/

# 4) 后端双实例（无 Actuator，用端口连通性验证；返回任意 HTTP 响应即说明服务已起来）
Test-NetConnection 127.0.0.1 -Port 8088
Test-NetConnection 127.0.0.1 -Port 8089

# 5) /api 反向代理：前端请求 /api/auth/login -> 后端 /auth/login
curl.exe -i -X POST http://localhost:18080/api/auth/login -H "Content-Type: application/json" -d "{}"

# 6) MySQL 初始化结果：能连上 3307 且 pmf 库有表
#    （密码从根目录 .env 的 DB_PASSWORD 读取，示例中直接写入，实际执行请替换）
wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose exec -T mysql mysql -uroot -pPmfWms_Dev_2026 -e \"SELECT COUNT(*) AS tables_cnt FROM information_schema.tables WHERE table_schema='pmf';\""

# 7) 后端日志（启动异常时排查）
wsl.exe -d Ubuntu -u root -- bash -lc "cd <PROJECT_ROOT> && docker compose logs --tail=200 backend-a"
```

## 8. 常见问题与已知限制

1. **8088 端口可能被 WSL 内已有进程占用**：本机 WSL 中存在 `socat TCP-LISTEN:8088`（转发到 Windows 宿主 8088，
   属于环境遗留），`docker compose up` 发布 8088 时可能报 `port is already allocated`。
   验证/启动前请先确认并停掉：`wsl.exe -d Ubuntu -u root -- pkill -f "socat TCP-LISTEN:8088"`（由 Lead 统一决定）。
2. **Dify 占用 80/443**：已通过将 Nginx 映射到 18080 规避；启动本项目**不需要**停 Dify。
   但 WSL 总内存约 8.7GB，Dify 常驻占用约 3GB，全部容器同时启动时请留意内存
   （`wsl.exe -d Ubuntu -u root -- free -h`）。
3. **JWT_SECRET / AES_SECRET_KEY / CORS_ALLOWED_ORIGINS 环境变量**：当前 Java 代码中为硬编码常量
   （`JwtConstants`、`AesUtil`、`CorsConfig`），`docker-compose.yml` 已按默认值透传，为后续改造预留；
   修改 `.env` 中的值**暂不会**改变后端行为（除非后续把代码改为读取配置）。
4. **Redis 密码**：`.env` 的 REDIS_PASSWORD 只作用于 redis 容器；当前后端未配置 Redis 密码，
   若启用密码需同时给后端补 `SPRING_DATA_REDIS_PASSWORD`（当前 `.env` 默认留空 = 无密码）。
5. **4 个 Python FastAPI 服务（face 8001 / rag 8002 / graph 8003 / llm 8004）未容器化**，
   仍运行在 Windows 宿主机。编排已给后端设置 `FACE_SERVICE_BASE_URL=http://host.docker.internal:8001` 等变量；
   但这些服务目前只监听 `127.0.0.1`，容器内**无法**访问——即容器版的人脸登录/RAG/图谱/本地大模型功能不可用，
   WMS 主业务（登录、仓储业务 CRUD）不受影响。需要全链路联调时，请以 `--host 0.0.0.0` 启动 Python 服务，
   或在宿主机模式下评审 AI 功能。
6. **文件上传路径**：`application.yaml` 的 `file.upload.root-path` / `kb.upload.root-path` 是 Windows 绝对路径
   （`F:/...`），`WebMvcConfig` 里静态映射又硬编码为 `D:/upload/...`（既有不一致）。容器内这些路径会被当成
   相对路径处理，头像/知识库文件不持久化且访问可能 404，**不影响第 1 周验收**；后续可统一改为环境变量 + 数据卷。
7. **首次 MySQL 初始化耗时**：402KB dump 导入需要十几秒，`mysql` 健康检查 `start_period` 为 30s，
   后端会等 `mysql/redis` healthy 后再启动（`depends_on.condition`），后端健康检查 `start_period` 为 90s。
8. **Nginx 镜像版本**：本机已有 `nginx:latest` 但未使用；按课程要求使用 `nginx:1.27-alpine`（需首次拉取）。

## 9. 与本地开发方式对照

| 能力 | 本机开发方式 | 容器化方式 |
| --- | --- | --- |
| 前端 | `npm run dev`（8080，Vite 代理 /api -> 8088） | Nginx 18080 托管 `front/dist` + 反代 |
| 后端 | IDEA 启动（8088） | backend-a 8088 / backend-b 8089 |
| MySQL | 本机 3306 | 容器 3307 |
| Redis | 本机 6379 | 容器 6380 |
| Neo4j | 本机 7687 | 容器 7687 |
