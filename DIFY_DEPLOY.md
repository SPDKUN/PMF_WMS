# Dify 部署与接入指南（PMF_WMS）

> 当前机器检查结果：Docker 未安装；WSL2 Ubuntu 已存在；80/443 端口空闲；内存 16GB、F 盘剩余约 100GB。
> 结论：如果明天就要演示，Dify 属于“加分探索项”，不要让它影响三个主任务的现场演示。优先保证主系统稳定。

---

## 一、三种部署方式怎么选

| 方式 | 适合场景 | 优点 | 缺点 |
|---|---|---|---|
| A. Docker Desktop 本地部署 | 课程要求私有化、有 1-2 小时安装时间 | 数据在本机、可用本地 Qwen | 镜像大、首次启动慢、占内存 |
| B. Dify Cloud + 临时隧道 | 明天演示、只想展示工作流 | 10 分钟可出界面 | 数据在云、需要公网隧道、隐私性弱 |
| C. 源码部署 | 需要二次开发 | 可控 | 需要 PostgreSQL/Redis/Weaviate/Node/Python，最复杂，不推荐 |

**推荐：**
- 有完整时间：选 A，本地 Docker；
- 明天就要演示：选 B 只做“工作流探索”展示，主系统仍用 PMF_WMS；
- 不要选 C，除非老师明确要求源码级改造。

---

## 二、方案 A：Docker Desktop 本地部署

### 1. 安装 Docker Desktop

1. 下载 Docker Desktop for Windows；
2. 安装时勾选 Use WSL 2 based engine；
3. 安装后重启电脑；
4. 打开 Docker Desktop，确认左下角 Engine running；
5. PowerShell 验证：

~~~powershell
docker --version
docker compose version
docker run hello-world
~~~

### 2. 下载 Dify

~~~powershell
cd <WORK_DIR>
git clone https://github.com/langgenius/dify.git
cd <WORK_DIR>/dify/docker
Copy-Item .env.example .env
~~~

如果 80 端口被占用，编辑 .env：

~~~text
EXPOSE_NGINX_PORT=8081
EXPOSE_NGINX_SSL_PORT=8443
~~~

当前 80/443 空闲，可以先不改。

### 3. 启动

~~~powershell
cd <WORK_DIR>/dify/docker
docker compose up -d
docker compose ps
~~~

首次会下载镜像，约 5-10GB，可能需要 10-30 分钟；内存建议至少 4GB 空闲。

查看日志：

~~~powershell
docker compose logs -f api
~~~

启动完成后打开：

~~~text
http://localhost/install
~~~

创建管理员账号。

### 4. 常用命令

~~~powershell
cd <WORK_DIR>/dify/docker
docker compose ps
docker compose logs -f api
docker compose down
docker compose up -d
~~~

不要随便执行 docker compose down -v，会删除数据卷。

---

## 三、方案 B：Dify Cloud + 临时隧道（最快）

适合明天演示，但数据在云端。

### 1. 注册 Dify Cloud

打开 https://cloud.dify.ai ，注册并创建 workspace。

### 2. 临时暴露本地 RAG 服务

Windows 安装 cloudflared：

~~~powershell
winget install --id Cloudflare.cloudflared
~~~

启动临时隧道：

~~~powershell
cloudflared tunnel --url http://127.0.0.1:8002
~~~

记下输出的 https://xxxx.trycloudflare.com 地址。

### 3. Dify Cloud 里创建 Chatflow

工作流节点：

~~~text
Start -> HTTP Request -> End
~~~

HTTP Request 配置：

- Method: POST
- URL: https://xxxx.trycloudflare.com/v1/chat
- Headers:
  - X-Internal-Token: dev-rag-token
  - Content-Type: application/json
- Body: JSON

~~~json
{
  "question": "{{#sys.query#}}",
  "kb_id": 17,
  "user_id": 3,
  "mode": "rag",
  "history": []
}
~~~

End 节点输出：

~~~text
{{#http_request.body.answer#}}
~~~

发布后即可在 Dify 里对话。

GraphRAG 版本把 mode 改成 graph 即可。

### 4. 安全提醒

- cloudflared 临时隧道相当于把本地 RAG 接口暴露到公网，仅演示期间使用，演示结束 Ctrl+C 关闭；
- 不要把 Neo4j 7687、MySQL 3306、Redis 6379 暴露到公网；
- Dify Cloud 的知识库数据在云端，不符合“完全本地隐私”的描述，答辩时要如实说明。

---

## 四、本地 Dify 接入本项目

### 1. 关键地址

在 Dify Docker 容器里访问 Windows 主机要用：

~~~text
http://host.docker.internal:8004
http://host.docker.internal:8002
http://host.docker.internal:8003
~~~

不要用 127.0.0.1，因为容器里的 127.0.0.1 是容器自己。

### 2. 方式 A：Dify HTTP 节点直接调 RAG（推荐，最稳）

节点：Start -> HTTP Request -> End

- URL: http://host.docker.internal:8002/v1/chat
- Header: X-Internal-Token: dev-rag-token
- Body:

~~~json
{
  "question": "{{#sys.query#}}",
  "kb_id": 17,
  "user_id": 3,
  "mode": "rag",
  "history": []
}
~~~

注意 kb_id=17、user_id=3 是当前 supervisor01 主管的演示知识库；换账号要同步改。

GraphRAG 版本：mode 改成 graph。

HTTP 节点如果默认走 SSRF 代理，要关闭 use SSRF proxy，否则访问 host.docker.internal 可能失败。

### 3. 方式 B：Dify LLM 节点接本地 Qwen

Settings -> Model Provider -> OpenAI-API-compatible：

- Base URL: http://host.docker.internal:8004/v1
- API Key: dev-llm-token
- Model name: qwen2.5-0.5b-instruct
- Context size: 4096 或 8192
- Max tokens: 512

注意：本地 llm-service 的 /v1/chat/completions 当前以非流式为主；Dify 如果强制流式可能不稳定，最稳仍是 HTTP 节点调 rag-service。

### 4. 方式 C：Dify 知识库（需要 embedding）

Dify 知识库需要 OpenAI 兼容的 /v1/embeddings。本项目当前 llm-service 主要提供 /v1/embed（内部接口），不是标准 /v1/embeddings；如果要用 Dify 知识库，需要先补一个标准 embeddings 端点，或者让 Dify 通过 HTTP 节点调 rag-service。

课程要求的“探索工作流和编排”用方式 A/B 已经足够，不必强上 Dify 知识库。

---

## 五、推荐演示的 Dify 工作流

### 工作流 1：RAG 问答

~~~text
Start
  -> HTTP Request: POST http://host.docker.internal:8002/v1/chat
  -> End: 输出 answer
~~~

Dify 执行记录里可以看到节点耗时和输入输出，这能证明“工作流编排”。

### 工作流 2：GraphRAG 问答

同上，mode 改为 graph。

### 工作流 3：先检索再回答（更完整）

~~~text
Start
  -> HTTP Request: POST /v1/retrieve（rag-service）
  -> HTTP Request: POST /v1/chat/completions（llm-service，带 context）
  -> End
~~~

这个更复杂，答辩时能讲“先检索、再生成”的编排；但配置时间更长，现场演示建议用工作流 1。

---

## 六、明天演示的建议

1. 主演示用 PMF_WMS 前端，Dify 只作为“工作流探索”补充；
2. 如果 Docker 没装好，不要在现场装 Docker，展示 DIFY_WORKFLOW.md 和已设计的节点即可；
3. 如果已经装好：打开 Dify 工作流 → 点 Run → 输入“冷冻库温度要求是多少？”→ 展示 HTTP 节点和最终答案；
4. 讲解顺序：
   - “这是 Dify 编排层，不是替代我们的系统；它通过 HTTP 调我们本地的 RAG 服务。”
   - “本地系统负责数据、向量、图谱和权限；Dify 负责流程编排。”
5. 不要声称 Dify 知识库也用了本地 BGE，除非真的补了 embeddings 端点。

---

## 七、部署验收清单

- Docker Desktop 运行正常；
- docker compose ps 所有服务 healthy；
- http://localhost/install 能打开；
- Dify 能创建工作流；
- HTTP 节点能访问 host.docker.internal:8002；
- 输入“冷冻库温度要求是多少？”能返回 -18℃；
- GraphRAG 模式能返回图谱命中；
- 演示结束关闭 cloudflared/临时隧道；
- 不把 3306/6379/7687 暴露公网。

---

## 八、当前结论

- 当前电脑没有 Docker，所以不能直接启动 Dify；
- 80/443 空闲、内存 16GB、磁盘足够，满足 Docker Desktop 部署条件；
- 明天最稳妥：**主系统照常演示，Dify 作为设计/工作流探索**；有时间和把握再上 Docker；
- 已有一个 DIFY_WORKFLOW.md 的三套设计，可直接作为答辩材料。


---

# 实际安装结果（2026-11-28 00:53）

本机 Docker Desktop 无法安装：当前 Windows 账户没有提升权限，Docker Desktop 安装需要 UAC/管理员；因此改用 WSL2 Ubuntu 24.04 内的 Docker Engine 29.1.3，效果等同本地 Docker 部署。

已实际完成：

- Dify 1.20.0 本地运行，默认端口 80；通过 Windows 本地代理访问 http://localhost；
- 管理账号：admin@example.com / <DIFY_ADMIN_PASSWORD>；
- 工作流应用：WMS知识问答-HTTP-RAG，已发布；app_id = bc9a7dc6-7ff3-4f94-a7b0-1f1ea1fe0856；
- 工作流结构：Start -> HTTP 请求（本地 RAG）-> Code 解析 JSON -> End；
- 已实测输入“冷冻库温度要求是多少？”，工作流输出包含 -18℃ 的完整答案；
- Dify 数据目录：WSL 内 /opt/dify/docker/volumes，重启不丢；
- Windows 启动脚本：<PROJECT_ROOT>/DIFY_START.ps1。

## 重启后的启动顺序

1. 启动 PMF_WMS 主项目服务（MySQL/Redis/Neo4j/llm/rag/graph/face/backend/front）；
2. 确认 RAG 8002 以 --host 0.0.0.0 启动；
3. 运行 DIFY_START.ps1（启动 WSL Docker、Dify、localhost 代理）；
4. 浏览器打开 http://localhost。

## 演示入口

1. 启动 PMF_WMS 主项目服务（RAG 8002 需要以 --host 0.0.0.0 启动）；
2. 运行 DIFY_START.ps1；
3. 浏览器打开 http://localhost；
4. 登录 admin@example.com / <DIFY_ADMIN_PASSWORD>；
5. 进入 工作室 -> WMS知识问答-HTTP-RAG -> 测试运行；
6. 输入：“冷冻库温度要求是多少？”；
7. 展示 Dify 工作流图、HTTP 节点执行记录、Code 节点和最终 answer。

## 本地 RAG 连通说明

Dify 容器内使用：

~~~text
http://host.docker.internal:8002/v1/chat
~~~

WSL 内通过 systemd 服务 rag-relay.service 把 WSL:8002 转发到 Windows 主机 RAG 8002。

Windows RAG 必须以 --host 0.0.0.0 启动，否则 WSL 容器无法访问。

已验证的工作流回答包含：

~~~text
冷库温度要求为 -18℃ 及以下，允许波动 ±2℃
~~~

## 注意

- WSL 使用 .wslconfig 关闭空闲超时，并用后台 keeper 保持会话；
- 如果电脑重启，先启动主项目 RAG，再运行 DIFY_START.ps1；
- 这是 WSL2 Docker Engine，不是 Docker Desktop；功能和镜像运行方式一致，课程演示足够；
- 如果老师要求“必须 Docker Desktop”，可以在有管理员权限的机器上按本文前面的 Docker Desktop 步骤重装，Dify DSL 可直接导入。


---

# 追加：Agent 任务模式工作流（2026-11-28）

除了 RAG 工作流，还新增并发布了第二个 Dify 应用：

- 应用名：WMS Agent 任务模式（Dify演示）
- app_id：dd00c4d7-0b52-4316-8a3e-93973549bf02
- 结构：Start → 选择 Agent 接口 → 调用 Agent API → 整理任务结果 → End
- 调用：PMF_WMS 后端 /agent/task、/agent/task/{id}/message、/agent/task/{id}/execute
- 已实测：新建鸡肉批次任务 → ready → 执行 → 创建批次 B20261128002

详细演示步骤见 DIFY_AGENT_WORKFLOW.md。
