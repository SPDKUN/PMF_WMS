# PMF_WMS graph-service（GraphRAG 基础 + 高级服务）

> 阶段2 任务3：在 PMF_WMS 上实现 Neo4j 实体关系图 + GraphRAG 检索。
> Python FastAPI，监听 `127.0.0.1:8003`，接口严格按 `docs/stage2_ai_contract.md` 第 2 节实现，
> 并按 `docs/stage2_advanced_contract.md` 第 3 节扩展多跳检索 / 共现路径 / 图谱统计（v1.1.0）。
> 同一目录下另有 `tests/REPORT.md`，记录真实测试环境、命令与原始输出。

## 1. 能力概览

| 接口 | 方法 | 说明 |
|---|---|---|
| `/health` | GET | 探活，`{"status":"ok","neo4j":true}` |
| `/v1/ingest` | POST | 接收 rag-service 的 chunks，jieba 抽实体 + 共现关系写 Neo4j |
| `/v1/retrieve` | POST | 按 query 匹配实体，取 1~2 跳子图，生成 `context` 与共现路径 `paths`（v2：可选 `hops`） |
| `/v1/graph/{kb_id}` | GET | 前端 ECharts 可直接使用的 `nodes/edges` |
| `/v1/stats/{kb_id}` | GET | 图谱规模统计 `entities/documents/relations`（v2 新增） |
| `/v1/doc/{doc_id}` | DELETE | 删文档图数据（Document、该 doc 的 CO_OCCURS、孤立实体） |
| `/v1/kb/{kb_id}` | DELETE | 删整库图数据 |
| `/` | GET | 服务信息（调试用，不鉴权） |

* 内部鉴权：除 `/`、`/health` 外，所有接口要求请求头 `X-Internal-Token: dev-graph-token`
  （可用环境变量 `GRAPH_INTERNAL_TOKEN` 覆盖）。
* 所有服务只监听 127.0.0.1。

## 2. 目录结构

```
graph-service/
├── app/
│   ├── main.py           # FastAPI 入口：路由、参数校验、统一错误格式
│   ├── config.py         # 环境变量配置（端口、token、Neo4j、抽取参数、限额）
│   ├── extractor.py      # jieba.posseg 实体抽取 + 句子/窗口共现 + 稳定 entity_id + 查询词扩展
│   ├── graph_store.py    # 图存储：Neo4j 主实现 + SQLite 回退 + 标签冲突自动隔离 + context 生成
│   ├── errors.py         # GraphError / StoreUnavailable
│   └── __init__.py
├── tests/
│   ├── REPORT.md              # 真实测试报告（环境、命令、原始输出、结论）
│   ├── test_extractor.py      # 抽取单元测试（不依赖 Neo4j）
│   ├── test_graph_api.py      # HTTP 集成测试（TestClient + 真实 Neo4j）
│   ├── test_sqlite_fallback.py# SQLite 回退测试
│   ├── test_graph_advanced.py # v2 高级功能测试（多跳/路径/统计）
│   ├── smoke_http.py          # 对真实启动的 8003 做端到端冒烟（v1 全量回归）
│   ├── smoke_advanced.py      # v2 高级功能真实 HTTP 冒烟
│   ├── neo4j_evidence.py      # 库内证据：图模型、删除彻底性、不破坏他人数据
│   ├── conftest.py
│   ├── pytest_output.txt          # v1 真实 pytest 输出
│   ├── pytest_advanced_output.txt # v1+v2 全量 pytest 输出
│   ├── smoke_output.txt           # v1 真实冒烟输出
│   ├── smoke_output_v2.txt        # v2 服务上的 v1 冒烟回归输出
│   ├── advanced_smoke_output.txt  # v2 高级冒烟真实输出
│   ├── check_contract_stats.py   # 契约样例核对脚本（KB12 只读）
│   ├── stats_contract_check.txt   # 契约样例（KB12 144/7/554）核对输出
│   ├── neo4j_evidence.txt     # 真实库内证据输出
│   ├── server_log.txt         # v1 服务日志
│   └── server_log_advanced.txt# v2 服务日志
├── requirements.txt
├── run.ps1               # 一键启动脚本
└── README.md
```

## 3. 快速开始

```powershell
cd <PROJECT_ROOT>\graph-service

# 1) 创建项目内虚拟环境（不要装全局依赖）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) 启动（默认 127.0.0.1:8003；需 Neo4j 已运行）
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003 --log-level info
# 或： .\run.ps1

# 3) 探活
curl.exe -s http://127.0.0.1:8003/health
# {"status":"ok","neo4j":true,"backend":"neo4j","service":"graph-service","version":"1.1.0","neo4j_version":"2026.08.1","entity_label":"KbEntity","document_label":"KbDocument"}
```

前置条件：Neo4j 已在 `bolt://127.0.0.1:7687` 运行；本机演示环境已关闭认证，
驱动使用 `GraphDatabase.driver(uri, auth=None)`（`RETURN 1` 实测通过，见 REPORT）。

## 4. 配置（环境变量）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `GRAPH_HOST` / `GRAPH_PORT` | `127.0.0.1` / `8003` | 监听地址/端口 |
| `GRAPH_INTERNAL_TOKEN` | `dev-graph-token` | 内部调用 token（`X-Internal-Token`），空字符串=关闭鉴权 |
| `NEO4J_URI` | `bolt://127.0.0.1:7687` | Neo4j Bolt 地址 |
| `NEO4J_USER` / `NEO4J_PASSWORD` | 空 / 空 | 都为空时使用 `auth=None`（本地关闭认证） |
| `NEO4J_DATABASE` | 空（默认库） | 指定数据库名（Community 版只有一个用户库） |
| `GRAPH_BACKEND` | `auto` | `auto`：Neo4j 优先，失败回退 SQLite；`neo4j`：强制；`sqlite`：强制回退 |
| `GRAPH_SQLITE_PATH` | `data/graph.db` | SQLite 回退文件路径 |
| `GRAPH_ENTITY_LABEL` / `GRAPH_DOCUMENT_LABEL` | 空（自动） | 强制指定 Neo4j 标签，见第 7 节 |
| `GRAPH_MAX_CHUNKS_PER_INGEST` | `500` | 单次 ingest chunk 上限 |
| `GRAPH_DEFAULT_TOP_K` / `GRAPH_MAX_TOP_K` | `10` / `30` | retrieve 返回实体数 |
| `GRAPH_DEFAULT_LIMIT` / `GRAPH_MAX_LIMIT` | `300` / `1000` | graph 接口节点上限 |
| `GRAPH_MIN_ENTITY_LEN` / `GRAPH_MAX_ENTITY_LEN` | `2` / `30` | 实体名长度过滤 |
| `GRAPH_SENTENCE_WINDOW_CHARS` | `120` | 超过该长度的句子按逗号/顿号切窗口 |
| `GRAPH_MAX_CONTEXT_CHARS` | `2400` | retrieve context 最大字符数 |
| `GRAPH_DEFAULT_RETRIEVE_HOPS` / `GRAPH_MAX_RETRIEVE_HOPS` | `1` / `2` | 多跳检索深度（v2，默认 1，最大 2） |
| `GRAPH_MAX_RETRIEVE_PATHS` | `10` | retrieve 返回 `paths` 条数上限（v2） |

## 5. HTTP API（契约 v1 + v2 高级扩展）

统一请求头（除探活外）：

```
X-Internal-Token: dev-graph-token
Content-Type: application/json
```

错误格式（4xx/5xx 统一）：

```json
{"ok": false, "code": "BAD_REQUEST|UNAUTHORIZED|GRAPH_UNAVAILABLE|INTERNAL_ERROR", "message": "中文原因"}
```

### 5.1 POST /v1/ingest

请求（rag-service `chunks_data` 可直接作为 `chunks` 传入）：

```json
{
  "kb_id": 1, "doc_id": 1, "user_id": 37, "filename": "a.pdf",
  "chunks": [{"chunk_id": "1-c0", "index": 0, "text": "WMS仓储管理系统规定……"}]
}
```

成功 200：

```json
{"ok": true, "nodes": 12, "edges": 20,
 "chunks": 3, "units": 3, "kb_id": 1, "doc_id": 1, "backend": "neo4j",
 "sample_entities": ["WMS", "仓储", "入库"], "elapsed_ms": 143.5}
```

语义：
* 同一 `doc_id` 重复 ingest 幂等（先清理旧图数据再重建，可用于“替换文档”）；
* `nodes` = 本文档涉及的实体数，`edges` = 本文档内的实体对（共现关系）数；
* 实体 `value` = 该实体在所有文档中的出现次数总和，`MENTIONS.count` = 本文档内出现次数。

### 5.2 POST /v1/retrieve

```json
{"query": "入库流程和质量检验要求是什么", "kb_id": 1, "user_id": 37, "top_k": 10, "hops": 2}
```

* `hops`：可选，默认 `1`（与 v1 行为完全一致），支持 `2` 多跳；非法值返回 400；
* 向后兼容：`nodes/edges/context/matched` 字段语义不变，另新增 `paths/hops`。

成功 200（`hops=2` 示例）：

```json
{
  "ok": true,
  "nodes": [{"id":"ea...","name":"入库","category":"名词","type":"n","value":2,"label":"入库"}],
  "edges": [{"source":"ea...","target":"eb...","label":"共现","relation":"CO_OCCURS","weight":2}],
  "context": "图谱命中实体：入库（名词，出现2次）……\n实体关系：入库 与 质量检验 共现于《WMS入库管理制度.txt》（权重 2）……",
  "paths": [
    {"entities": ["库存", "仓库", "主管"],
     "docs": ["WMS库存盘点制度.md", "WMS出库管理制度.txt"],
     "weight": 6}
  ],
  "hops": 2,
  "matched": ["入库", "质量检验"],
  "backend": "neo4j",
  "elapsed_ms": 18.6
}
```

语义：query 先经 jieba 分词 + 2~6 字滑窗生成候选词，与实体名做双向包含匹配 →
命中实体按 `hops` 取 1~2 跳共现子图 → 生成 `context`（含命中实体、实体关系+来源文档、文档线索），
并从命中实体出发枚举共现路径写入 `paths`（最多 10 条）：

* `entities`：路径上的实体名（`hops=1` 为 2 个实体，`hops=2` 可能出现 3 个实体）；
* `docs`：路径各条边来源文档的文件名并集（可跨文档，说明该路径贯穿多个文档）；
* `weight`：路径上各边聚合 weight 之和（同一实体对跨文档共现合并后的权重）。
  同一实体集合的多条路径只保留权重最高的一条，整体按权重降序排列。
未命中时返回空 nodes/edges/paths 且 `context = "知识图谱中未找到与查询匹配的实体。"`。

### 5.3 GET /v1/graph/{kb_id}?user_id=37&limit=300

返回 ECharts graph 直接可用的数据（节点/边均按 `kb_id + user_id` 过滤）：

```json
{
  "ok": true,
  "nodes": [{"id":"ea...","name":"库存","category":"名词","type":"n","value":3,"label":"库存"}],
  "edges": [{"source":"ea...","target":"eb...","label":"共现","relation":"CO_OCCURS","weight":2}],
  "kb_id": 1, "user_id": 37, "limit": 300, "backend": "neo4j"
}
```

* `category` 为中文词性类别（名词/动名词/简称/英文/专有名词…），方便前端图例；
* 同一实体对在多个文档共现时按 `sum(weight)` 聚合成一条边；
* 边端点一定在 `nodes` 中；`user_id` 可省略（不传时仅按 kb 过滤，联调请始终传）。

### 5.4 DELETE /v1/doc/{doc_id}

```json
{"ok": true, "deleted": 121, "doc_id": 92001,
 "documents": 1, "relationships": 101, "entities": 19, "backend": "neo4j"}
```

删除内容：Document 节点、该 `doc_id` 的全部 CO_OCCURS 关系、以及删除后不再被任何文档
MENTIONS 的孤立实体（同时重算剩余实体 `value`）。文档不存在时返回 `deleted: 0`（幂等）。

### 5.5 DELETE /v1/kb/{kb_id}

```json
{"ok": true, "deleted": 53, "kb_id": 92001,
 "documents": 1, "relationships": 37, "entities": 15, "backend": "neo4j"}
```

删除该 KB 下全部 Document、Entity 及关系。可带 `?user_id=37` 进一步限定用户。
重复删除返回 `deleted: 0`。

### 5.6 GET /health

```json
{"status":"ok","neo4j":true,"backend":"neo4j","service":"graph-service","version":"1.0.0",
 "neo4j_version":"2026.08.1","entity_label":"KbEntity","document_label":"KbDocument"}
```

Neo4j 不可用且回退 SQLite 时：`{"status":"ok","neo4j":false,"backend":"sqlite",...}`；
完全不可用时：`{"status":"degraded","neo4j":false,"backend":"none"}`。

### 5.7 GET /v1/stats/{kb_id}?user_id=37（v2 新增）

成功 200：

```json
{"ok": true, "entities": 144, "documents": 7, "relations": 554, "kb_id": 12}
```

* `entities`：该 KB 下实体节点数（与 `/v1/graph` 节点数一致）；
* `documents`：该 KB 下文档节点数；
* `relations`：**去重后的实体对数**（同一实体对跨多个文档共现时合并计 1 条，与 `/v1/graph` 的边数一致）；
  库内原始 CO_OCCURS 关系条数会略大于该值（如 KB12：原始 596 → 去重 554）；
* `user_id` 可选：传入则严格按用户过滤（联调请始终传 JWT 用户）。

真实核对（团队 E2E 的 KB 12，7 篇文档）：`/v1/stats/12` 返回
`{"entities":144,"documents":7,"relations":554}`，与契约 v2 样例数字完全一致，
且与 `/v1/graph/12`（144 节点 / 554 边）一致。

## 6. 实体与共现抽取规则

实现位于 `app/extractor.py`：

1. `jieba.posseg` 分词+词性标注；
2. 只保留名词性词性与英文：`n / nr / ns / nt / nz / ng / nrt / nrfg / vn / eng / j / an`；
3. 过滤停用词（中英文功能词表）、纯数字/金额/区间（如 `75`、`2-8`、`75%`）、无中英文字符的 token；
4. 长度 2~30（中文按字符计，`WMS` 可保留）；
5. 句子切分：`。！？；!?;\n\r`；超过 120 字的句子再按 `，,、` 切窗口；
6. 同一句/窗口内不同实体两两共现，`weight += 1`；同一对实体跨句累计；
7. `entity_id = "e" + sha1(f"{kb_id}|{归一化名称}")[:16]`，只由 `kb_id`+名称决定，跨文档/跨进程稳定；
   英文统一小写作为归一化 key（展示保留原大小写，如 `WMS`）。

实测样例（冒烟文档 A，3 个 chunk）：抽出 21 个实体、101 条共现边，样例实体：
`WMS/仓储/管理系统/规定/仓库/管理员/入库/订单/供应商/商品`。

## 7. Neo4j 图模型

契约模型（干净 Neo4j 上默认使用）：

```cypher
(:Entity   {entity_id, name, kb_id, user_id, type, value})
(:Document {doc_id, kb_id, user_id, filename, chunk_count, updated_at})
(:Entity)-[:CO_OCCURS {doc_id, weight, kb_id, user_id}]->(:Entity)   // 每条边对应一个文档内的实体对
(:Document)-[:MENTIONS {count}]->(:Entity)                            // count = 该实体在文档内出现次数
```

* `CO_OCCURS` 无方向语义：写入时按 `entity_id` 字典序固定方向，避免重复反向边；
* 唯一约束：实体 `entity_id`、文档 `doc_id`；索引：`(kb_id,user_id)`、`kb_id`、关系 `CO_OCCURS.doc_id`。

### ⚠️ 共享 Neo4j 的标签自动隔离（本机已触发）

本机 Neo4j（`2026.08.1`，community）**同时被另一个模块使用**：库内已有
11994 个 `:Problem`、734 个 `:Entity` 等数据，且 `(:Entity).name` 上有唯一约束 `entity_key`。
该约束与“实体名可跨知识库重名”的契约模型冲突（实测写 `状态` 等常见词会报
`ConstraintValidationFailed`）。为**不破坏其他模块数据**，服务启动时自动探测：

* 无该约束 → 严格使用契约标签 `:Entity` / `:Document`；
* 检测到该约束 → 自动改用隔离标签 `:KbEntity` / `:KbDocument`
  （关系类型仍为 `CO_OCCURS` / `MENTIONS`，**HTTP 返回完全不变**）；
* `/health` 的 `entity_label` / `document_label` 字段可核对当前实际标签；
* 强制指定：`GRAPH_ENTITY_LABEL=KbEntity GRAPH_DOCUMENT_LABEL=KbDocument`；
* 若以后 Neo4j 可独占，删除约束 `entity_key` 或换库后，设置
  `GRAPH_ENTITY_LABEL=Entity GRAPH_DOCUMENT_LABEL=Document` 即可回到严格契约标签。

实测（见 `tests/neo4j_evidence.txt`）：本服务写入期间 `:KbEntity=25`、`:KbDocument=2`、
`:CO_OCCURS=78`、`:MENTIONS=26`；删除 KB 后全部归零；期间其他模块
`:Entity` 仍为 734、`:Problem` 仍为 11994（未受任何影响）。

## 8. GraphRAG 检索 context 生成

`app/graph_store.py::build_context` 生成三段式纯文本，直接作为 rag-service `/v1/chat` 的
`graph_context` 使用：

```
图谱命中实体：入库（名词，出现2次）、质量检验（名词，出现1次）……
实体关系：入库 与 质量检验 共现于《WMS入库管理制度.txt》（权重 2）；……
文档线索：文档《WMS入库管理制度.txt》涉及实体：入库、质检员、订单；……
```

真实冒烟输出节选（完整见 `tests/smoke_output.txt`）：

```
matched: ["入库", "质量检验", "质量"]
nodes=21 edges=80
context:
图谱命中实体：商品（名词，出现4次）、库存（名词，出现3次）、入库（名词，出现2次）……
实体关系：商品 与 入库 共现于《WMS入库管理制度.txt》（权重 2）；数量 与 入库 共现于《WMS入库管理制度.txt》（权重 2）……
文档线索：文档《WMS入库管理制度.txt》涉及实体：合格、订单、部门、管理系统、数量、库存、系统、质检员；……
```

多跳共现路径（`hops=2`，真实输出节选，完整见 `tests/advanced_smoke_output.txt`）：

```json
paths: [
  {"entities": ["库存", "仓库", "主管"],
   "docs": ["WMS库存盘点制度.md", "WMS出库管理制度.txt"],
   "weight": 6},
  {"entities": ["管理员", "仓库", "库存"],
   "docs": ["WMS入库管理制度.txt", "WMS库存盘点制度.md", "WMS出库管理制度.txt"],
   "weight": 5}
]
```

路径可直接作为 GraphRAG 的“多跳证据”交给大模型（例如说明“库存—仓库—主管”跨盘点/出库两份制度文档关联）。

## 9. SQLite 回退（GRAPH_BACKEND）

Neo4j 不可用时可自动降级到 SQLite 图存储（同一 API、同一抽取逻辑）：

| 配置 | 行为 |
|---|---|
| `GRAPH_BACKEND=auto`（默认） | 先连 Neo4j，失败则用 `data/graph.db`（SQLite）并打 WARNING |
| `GRAPH_BACKEND=neo4j` | 强制 Neo4j；连不上时 `/v1/*` 返回 503 `GRAPH_UNAVAILABLE` |
| `GRAPH_BACKEND=sqlite` | 强制 SQLite（无 Neo4j 也可演示） |

SQLite 表：`documents / entities / mentions / cooccurs`，语义与 Neo4j 模型一致，
已由 `tests/test_sqlite_fallback.py` 覆盖（ingest→graph→retrieve→delete 全通过）。
注意：SQLite 仅作降级演示，生产/验收优先 Neo4j。

## 10. 测试与真实验证

```powershell
cd <PROJECT_ROOT>\graph-service
$env:PYTHONPATH = (Get-Location).Path

# 1) 全量单元 + 集成测试（真实 Neo4j，含 v2 高级功能）
.venv\Scripts\python.exe -m pytest tests -v

# 2) 真实启动 8003 后，另开终端跑 HTTP 冒烟
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003
.venv\Scripts\python.exe tests\smoke_http.py      # v1 全量回归
.venv\Scripts\python.exe tests\smoke_advanced.py  # v2 多跳/路径/统计

# 3) 库内证据（需 8003 运行）：图模型、删除彻底性、不破坏他人数据
.venv\Scripts\python.exe tests\neo4j_evidence.py

# 4) 契约样例核对（只读；默认核对团队 E2E 的 KB12 -> 144/7/554）
.venv\Scripts\python.exe tests\check_contract_stats.py
```

实测结果（v1 于 2026-11-21；v2 高级功能于 2026-11-26 在 v1.1.0 上复测）：

| 项目 | 结果 | 证据文件 |
|---|---|---|
| pytest 全量（31 个用例：v1 21 + v2 10） | **31 passed in 5.97s** | `tests/pytest_advanced_output.txt` |
| v1 真实 8003 HTTP 冒烟（v1.1.0 回归） | **PASSED: 25  FAILED: 0** | `tests/smoke_output_v2.txt` |
| v2 高级真实 HTTP 冒烟（多跳/路径/统计） | **PASSED: 24  FAILED: 0** | `tests/advanced_smoke_output.txt` |
| 契约样例核对（KB12 144/7/554） | **PASS** | `tests/stats_contract_check.txt` |
| Neo4j 库内证据（v1） | **PASS**（模型/删除/隔离均符合预期） | `tests/neo4j_evidence.txt` |
| uvicorn 服务日志 | 记录真实请求状态码 | `tests/server_log.txt` / `tests/server_log_advanced.txt` |

关键真实数据：
* v1：ingest 文档 A（3 chunks）→ `nodes=21, edges=101`；文档 B → `nodes=15, edges=37`；
  `GET /v1/graph/92001` → `nodes=34, edges=138`；删除文档 A → `deleted=121`；删除 KB → `deleted=53` 图归零；
* v2：3 篇文档 ingest → 边数合计 114；`hops=1` → 22 节点/80 边/10 条 2 实体路径；
  `hops=2` → 27 节点/109 边/10 条路径（含 3 实体路径，如 `库存→仓库→主管` 权重 6，
  docs 跨 `WMS库存盘点制度.md` 与 `WMS出库管理制度.txt`）；
* v2 stats：`entities=27, documents=3, relations=109`（= 去重实体对数 = `/v1/graph` 边数；原始关系 114）；
* v2 契约样例：团队 E2E 的 KB12（7 文档）→ `{"entities":144,"documents":7,"relations":554}`，与契约 v2 样例完全一致；
* v2 用户隔离：`user_id=38` 查询 KB12/95001 均为 0；`hops=3` 返回 400 中文错误；
* 删除 KB 后统计与图均归零；测试 KB 94001/95001 已清理，KB12 只读未修改；其他模块数据 734/11994 不变。

## 11. 与 Spring Boot（8088）联调约定

| Spring Boot 动作 | graph-service 调用 |
|---|---|
| 上传/替换文档，rag-service 返回 `chunks_data` | `POST /v1/ingest`，body `{kb_id, doc_id, user_id, filename, chunks: chunks_data}` |
| `GET /kb/{kbId}/graph?limit=300` 代理 | `GET /v1/graph/{kbId}?user_id={当前JWT用户}&limit=300`，原样返回 `nodes/edges` |
| `GET /kb/{kbId}/stats` 聚合统计 | `GET /v1/stats/{kbId}?user_id={当前JWT用户}`，取 `entities/documents/relations` 作为 `entityCount/relationCount`（v2） |
| `DELETE /kb/documents/{docId}` | `DELETE /v1/doc/{docId}` |
| `DELETE /kb/{kbId}` | `DELETE /v1/kb/{kbId}`（可带 `?user_id=`） |
| GraphRAG 问答 | 先 `POST /v1/retrieve` 取 `context`，再把 `context` 作为 `graph_context` 调 rag-service `/v1/chat`（`mode:"graph"`） |

* 请求头必须带 `X-Internal-Token: dev-graph-token`；
* 所有请求都带 `user_id`（=JWT userId）以保证知识库/文档隔离；
* 建议后端 HTTP 超时 ≥ 10s（ingest 首次 jieba 加载约 1s）；
* 服务不可用错误码建议后端映射为契约中的 `1206 graph 服务不可用`。

## 12. 已知限制 / 与契约的偏差

1. **Neo4j 标签自动隔离**：因共享 Neo4j 上其他模块的 `:Entity.name` 唯一约束，本机实际使用
   `:KbEntity` / `:KbDocument`（HTTP 契约完全不变；干净库自动用 `:Entity` / `:Document`），见第 7 节。
2. `entity_id` 格式为 `e` + 16 位 sha1 十六进制（契约只要求“kb_id+name 稳定哈希”，示例中的
   `e1` 仅为示意）；前端只需把返回的 `id` 原样使用。
3. `GET /v1/graph` 与 `POST /v1/retrieve` 的 `user_id` 实现为可选参数（契约示例带 user_id）：
   传入则严格按用户过滤；不传仅按 kb 过滤。后端联调请始终传 `user_id`。
4. `/health`、`/` 不要求 token，方便探活；其余接口强制。
5. 成功响应在契约字段之外附带了 `backend/elapsed_ms/sample_entities/matched/terms` 等排障字段，
   不影响后端按契约字段解析。
6. 共现抽取是基础版：窗口内两两共现 + 权重累计，未做指代消解/关系类型识别（任务3基础版范围）。
7. Neo4j Community 版只有一个用户库，无法为 graph-service 单独建 database，故用标签隔离方案。
8. 本服务不修改 MySQL、不修改 Neo4j 中其他模块的数据。
9. **v2 多跳/路径**：`hops` 默认 1、最大 2（契约要求支持 2）；非法值返回 400。`paths` 最多 10 条，
   `weight` 为路径各边聚合权重之和，`docs` 为路径各边来源文档的文件名并集。
10. **v2 统计语义**：`/v1/stats` 的 `relations` 取“去重实体对数”，与 `/v1/graph` 边数、
    契约 v2 样例（144 实体/7 文档/554 关系）一致；库内原始 CO_OCCURS 关系条数会更大
    （如 KB12 原始 596 → 去重 554），如需原始值可直接查 Neo4j。
11. 当前运行版本 `1.1.0`；v1 全部接口行为不变（v1 的 21 个 pytest 与 25 项冒烟在 1.1.0 上回归通过）。

## 13. 真实测试摘要（复跑方式见第 10 节）

| 步骤 | 真实输出 |
|---|---|
| pytest 全量（v1+v2） | `31 passed in 5.97s` |
| v1 冒烟回归（v1.1.0） | `PASSED: 25  FAILED: 0 / 全部通过 ✅` |
| v2 高级冒烟 | `PASSED: 24  FAILED: 0 / 全部通过 ✅` |
| 图谱（v1 冒烟） | 34 节点 / 138 边（2 篇文档） |
| 删除文档 | `deleted=121, relationships=101, entities=19, documents=1` |
| 删除 KB | `deleted=53`，之后 `nodes=0, edges=0` |
| v2 多跳 | `hops=1: 22节点/80边` → `hops=2: 27节点/109边`，paths 含 3 实体跨文档路径 |
| v2 统计 | KB95001 `27/3/109`；契约样例 KB12 `144/7/554 PASS` |
| Neo4j 证据 | v1 本服务 `KbEntity=25/KbDocument=2/CO_OCCURS=78/MENTIONS=26` → 删除后全 0；他人数据 734/11994 不变 |
| 8003 | 当前运行中（v1.1.0，供联调）；测试 KB 已清理 |

## 14. 文件清单（运行/交付相关）

```
app/__init__.py  app/config.py  app/errors.py  app/extractor.py  app/graph_store.py  app/main.py
requirements.txt  run.ps1  README.md
tests/REPORT.md
tests/test_extractor.py  tests/test_graph_api.py  tests/test_sqlite_fallback.py  tests/test_graph_advanced.py
tests/smoke_http.py  tests/smoke_advanced.py  tests/neo4j_evidence.py  tests/check_contract_stats.py  tests/conftest.py
tests/pytest_output.txt  tests/pytest_advanced_output.txt
tests/smoke_output.txt  tests/smoke_output_v2.txt  tests/advanced_smoke_output.txt
tests/stats_contract_check.txt  tests/neo4j_evidence.txt
tests/server_log.txt  tests/server_log_advanced.txt
```
