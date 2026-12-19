# 阶段2 任务2/3：RAG 与 GraphRAG 智能对话模块（完成说明）

> 项目：PMF_WMS（Spring Boot 3.5.4 + Vue3 + MySQL + Redis + JWT）
> 范围：阶段2任务2（RAG 智能对话）+ 任务3（GraphRAG 智能对话）
> 原则：先完成基本功能，再叠加高级能力；当前版本已在本机真实跑通。

---

## 一、任务要求逐条对照

### 任务2：基于 RAG 和大模型的智能对话

| PDF 要求 | 实现 | 验证 |
|---|---|---|
| 选择、下载并本地部署一个小模型，或用 API 接入大模型 | 本地部署 Qwen2.5-0.5B-Instruct（CPU，transformers），封装 llm-service（8004）；保留 DeepSeek API / 抽取式 fallback | 模型加载约 8.8s，生成约 5-9s；RAG 回答 provider=local_http |
| 针对不同用户/原系统资料构建相互隔离的本地隐私信息库 | 每用户独立 KB（user_id 隔离），MySQL 元数据 + 本地文件 + 本地向量库；接口校验 JWT userId 与 KB 归属 | E2E：user38 无法列出/问答/下载 user37 的 KB，返回 1201/1202 |
| 用户/管理员可上传、下载、更新、删除（多类型） | 支持 txt/md/pdf/docx/xlsx/csv；上传、下载原文件、PUT 替换、DELETE；前端知识库页完整操作 | E2E 7 种类型上传全部 status=1；下载字节数一致；更新后检索到新内容；删除后列表/图谱同步 |
| 文件到向量数据库的转换、实时嵌入与更新 | rag-service 解析→分块→512 维向量→SQLite 向量库（float32 BLOB，numpy 余弦检索）；doc_id 覆盖更新 | 上传后 chunk_count>0；更新后旧内容不再命中、新内容命中；删除后检索为空 |
| 结合 RAG 搭建私有化智能对话/问答界面 | AI 页新增 RAG 知识库模式：检索 top3→本地 Qwen 生成→引用来源；前端显示 [1][2] 文件名/相关度/片段/provider | UI 实测：问“冷冻库温度”回答 -18℃ + 3 条引用，provider=local_http |
| 探索工作流/编排（Dify，加分） | 已提供 Dify 接入所需的 OpenAI 兼容端点 + 两套工作流设计（见 DIFY_WORKFLOW.md） | Dify 实例未安装；端点用 Bearer 实测 200 |

### 任务3：基于 GraphRAG 和大模型的智能对话

| PDF 要求 | 实现 | 验证 |
|---|---|---|
| 隐私库文件到图数据库的转换、图的实时嵌入与更新 | graph-service 对上传文档 chunks 做 jieba 实体抽取 + 句内共现关系，写入 Neo4j；更新/删除文档时同步删/重建图 | E2E：上传后 graph_status=1；图谱 144 实体/554 关系；删除文档后节点边同步减少 |
| 提供 RAG/GraphRAG 可选界面，或提示词融合 | AI 页模式下拉：普通问答 / RAG 知识库 / GraphRAG；GraphRAG 先取子图 context，再注入 RAG prompt | UI 实测：GraphRAG 回答 + 图谱命中 40 实体/80 关系 + 引用 |
| 结合 Neo4j 等工具，前端知识图谱可视化 | graph-service 提供 /v1/graph；知识库页“知识图谱”Tab 用 ECharts force graph 展示节点/关系，支持缩放/拖拽/点击节点信息 | UI 实测：ECharts canvas 渲染，144 实体/554 关系（截取前 300） |
| 结合 GraphRAG 搭建私有化问答界面 | 同上 GraphRAG 模式，回答会使用 graph_context；前后端联动 | E2E + 浏览器 UI 均通过 |

---

## 二、系统架构

~~~text
Vue3（知识库页 / AI 页）
  │ /api/kb/**（JWT）
  ▼
Spring Boot 8088
  ├─ MySQL：kb_knowledge_base / kb_document / kb_chat_message
  ├─ 文件：<WORK_DIR>/project/upload/kb/{userId}/uuid（非公开，鉴权下载）
  ├─ rag-service 8002：解析、分块、512 维哈希向量、SQLite 向量库、检索、chat
  ├─ graph-service 8003：jieba 实体/关系、Neo4j（7687）、子图检索
  └─ llm-service 8004：Qwen2.5-0.5B-Instruct CPU 推理（OpenAI 兼容 + /v1/generate）
~~~

- 隐私隔离：JWT userId 是唯一入口；KB、文档、向量、图节点均带 user_id；后端每次查询校验归属。
- 模型选择：默认本地 Qwen；llm-service 不可用时自动回退抽取式回答；配置有效 DEEPSEEK_API_KEY 时可切云端。
- 图谱隔离：Neo4j 中本模块用 :KbEntity/:KbDocument 标签，避免与本机其他模块的 :Entity/:Problem 冲突。

---

## 三、启动步骤（本机）

### 1. 基础服务
- MySQL（本机 3306）
- Redis（可选，6379）
- Neo4j：本机 F:\neo4j\...，已启动；本模块本地演示关闭了认证：
~~~powershell
$env:JAVA_HOME='D:\IDEA\jdk-24_windows-x64_bin\jdk-24.0.1'
cd F:\neo4j\neo4j-community-2026.08.1-windows\neo4j-community-2026.08.1\bin
.\neo4j.bat console
~~~
- 执行建表：backend/PMF/sql/kb_rag.sql（3 张表；已执行）。

### 2. 本地模型 llm-service（8004）
~~~powershell
cd <PROJECT_ROOT>\llm-service
.\start.bat
# 或 .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8004
~~~
模型目录：<WORK_DIR>\llm-models\qwen2.5-0.5b-instruct（约 942MB）。
健康：curl http://127.0.0.1:8004/health

### 3. RAG / Graph 服务
~~~powershell
cd <PROJECT_ROOT>\rag-service
$env:LLM_PROVIDER='auto'
$env:LLM_SERVICE_URL='http://127.0.0.1:8004'
$env:LLM_SERVICE_TOKEN='dev-llm-token'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002

cd <PROJECT_ROOT>\graph-service
.\run.ps1
~~~
健康：8002/health、8003/health。

### 4. 后端 / 前端
- IDEA 运行 PmfApplication（8088），或 backend\PMF> .\mvnw.cmd spring-boot:run。
- front> npm run dev（8080），打开 http://localhost:8080。

---

## 四、使用步骤

1. 用测试账号 apitest01 / 123456 登录（或自己的账号）。
2. 侧边栏进入“知识库”：新建知识库；上传 txt/md/pdf/docx/xlsx/csv；查看状态/块数/大小；更新/下载/删除。
3. 点“开始问答”→ AI 页自动带 kbId+mode=rag；或点“GraphRAG 问答”→ mode=graph。
4. AI 页顶部可切换模式/知识库；RAG 回答下方显示引用来源；GraphRAG 额外显示图谱命中实体/关系。
5. 知识库页“知识图谱”Tab 查看 Neo4j 图谱可视化（ECharts）。
6. 当前演示数据：用户 apitest01 有一个 WMS制度知识库（7 个文档：入库/出库/质检/温湿度/安全/库位/供应商）。

---

## 五、后端接口（前端统一加 /api，全部 JWT）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /kb/list | 当前用户知识库 |
| POST | /kb | 新建 {name,description} |
| PUT | /kb/{kbId} | 重命名/描述 |
| DELETE | /kb/{kbId} | 删除 KB + 向量 + 图 + 文件 |
| GET | /kb/{kbId}/documents | 文档列表 |
| POST | /kb/{kbId}/documents | multipart file 上传 + 同步解析/向量/图 |
| PUT | /kb/documents/{docId} | 替换文件并重建 |
| DELETE | /kb/documents/{docId} | 删除文档 + 向量 + 图 + 文件 |
| GET | /kb/documents/{docId}/download | 鉴权下载原文件 |
| GET | /kb/{kbId}/graph?limit=300 | Neo4j 图谱 nodes/edges |
| POST | /kb/{kbId}/chat | {question,mode:"rag|graph",history} -> answer/provider/citations/graph |

内部服务契约见 docs/stage2_ai_contract.md；rag-service 8002 / graph-service 8003 均强制 X-Internal-Token。

---

## 六、测试证据（真实执行）

| 测试 | 结果 |
|---|---|
| rag-service 单元 + HTTP 集成 | 24 + 93 断言通过（含多文档 top1 回归 bug） |
| graph-service pytest + 真实 Neo4j 冒烟 | 21 + 25 断言通过 |
| 后端 + MySQL + rag + graph + llm E2E | 26/26 PASS（7 种文档、RAG/GraphRAG、更新、下载、删除、用户隔离） |
| 前端构建 | npm run build 成功（echarts 独立分包） |
| 浏览器 UI | 知识库页/图谱 canvas/RAG 回答+引用/GraphRAG 答案+图谱命中/密码登录 均实测通过 |
| 本地模型 | Qwen2.5-0.5B CPU 加载+生成成功，RAG provider=local_http |

E2E 明细：STAGE2_E2E_REPORT.md。
截图：docs/ui_knowledge.png、ui_ai_rag.png、ui_graphrag_final2.png。

---

## 七、高级功能与后续

已加入的高级能力：
- 本地 Qwen2.5-0.5B 部署（不是纯抽取式）；
- 多 provider 自动回退：local_http → extractive；配置 DeepSeek key 可切云端；
- GraphRAG 图谱上下文注入 + Neo4j 真实图数据库；
- 文档类型覆盖 7 种；更新/删除同步向量与图；
- 引用来源、provider、图谱命中展示；
- OpenAI 兼容端点，供 Dify 等工作流工具接入（见 DIFY_WORKFLOW.md）。

后续可做：
- 向量库从 SQLite 升级 Milvus Lite/Chroma/pgvector；
- 嵌入从哈希向量升级 BGE-small-zh；
- 大文件异步解析 + 状态轮询、SSE 流式输出；
- GraphRAG 社区摘要/多跳检索、实体消歧；
- Dify 实例部署并导入工作流。

---

## 八、已知限制

1. 本地模型是 0.5B，复杂推理能力有限；回答质量优先依赖检索结果。
2. 向量嵌入目前是中文分词+字符 n-gram 哈希向量，不是语义 embedding；长文档语义召回不如 BGE 类模型。
3. 上传解析/向量化是同步的；超大 PDF 可能超过前端 60s 超时（可后续异步）。
4. Neo4j 本地演示关闭了认证，生产环境务必恢复认证（修改 conf 后重启并设置密码）。
5. 本机 Neo4j 与其他模块共用，graph-service 用 :KbEntity/:KbDocument 隔离标签；若独占可设 GRAPH_ENTITY_LABEL=Entity。
6. Dify 未安装，只完成了接入端点与工作流设计；需在 Dify 中实际导入验证。
7. 演示知识库只建在 apitest01 账号，其他账号需自己新建/上传。

---

## 九、文件清单

- 后端：backend/PMF/src/main/java/com/neuedu/pmf/controller/KbController.java、service/KbService.java、service/impl/KbServiceImpl.java、client/RagClient.java、client/GraphClient.java、entity/Kb*、mapper/Kb*、vo/Kb*；sql/kb_rag.sql；application.yaml 增加 rag/graph/kb 配置。
- RAG 服务：rag-service/（app/*.py、README.md、start.bat、tests/）。
- Graph 服务：graph-service/（app/*.py、README.md、run.ps1、tests/）。
- 本地模型：llm-service/（app/main.py、README.md、start.bat）；模型在 <WORK_DIR>/llm-models/qwen2.5-0.5b-instruct。
- 前端：front/src/pages/knowledge/index.vue、pages/ai/index.vue、utils/kb.js、router/index.js、layouts/MainLayout.vue。
- 文档：本文件、DIFY_WORKFLOW.md、STAGE2_E2E_REPORT.md。

---

## 十、高级功能（本轮新增，详见 STAGE2_ADVANCED_FEATURES.md）

- BGE 语义向量（bge-small-zh-v1.5）+ 实例已 reindex；
- SSE 流式问答 + 时间线 + 打字机 + 引用面板；
- /kb/{id}/stats、/kb/overview、/kb/{id}/search、/kb/{id}/messages、/ai/status；
- GraphRAG 多跳路径（hops=2、paths）与图谱高亮；
- AI 能力中心（指标/服务状态/ECharts/演示模式/我的 AI 身份）；
- 语音输入与播报、复制/导出 Markdown；
- 普通 AI 问答在 DeepSeek 不可用时回退本地 Qwen；
- Dify OpenAI 兼容端点与工作流设计。

演示闪光点与 5 分钟话术见 STAGE2_HIGHLIGHTS.md。
