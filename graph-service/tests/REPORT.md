# graph-service 真实测试报告

> 任务：阶段2 任务3（GraphRAG 基础）——PMF_WMS graph-service（Python FastAPI，127.0.0.1:8003）
> 测试日期：2026-11-21
> 本报告所有输出均来自真实执行，原始输出见同目录：
> `pytest_output.txt`、`smoke_output.txt`、`neo4j_evidence.txt`、`server_log.txt`。

## 1. 测试环境

| 项目 | 实际值 |
|---|---|
| 操作系统 | Windows（PowerShell 5.1 / 项目内 venv） |
| Python | 3.9.13（项目内虚拟环境 `graph-service/.venv`） |
| Web 框架 | fastapi 0.128.8 + uvicorn 0.39.0 |
| 图数据库 | Neo4j **2026.08.1**（community），bolt://127.0.0.1:7687，HTTP 7474 |
| Neo4j 认证 | 本地已关闭认证（`dbms.security.auth_enabled=false`），驱动 `auth=None` |
| Neo4j 驱动 | neo4j (Python) 5.28.8 |
| NLP | jieba 0.42.1（jieba.posseg） |
| 测试框架 | pytest 8.4.2、httpx 0.28.1 |
| 服务端口 | 8003（仅 127.0.0.1） |

依赖均为项目内安装（`.venv`），未安装全局依赖；未安装任何 Neo4j 插件。

## 2. 连通性验证（测试前置）

```python
from neo4j import GraphDatabase
d = GraphDatabase.driver("bolt://127.0.0.1:7687", auth=None)
with d.session() as s:
    assert s.run("RETURN 1 AS x").single()["x"] == 1
    print(s.run("CALL dbms.components() YIELD versions RETURN versions[0] AS v LIMIT 1").single()["v"])
```

真实结果：

```
RETURN 1 -> 1
Neo4j 版本 -> 2026.08.1（edition: community）
认证方式 -> auth=None（无需用户名/密码）
```

`GET /health` 真实响应（服务启动后）：

```json
{"status":"ok","neo4j":true,"backend":"neo4j","service":"graph-service",
 "version":"1.0.0","neo4j_version":"2026.08.1",
 "entity_label":"KbEntity","document_label":"KbDocument"}
```

## 3. 环境冲突与处理（重要）

### 3.1 现象

本机 Neo4j 实例**被另一个模块共用**：库内已有其他数据，且 `(:Entity).name` 上存在
唯一约束 `entity_key`（另见 `:Problem/:Category/:Difficulty/:Platform` 等标签与约束）。首次真实
ingest 报错：

```
Neo.ClientError.Schema.ConstraintValidationFailed:
Node(11405) already exists with label `Entity` and property `name` = '状态'
```

原因：契约模型要求不同知识库中同名实体各自成节点（ID 由 kb_id+name 决定），
而其他模块给 `:Entity.name` 加了全局唯一约束，两者不兼容。

### 3.2 处理原则

* 不删除、不修改其他模块的既有数据与约束（用户明确要求“不要动数据库已有数据”）；
* Neo4j 为 Community 版，只有一个用户库，无法新建独立 database；
* HTTP 契约（graph-service 对外接口）完全不变。

### 3.3 方案（已实现）

服务启动时自动探测 `SHOW CONSTRAINTS` 中是否存在其他模块的 `(:Entity).name` 唯一约束：

| 探测结果 | 使用的节点标签 | 说明 |
|---|---|---|
| 无冲突（干净 Neo4j） | `:Entity` / `:Document` | 严格按契约模型 |
| 有冲突（本机） | `:KbEntity` / `:KbDocument` | 自动隔离，关系类型仍为 CO_OCCURS/MENTIONS |
| 环境变量指定 | `GRAPH_ENTITY_LABEL` / `GRAPH_DOCUMENT_LABEL` | 可强制覆盖 |

`/health` 返回 `entity_label/document_label` 便于联调核对；README 第 7 节有切换说明。

### 3.4 冲突处理前后共享库快照（真实数据）

| 标签/关系 | 本服务写入前 | 本服务写入期间 | 本服务删除后 |
|---|---|---|---|
| `:Entity`（其他模块） | 734 | 734 | 734 |
| `:Problem`（其他模块） | 11994 | 11994 | 11994 |
| `:Category` / `:Difficulty` / `:Platform` | 9 / 6 / 2 | 9 / 6 / 2 | 9 / 6 / 2 |
| `:KbEntity`（本服务） | 0 | 25 | 0 |
| `:KbDocument`（本服务） | 0 | 2 | 0 |
| `:CO_OCCURS`（本服务） | 0 | 78 | 0 |
| `:MENTIONS`（本服务） | 0 | 26 | 0 |

结论：其他模块数据在测试全程**零变化**；本服务数据可完整清理。

## 4. 自动化测试（pytest，真实 Neo4j）

执行命令：

```powershell
cd <PROJECT_ROOT>\graph-service
$env:PYTHONPATH = (Get-Location).Path
.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

真实结果（完整输出见 `tests/pytest_output.txt`）：

```
============================= test session starts =============================
platform win32 -- Python 3.9.13, pytest-8.4.2, pluggy-1.6.0
rootdir: <PROJECT_ROOT>\graph-service
plugins: anyio-4.12.1
collecting ... collected 21 items

tests/test_extractor.py::test_extract_entities_contains_wms_terms PASSED                  [  4%]
tests/test_extractor.py::test_extract_entities_filters_stopwords_numbers_punctuation PASSED [  9%]
tests/test_extractor.py::test_entity_id_is_stable_and_kb_scoped PASSED                    [ 14%]
tests/test_extractor.py::test_split_units PASSED                                          [ 19%]
tests/test_extractor.py::test_cooccurrence_within_sentence PASSED                         [ 23%]
tests/test_extractor.py::test_cooccurrence_weight_accumulates_across_sentences PASSED     [ 28%]
tests/test_extractor.py::test_query_terms_include_entities PASSED                         [ 33%]
tests/test_extractor.py::test_query_terms_filters_stopwords PASSED                        [ 38%]
tests/test_extractor.py::test_pos_label_mapping PASSED                                    [ 42%]
tests/test_graph_api.py::test_01_health PASSED                                            [ 47%]
tests/test_graph_api.py::test_02_auth_required PASSED                                     [ 52%]
tests/test_graph_api.py::test_03_ingest_document_a PASSED                                 [ 57%]
tests/test_graph_api.py::test_04_graph_after_doc_a PASSED                                 [ 61%]
tests/test_graph_api.py::test_05_retrieve PASSED                                          [ 66%]
tests/test_graph_api.py::test_06_retrieve_no_match PASSED                                 [ 71%]
tests/test_graph_api.py::test_07_user_isolation PASSED                                    [ 76%]
tests/test_graph_api.py::test_08_ingest_document_b PASSED                                 [ 80%]
tests/test_graph_api.py::test_09_delete_doc PASSED                                        [ 85%]
tests/test_graph_api.py::test_10_delete_kb PASSED                                         [ 90%]
tests/test_graph_api.py::test_11_bad_request PASSED                                       [ 95%]
tests/test_sqlite_fallback.py::test_sqlite_ingest_graph_retrieve_delete PASSED            [100%]

============================= 21 passed in 5.06s ==============================
```

覆盖点：

| 文件 | 覆盖内容 |
|---|---|
| `test_extractor.py` | WMS 术语抽取、停用词/纯数字过滤、稳定 entity_id、句子切分、句内共现、跨句权重累计、查询词扩展、词性中文映射 |
| `test_graph_api.py` | /health、token 鉴权、ingest（幂等）、/v1/graph 结构、retrieve 命中/未命中、user_id 隔离、删除文档（含孤立实体清理）、删除 KB、重复删除幂等、400/422 参数错误 |
| `test_sqlite_fallback.py` | SQLite 回退存储同 API 语义：ingest→graph→retrieve→delete |

## 5. 真实服务启动与 HTTP 冒烟（8003）

### 5.1 启动

```powershell
cd <PROJECT_ROOT>\graph-service
$env:PYTHONPATH = (Get-Location).Path
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003 --log-level info
```

启动日志（真实，见 `tests/server_log.txt`）：

```
INFO:     Started server process [...]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8003 (Press CTRL+C to quit)
```

首次 `GET /health`（真实）：`{"status":"ok","neo4j":true,...}`，第 1 次重试即就绪。

### 5.2 冒烟脚本

```powershell
.venv\Scripts\python.exe tests\smoke_http.py
```

真实结果（完整输出见 `tests/smoke_output.txt`）：

```
冒烟测试结果
PASSED: 25  FAILED: 0
全部通过 ✅
```

### 5.3 冒烟关键步骤真实输出

**① 鉴权**：不带 token `POST /v1/retrieve` →

```json
401 {"ok":false,"code":"UNAUTHORIZED","message":"内部 token 校验失败：请求头 X-Internal-Token 缺失或错误"}
```

**② ingest 文档 A**（《WMS入库管理制度.txt》，3 个 chunk）：

```json
{"ok": true, "nodes": 21, "edges": 101, "chunks": 3, "units": 3,
 "kb_id": 92001, "doc_id": 92001, "backend": "neo4j",
 "sample_entities": ["WMS","仓储","管理系统","规定","仓库","管理员","入库","订单","供应商","商品"],
 "elapsed_ms": 1443.6}
```

**③ ingest 文档 B**（《WMS盘点与温湿度制度.md》，3 个 chunk）：

```json
{"ok": true, "nodes": 15, "edges": 37, "chunks": 3, "units": 3,
 "kb_id": 92001, "doc_id": 92002, "backend": "neo4j",
 "sample_entities": ["库存","盘点","仓库","主管","差异","财务部门","冷库","温度","摄氏度","湿度"],
 "elapsed_ms": 228.1}
```

**④ 图谱查询** `GET /v1/graph/92001?user_id=37` → `nodes=34, edges=138`，样例：

```json
node: {"id":"eeef91b88fa051460","name":"商品","category":"名词","type":"n","value":4,"label":"商品"}
edge: {"source":"e259f7bce0eef4d02","target":"eeef91b88fa051460","label":"共现","relation":"CO_OCCURS","weight":2}
```

用户隔离：`GET /v1/graph/92001?user_id=38` → `nodes=0, edges=0`。

**⑤ GraphRAG 检索** `POST /v1/retrieve`（query=“入库流程和质量检验有什么要求”）：

```
matched: ["入库", "质量检验", "质量"]
nodes=21 edges=80
context:
图谱命中实体：商品（名词，出现4次）、库存（名词，出现3次）、入库（名词，出现2次）……
实体关系：商品 与 入库 共现于《WMS入库管理制度.txt》（权重 2）；数量 与 入库 共现于《WMS入库管理制度.txt》（权重 2）……
文档线索：文档《WMS入库管理制度.txt》涉及实体：合格、订单、部门、管理系统、数量、库存、系统、质检员；文档《WMS盘点与温湿度制度.md》涉及实体：仓库、库存
```

未命中检索（query=“量子纠缠光合作用”）→ `matched: []`、`nodes=0 edges=0`，
context=`知识图谱中未找到与查询匹配的实体。`

**⑥ 删除文档 A** `DELETE /v1/doc/92001`：

```json
{"ok": true, "deleted": 121, "doc_id": 92001,
 "documents": 1, "relationships": 101, "entities": 19, "backend": "neo4j"}
```

删除后剩余 15 个节点（均为文档 B 实体）：`['主管','仓库','冷库','出库','原则','差异','库存','摄氏度','温度','温湿度','湿度','盘点','记录','记录仪','财务部门']`；
文档 A 独有实体 `质检员`、文档 B 实体 `盘点` 保留验证通过。
再次删除同一文档 → `deleted: 0`（幂等）。

**⑦ 删除知识库** `DELETE /v1/kb/92001`：

```json
{"ok": true, "deleted": 53, "kb_id": 92001,
 "documents": 1, "relationships": 37, "entities": 15, "backend": "neo4j"}
```

之后 `GET /v1/graph/92001?user_id=37` → `nodes=0, edges=0`（图已清空）。

**⑧ 收尾** `GET /health` → 200 OK；冒烟脚本自动清理测试 KB。

## 6. Neo4j 库内证据（`tests/neo4j_evidence.py`）

脚本通过 HTTP ingest 临时 KB（`kb_id=92101`，2 篇文档），再用 Neo4j 驱动直接核对库内模型。

真实输出（完整见 `tests/neo4j_evidence.txt`）：

```
== 写入后共享库快照 ==
{
  "Entity(其他模块)": 734,
  "KbEntity(本服务)": 25,
  "KbDocument(本服务)": 2,
  "CO_OCCURS(本服务)": 78,
  "MENTIONS(本服务)": 26,
  "Problem": 11994, "Category": 9, "Difficulty": 6, "Platform": 2
}

== Neo4j 实际节点/关系样例 ==
Document: {'doc_id': 92101, 'filename': 'Neo4j模型验证-入库制度.txt', 'kb_id': 92101, 'user_id': 37}
Document: {'doc_id': 92102, 'filename': 'Neo4j模型验证-库存盘点.md', 'kb_id': 92101, 'user_id': 37}
MENTIONS(count=1): {'filename': 'Neo4j模型验证-入库制度.txt', 'name': '仓库', 'type': 'n', 'value': 2}
CO_OCCURS: {'source': '仓储', 'target': '管理系统', 'weight': 1, 'doc_id': 92101}

== 本服务标签上创建的 schema ==
constraint: {'name': 'kbentity_entity_id_unique', 'labelsOrTypes': ['KbEntity'], 'properties': ['entity_id']}
constraint: {'name': 'kbdocument_doc_id_unique', 'labelsOrTypes': ['KbDocument'], 'properties': ['doc_id']}

DELETE /v1/kb -> {"ok": true, "deleted": 105, "kb_id": 92101,
                  "documents": 2, "relationships": 78, "entities": 25, "backend": "neo4j"}

== 删除后共享库快照 ==
{
  "Entity(其他模块)": 734,
  "KbEntity(本服务)": 0,
  "KbDocument(本服务)": 0,
  "CO_OCCURS(本服务)": 0,
  "MENTIONS(本服务)": 0,
  "Problem": 11994, "Category": 9, "Difficulty": 6, "Platform": 2
}
证据校验: PASS
```

模型验证结论：

* `Entity` 属性齐全：`entity_id, name, kb_id, user_id, type, value`；
* `Document` 属性齐全：`doc_id, kb_id, user_id, filename, chunk_count, updated_at`；
* `Entity-[:CO_OCCURS {doc_id, weight}]->Entity` 与 `Document-[:MENTIONS {count}]->Entity` 均真实存在；
* 删除文档/知识库后本服务节点、关系全部归零（无孤立实体残留）；
* 其他模块数据全程未变化。

## 7. 删除语义专项验证

| 场景 | 期望 | 实测 |
|---|---|---|
| 删除文档：删 Document 节点 | documents=1 | 通过 |
| 删除文档：删该 doc_id 的 CO_OCCURS | relationships=101（等于 ingest 返回 edges） | 通过 |
| 删除文档：清理孤立实体 | entities=19（文档 A 的 21 个实体中 2 个被文档 B 共享） | 通过 |
| 删除文档：保留其他文档实体 | 文档 B 的 15 个实体保留 | 通过 |
| 删除文档：重复删除幂等 | deleted=0 | 通过 |
| 删除 KB：清空整库 | deleted=53，图查询为 0 | 通过 |
| 删除 KB：重复删除幂等 | deleted=0 | 通过 |
| 用户隔离 | user_id=38 查询 user_id=37 的库 → 0 节点 | 通过 |
| 重复 ingest 同一 doc_id 幂等 | nodes/edges 数量一致 | 通过 |

## 8. SQLite 回退验证

命令：

```powershell
.venv\Scripts\python.exe -m pytest tests/test_sqlite_fallback.py -v
```

真实结果：`1 passed`（临时 SQLite 文件中完成 ingest→graph→retrieve→delete，用户隔离与删除幂等均验证）。
回退切换方式：`GRAPH_BACKEND=auto|neo4j|sqlite`（详见 README 第 9 节）。
本次验收默认使用 Neo4j（`backend=neo4j`），SQLite 仅在 Neo4j 连不上时自动启用。

## 9. 服务停止与最终状态

* 测试完成后已停止 8003 uvicorn 进程；
* 端口检查：`Get-NetTCPConnection -LocalPort 8003` → **8003 free（service stopped）**；
* 停止后 Neo4j 库状态：`KbEntity=0、KbDocument=0、CO_OCCURS=0`；其他模块 `Entity=734、Problem=11994` 不变；
* 测试数据未写入 MySQL，未改动 rag-service/backend/front 任何文件。

## 10. 结论

| 验收点 | 结论 |
|---|---|
| Neo4j 真实连接（auth=None，RETURN 1） | 通过 |
| 契约 6 个 HTTP 接口（health/ingest/retrieve/graph/delete doc/delete kb） | 通过 |
| jieba 实体抽取 + 句内共现 + 稳定实体 ID | 通过（21 单测） |
| Neo4j 图模型（节点/关系属性） | 通过（库内证据） |
| GraphRAG context 生成（命中实体/关系/文档线索） | 通过 |
| 删除文档/知识库 + 孤立实体清理 | 通过 |
| 用户隔离（kb_id+user_id） | 通过 |
| 内部 token 鉴权 | 通过（401） |
| SQLite 回退（可选） | 通过 |
| 不破坏共享 Neo4j 中其他模块数据 | 通过（734/11994 全程不变） |
| 测试后停止 8003 | 已完成 |

## 11. 复跑命令汇总

```powershell
cd <PROJECT_ROOT>\graph-service
$env:PYTHONPATH = (Get-Location).Path

# 单元 + 集成（真实 Neo4j）
.venv\Scripts\python.exe -m pytest tests -v

# 启动服务（另开终端）
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003

# 真实 HTTP 冒烟
.venv\Scripts\python.exe tests\smoke_http.py

# 库内证据（需服务运行）
.venv\Scripts\python.exe tests\neo4j_evidence.py
```


---

# 高级功能（契约 v2）验证记录（2026-11-26）

## 12. 任务与改动

任务：graph-service 多跳检索 / 路径 / 统计（对应 `docs/stage2_advanced_contract.md` 第 3 节）。

| 改动 | 说明 |
|---|---|
| `POST /v1/retrieve` 增加可选 `hops` | 默认 `1`（行为与 v1 完全一致），支持 `2`；非法值返回 400 中文错误 |
| `POST /v1/retrieve` 返回 `paths` | 最多 10 条，每条 `{"entities":[...],"docs":[...],"weight":n}`；保留 `nodes/edges/context/matched` 向后兼容 |
| 新增 `GET /v1/stats/{kb_id}?user_id=` | `{"ok":true,"entities":144,"documents":7,"relations":554,"kb_id":12}` |
| 版本 | `1.0.0` → `1.1.0`；现有 `/v1/graph`、`/v1/ingest`、DELETE 行为不变 |
| 存储层 | Neo4j 与 SQLite 回退实现同步支持 hops/paths/stats |

实现要点：
* `app/graph_store.py::build_paths()`：从命中实体出发 DFS 枚举 ≤hops 跳简单路径（无向、不重复节点），
  按实体集合去重（同一集合保留最高权重），按“权重降序、跳数升序”取前 10；
  `weight` = 路径上各边聚合权重之和；`docs` = 路径各边来源文档文件名并集（可跨文档）；
* Neo4j 子图扩展使用 `OPTIONAL MATCH (e)-[:CO_OCCURS*1..{hops}]-(n:Entity)`（hops 为 1/2 受控整数）；
* `relations` 取“去重实体对数”（与 `/v1/graph` 边数、契约 v2 样例一致）。

## 13. 契约样例核对（团队 E2E 数据 KB 12：7 篇文档）

验证脚本：`tests/check_contract_stats.py`（只读，不修改 KB12）；真实输出见 `tests/stats_contract_check.txt`。

```
GET /v1/stats/12?user_id=37 -> {"ok": true, "entities": 144, "documents": 7, "relations": 554, "kb_id": 12, "user_id": 37, "backend": "neo4j"}
GET /v1/graph/12 -> nodes: 144 edges: 554
POST /v1/retrieve kb=12 hops=2 -> matched: ['入库', '制度', '管理制度', '管理员', '出入库', '管理']
      | nodes: 80 edges: 160 paths: 10
paths sample: [{"entities": ["入库", "质检", "供应商"], "docs": ["入库管理制度.md", "出库与盘点制度.txt", "质量检验制度.md"], "weight": 7},
               {"entities": ["小时", "记录", "入库"], "docs": ["入库管理制度.md", "温湿度管理制度.docx", "质量检验制度.md"], "weight": 6}]
契约样例核对: PASS
预期 144/7/554 实际: 144 7 554
```

结论：`/v1/stats/12` 精确命中契约 v2 样例 `{"entities":144,"documents":7,"relations":554}`；
库内原始 CO_OCCURS 关系为 596 条，去重实体对为 554 条，说明契约 `relations` 语义 = 去重实体对数
（与 `/v1/graph` 边数一致），已按此实现。

## 14. 自动化测试（31 个用例：v1 21 + v2 新增 10）

命令：

```powershell
cd <PROJECT_ROOT>\graph-service
$env:PYTHONPATH = (Get-Location).Path
.venv\Scripts\python.exe -m pytest tests -v --tb=short
```

真实结果（完整输出见 `tests/pytest_advanced_output.txt`）：

```
collected 31 items
...
tests/test_graph_advanced.py::test_01_health_version PASSED
tests/test_graph_advanced.py::test_02_ingest_three_docs PASSED
tests/test_graph_advanced.py::test_03_retrieve_default_one_hop PASSED
tests/test_graph_advanced.py::test_04_retrieve_two_hops PASSED
tests/test_graph_advanced.py::test_05_paths_consistent_with_nodes PASSED
tests/test_graph_advanced.py::test_06_stats PASSED
tests/test_graph_advanced.py::test_07_stats_user_isolation PASSED
tests/test_graph_advanced.py::test_08_invalid_hops PASSED
tests/test_graph_advanced.py::test_09_no_match PASSED
tests/test_graph_advanced.py::test_10_delete_kb_and_stats_zero PASSED
...
tests/test_graph_api.py / tests/test_extractor.py / tests/test_sqlite_fallback.py 全部 PASSED
============================= 31 passed in 5.97s ==============================
```

v2 新增 10 个用例覆盖：版本/后端、3 篇文档 ingest、默认 hops=1（paths 2 实体）、hops=2（3 实体多跳路径）、
路径与节点一致性、stats 与 graph 一致、stats 用户隔离、hops 非法 400、未命中空 paths、删除后统计归零。

## 15. 真实 8003 高级冒烟（24/24 通过）

前置：`.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003`
命令：`.venv\Scripts\python.exe tests\smoke_advanced.py`
完整输出：`tests/advanced_smoke_output.txt`

关键真实输出：

```
[health] {"status":"ok","neo4j":true,"backend":"neo4j","service":"graph-service",
          "version":"1.1.0","neo4j_version":"2026.08.1",
          "entity_label":"KbEntity","document_label":"KbDocument"}

[ingest] doc=95001 nodes=20 edges=84 / doc=95002 nodes=7 edges=19 / doc=95003 nodes=6 edges=11（合计 114）

[hops=1 默认]
nodes: 22 edges: 80 matched: ["盘点","库存","入库"]
paths: 10 条，每条 2 个实体
例：{"entities":["库存","仓库"],"docs":["WMS库存盘点制度.md","WMS出库管理制度.txt"],"weight":3}

[hops=2]
nodes: 27 edges: 109 hops: 2
paths（最多10条）:
{"entities":["库存","仓库","主管"],"docs":["WMS库存盘点制度.md","WMS出库管理制度.txt"],"weight":6}
{"entities":["管理员","仓库","库存"],"docs":["WMS入库管理制度.txt","WMS库存盘点制度.md","WMS出库管理制度.txt"],"weight":5}

[stats] {"ok":true,"entities":27,"documents":3,"relations":109,"kb_id":95001,"user_id":37,"backend":"neo4j"}
graph nodes: 27 edges: 109  → relations 与 /v1/graph 去重边数一致（原始 CO_OCCURS=114）

[用户隔离] user_id=38 -> {"entities":0,"documents":0,"relations":0}
[参数校验] hops=3 -> 400 {"ok":false,"code":"BAD_REQUEST","message":"hops 只支持 1~2（默认 1）"}
[清理] DELETE /v1/kb -> {"ok":true,"deleted":144,"documents":3,"relationships":114,"entities":27}
       删除后 stats -> {"entities":0,"documents":0,"relations":0}

高级功能冒烟测试结果
PASSED: 24  FAILED: 0
全部通过 ✅
```

## 16. v1 接口回归（真实 8003，25/25 通过）

在 `1.1.0` 服务上重跑 v1 冒烟 `tests/smoke_http.py`（完整输出 `tests/smoke_output_v2.txt`）：
`PASSED: 25  FAILED: 0 全部通过 ✅` —— 证明新增 `hops/paths/stats` 未破坏原有
health/ingest/retrieve/graph/delete/token 鉴权/用户隔离等已通过 E2E 的接口行为。

## 17. Neo4j 数据完整性核对

| 对象 | 测试前 | 测试后 | 结论 |
|---|---|---|---|
| 其他模块 `:Entity` | 734 | 734 | 未变 |
| 其他模块 `:Problem` | 11994 | 11994 | 未变 |
| 本服务测试 KB 94001（pytest） | 0 | 0 | 已清理 |
| 本服务测试 KB 95001（冒烟） | 0 | 0 | 已清理 |
| 团队 E2E KB12 | 144 实体/7 文档/554 去重关系 | 144/7/554 | 只读，未修改 |
| 本服务总量（测试后） | — | `KbEntity=144、KbDocument=7`（全部属于 KB12） | 测试数据无残留 |

`8003` 当前状态：**运行中**，`version=1.1.0`，`backend=neo4j`，供前后端联调使用
（本次测试未停止服务；v1 报告第 9 节的“已停止”仅指 2026-11-21 当次）。

## 18. 复跑命令

```powershell
cd <PROJECT_ROOT>\graph-service
$env:PYTHONPATH = (Get-Location).Path

# 1) 全量测试（真实 Neo4j，31 用例）
.venv\Scripts\python.exe -m pytest tests -v

# 2) 启动服务（若未运行）
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8003

# 3) v2 高级冒烟 + v1 回归冒烟
.venv\Scripts\python.exe tests\smoke_advanced.py
.venv\Scripts\python.exe tests\smoke_http.py

# 4) 契约样例核对（KB12，只读）
.venv\Scripts\python.exe tests\check_contract_stats.py
```

