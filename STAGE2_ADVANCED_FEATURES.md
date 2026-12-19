# 阶段2高级功能完成说明（RAG / GraphRAG / 前端）

> 基础版已完成并保留；本文件记录本轮新增的高级功能、真实测试与使用方式。
> 服务：llm 8004（Qwen + BGE）、rag 8002、graph 8003、Spring 8088、Vite 8080、Neo4j 7687。

---

## 一、高级功能清单

### 1. BGE 语义向量（替换基础哈希向量）
- 本地部署 BAAI/bge-small-zh-v1.5（95.8MB，SHA256 已校验），llm-service 新增 POST /v1/embed（512 维、L2 归一化、query 指令）。
- rag-service 新增 EMBEDDING_PROVIDER=auto|http_bge|hash，默认 auto；BGE 不可用自动回退 hash，/health 返回实际 embedding。
- 新增 GET /v1/stats?kb_id&user_id、POST /v1/reindex?kb_id&user_id。
- demo KB 12 已 reindex：8 块；hash→BGE 对比：
  - “冷冻库温度” hash top1=入库 0.2325 → BGE top1=温湿度 0.6293；
  - “冷库温度范围” hash top3 无温湿度 → BGE top1 0.6546；
  - “盘点差异” hash 0.2956 → BGE 0.4967。
- 测试：test_units 24、test_bge_provider 39、test_rag_service 111、test_llm_http 26，全部 PASS。

### 2. SSE 流式问答 + 过程时间线
- 后端新增 GET /kb/{kbId}/chat/stream?question=&mode=rag|graph，SseEmitter 180s，事件：
  stage / retrieval / graph / token / done / error。
- 真实测试：rag 模式 95 事件、8.3s；graph 模式 98 事件、12.4s；data 全部合法 JSON，done 含 answer/provider/citations。
- 前端 AI 页：fetch SSE 解析、打字机、步骤时间线（检索→图谱扩展→生成）、自动非流式回退。

### 3. 统计 / 检索 / 历史 / 服务状态接口
- GET /kb/{kbId}/stats：文档/块/字符/实体/关系/问答数/文档类型/embedding/llm/graph。
- GET /kb/overview：当前用户聚合指标。
- GET /kb/{kbId}/search?q&topK：语义检索（BGE）返回 topK 片段+分数。
- GET /kb/{kbId}/messages?limit：问答历史。
- GET /ai/status：Qwen/BGE/RAG/Neo4j/人脸 5 项在线状态（1s 探测）。
- 实测：KB12 stats 7/8/2049/144/554；search top1 温湿度 0.6104；overview 全字段；messages 正常；status 全在线。

### 4. GraphRAG 多跳/路径
- graph-service v1.1：/v1/retrieve 支持 hops=1|2，返回 paths（entities/docs/weight，最多10条）；新增 /v1/stats/{kb_id}。
- 实测 KB12：144 实体/554 关系；graph 模式 SSE 的 graph 事件含 nodes/edges/matched/context/paths。
- 前端 GraphRAG 迷你图谱：ECharts force 图、命中节点橙色高亮、未命中降透明、显示实体/关系/命中实体。

### 5. AI 能力中心（前端）
- 路由 /ai-center，菜单“AI能力中心”。
- 4 指标卡（知识库/文档/向量块/图谱实体关系）、5 服务状态、3 张 ECharts（文档类型饼图/各库文档数/图谱规模）、4 功能入口、3 步演示模式。
- “我的 AI 身份”卡：GET /face/status 显示绑定状态/质量分/更新时间，按钮跳个人中心；打通任务1与任务2/3。

### 6. 前端问答增强
- 引用卡片 + 右侧来源面板（文件名/相关度/完整片段/chunk）。
- 语音输入（webkitSpeechRecognition）与语音播报（SpeechSynthesis）。
- 复制 / 导出 Markdown。
- 知识库页：统计条、语义检索测试 Tab（top5 相似度/片段）、图谱节点搜索/分类筛选/力导向-环形布局/点击高亮邻接。

### 7. 普通 AI 对话本地回退
- 原 DeepSeek key 失效时 /ai/chat 返回 401；现 AiServiceImpl 在 DeepSeek 调用失败时自动调用本地 Qwen（llm-service OpenAI 兼容接口）。
- 实测 /ai/chat：“用一句话说明WMS”返回本地模型中文回答；AI 助手普通模式可用。

### 8. Dify 接入端点
- llm-service 新增 POST /v1/chat/completions（OpenAI 兼容，Bearer dev-llm-token 或 X-Internal-Token）。
- 已提供 DIFY_WORKFLOW.md 三套工作流设计；Dify 实例未安装。

---

### 9. AI 任务型 Agent（已并入 AI 助手，本轮新增）
- AI 助手新增“Agent 任务”模式（原独立菜单移除，旧 /agent 重定向）。
- Agent 模式支持：先问答（库存/批次/货物/仓库/待办）→ 再布置任务。
- 覆盖任务中心 8 类创建操作：新增批次、入库、出库、质检、盘点、库存调整、次品处理、温湿度上传。
- AI 追问缺失要点 → 生成任务卡片 → 用户点击“一键执行” → 通过 AgentBackendClient 调现有 REST 接口落库。
- 安全：动作白名单 + 角色权限（主管/仓库管理员；温湿度含质检员）+ 归属隔离 + 执行前二次校验 + 幂等。
- 持久化：agent_task 表（backend/PMF/sql/agent_task.sql），刷新可恢复。
- 额外支持多批次质检/入库/盘点/次品、仓库级出库/库存调整；上下文“这些批次”可直接续接。
- 额外支持仓库级批量库存调整：源仓库→目标仓库、全部库存、自动选空库位；并支持“空库位随便选/按库存多少移动”这类自然语言。
- 实测：库存问答、待办问答均正常；8 类操作均生成卡片并执行成功（批次 B20261127002、入库 I20261127001、质检 C20261127001、盘点 P20261127001、出库 O20261127001、次品 D20261127001、调整 A20261127001、温湿度上传）；非主管 1303；前端构建通过。
- 语义回归矩阵 33/33 PASS（详见 AGENT_SEMANTIC_TEST_REPORT.md）。
- 详见 AGENT_FEATURE.md。
---

## 二、端到端测试

| 测试 | 结果 |
|---|---|
| 基础 E2E（7 种文档/RAG/GraphRAG/更新/下载/删除/隔离） | **26/26 PASS**（BGE 模式下重跑） |
| SSE rag/graph | 200、text/event-stream、95/98 事件、done 合法 |
| stats/search/overview/messages/status | 全部 200，字段与契约一致 |
| rag 测试 | 24 + 39 + 111 + 26 PASS |
| graph 测试 | 31 pytest + 24 v2 冒烟 + 25 v1 回归 PASS |
| 前端构建 | npm run build 成功 |
| AI Center UI | 真实后端数据：1 库/7 文档/8 块/144 实体/554 关系；5 服务在线；身份卡未绑定；演示模式 |
| AI 流式 UI | 真实 SSE：时间线 ✓、回答 -18℃、引用 3 条、provider local_http |
| GraphRAG UI | 图谱命中、ECharts canvas、引用、步骤 |
| 知识库页 | 统计条 7/8/144/554；语义检索 top5 带百分比；图谱搜索/筛选/布局 |

---

## 三、启动顺序（当前已运行）

1. Neo4j: F:\neo4j\...\bin> neo4j.bat console（JAVA_HOME=JDK24；本地演示关闭认证）
2. llm-service 8004：cd llm-service; .\start.bat（加载 Qwen + BGE）
3. rag-service 8002：cd rag-service; $env:EMBEDDING_PROVIDER='auto'; .\start.bat
4. graph-service 8003：cd graph-service; .\run.ps1
5. Spring Boot 8088；Vite 8080
6. 浏览器 http://localhost:8080，测试账号 apitest01 / 123456

> 换电脑需重新下载 Qwen2.5-0.5B 与 bge-small-zh-v1.5；模型路径见 llm-service README。

---

## 四、已知限制

- BGE 为 512 维小模型，不是最强 embedding；可升级 bge-large 或 BGE-M3。
- 向量库仍是 SQLite + NumPy；可升级 Milvus/pgvector。
- 上传解析同步；大文件需要异步/SSE 进度。
- SSE token 是后端按分片推送（非 native token streaming），视觉上等价；可接 transformers TextIteratorStreamer 做真 token 流。
- 本地 Qwen 0.5B 复杂推理有限，回答质量依赖检索。
- Neo4j 本地演示关闭认证；生产需恢复。
- Dify 未安装，仅完成工作流设计与兼容端点。