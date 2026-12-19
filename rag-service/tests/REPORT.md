# rag-service 测试报告（阶段2 任务2 + 高级功能：RAG / BGE 语义向量 / 统计）

- 被测服务：`<PROJECT_ROOT>\rag-service`（FastAPI，127.0.0.1:8002）
- 测试日期：2026-11-21（基础版）、2026-11-26（高级功能：BGE / stats / reindex）
- 测试方式：真实创建 `.venv`、真实启动 uvicorn 8002、真实 HTTP 请求；另用 Lead 的 Spring Boot 后端（8088）跑通端到端 case
- 契约：`docs/stage2_ai_contract.md`（基础）、`docs/stage2_advanced_contract.md`（高级）

## 1. 测试环境

~~~text
OS:      Windows-11-10.0.26200-SP0
Python:  3.12.14 (main, Sep  1 2026, 14:17:39) [MSC v.1944 64 bit (AMD64)]
venv:    rag-service/.venv（用 python 创建）
依赖:    fastapi==0.115.6, uvicorn==0.34.0, python-multipart==0.0.20, pydantic==2.14.4,
         numpy==2.3.5, jieba==0.42.1, pypdf==7.1.0, python-docx==1.2.0, openpyxl==3.1.5, requests==2.34.2
测试用:  fpdf2==2.8.6（仅生成中文 PDF 样例，不是运行时依赖）
~~~

## 2. 启动命令（真实执行）

~~~powershell
cd <PROJECT_ROOT>\rag-service
$env:LLM_PROVIDER="auto"
$env:LLM_SERVICE_URL="http://127.0.0.1:8004"
$env:LLM_SERVICE_TOKEN="dev-llm-token"
$env:RAG_MODEL_DIR="<PROJECT_ROOT>\rag-service\models\qwen2.5-0.5b-instruct"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --log-level info
~~~

真实启动日志：

~~~text
2026-11-21 15:17:51,895 INFO [rag.api] rag-service 0.1.0 启动，配置: {"host": "127.0.0.1", "port": 8002, "data_dir": "<PROJECT_ROOT>\rag-service\data", "embedding": "hash-512", "embedding_dim": 512, "chunk_size": 500, "chunk_overlap": 80, "llm_provider_config": "auto", "llm_service_url": "http://127.0.0.1:8004", ...}
2026-11-21 15:17:52,099 INFO [rag.api] LLM provider 状态: {"configured": "auto", "resolved": "local_http", "llm_service_url": "http://127.0.0.1:8004", "llm_service_online": true, ...}
INFO:     Uvicorn running on http://127.0.0.1:8002 (Press CTRL+C to quit)
~~~

## 3. 测试数据（tests/data，脚本可再生成）

**生成命令**：`.venv\Scripts\python.exe tests\make_sample_docs.py`

| 文件 | 类型 | 编码/格式 | 大小 | 入库 chunks | chars |
|---|---|---|---|---|---|
| wms_inbound.txt | 入库管理制度 | UTF-8 txt | 1463 B | 2 | 535 |
| wms_outbound.md | 出库管理制度 | UTF-8 md | 1385 B | 2 | 508 |
| wms_inventory_gbk.txt | 盘点管理制度 | **GBK** txt | 866 B | 1 | 467 |
| wms_quality.docx | 质检管理制度 | docx | 37436 B | 1 | 438 |
| wms_temperature.pdf | 温湿度管理制度 | 中文 PDF（fpdf2+simhei） | 28485 B | 1 | 478 |

另在集成测试中动态生成 `wms_sku_sample.xlsx`（验证可选 xlsx 解析）和 `_temp制度.md`（多文档回归 case）。

## 4. 测试 1：单元测试（parser / chunker / embedder）

命令：`.venv\Scripts\python.exe tests\test_units.py`

~~~text
单元测试 1/3：parser 文档解析
[PASS] txt UTF-8 解析
[PASS] txt GBK 解析
[PASS] pdf 解析（含中文提取）
[PASS] docx 解析
[PASS] txt UTF-8 BOM 解析
[PASS] exe 不支持类型 -> UNSUPPORTED_TYPE
[PASS] 空文件 -> EMPTY_TEXT
[PASS] 损坏 PDF -> PARSE_ERROR

单元测试 2/3：chunker 分块
[PASS] 分块数量 > 1
[PASS] 每块长度 <= 500
[PASS] chunk_index 连续
[PASS] 相邻块存在 80 字重叠（抽查 40 字）
[PASS] 短文本单块
[PASS] 空白文本返回空列表

单元测试 3/3：embedder 哈希向量
[PASS] embedding 名称 hash-512
[PASS] 向量维度 512
[PASS] L2 归一化
[PASS] 确定性（同文本同向量）
[PASS] 相关文本相似度高于无关文本
[PASS] jieba 分词可用
[PASS] embed_query 维度 512
[PASS] embed_query L2 归一化
[PASS] embed_query 让相关文档得分更高
[PASS] embed_query 确定性

单元测试结果：PASS=24 FAIL=0
~~~

## 5. 测试 2：HTTP 集成测试（真实 uvicorn 8002）

命令：`.venv\Scripts\python.exe tests\test_rag_service.py`

覆盖链路：`/health → token 校验 → ingest(txt/md/docx/pdf/GBK/xlsx) → 错误码 → retrieve 质量 → chat(rag/history/graph/无结果) → DELETE doc → DELETE kb → 复查为空`，含多文档知识库回归 case。

### 5.1 provider=extractive（离线模式，首轮验证）

~~~text
PASS=85 FAIL=0 TOTAL=85
目标服务 provider=extractive embedding=hash-512
chat 回答示例（extractive，真实输出）：
根据知识库资料，关于「入库流程中，到货登记和上架分别有什么时限要求？」可以确认：
[1] ...2 小时内完成收货登记并生成待检任务。
[2] 四、时限要求 - 待检任务须在到货后 2 小时内创建。- 当日到货原则上当日完成上架，最迟不超过到货后 24 小时。
以上内容摘自知识库原文，未使用大模型生成。来源：[1] wms_inbound.txt（块 1）；[2] wms_inbound.txt（块 2）。
~~~

### 5.2 provider=auto → local_http（llm-service 就绪后，最终版）

~~~text
health = {"status": "ok", "embedding": "hash-512", "llm": "local_http", "llm_provider_config": "auto", "llm_service_online": true, "documents": 7, "chunks": 8, "version": "0.1.0"}
...
[PASS] chat provider 合法
provider = local_http
answer = [1][2] 下 / 1. 到货登记：货车到达后，收货员核对供应商送货单与采购订单，2 小时内完成收货登记并生成待检任务。 / 2. 上架：系统按库位推荐规则生成上架任务，叉车司机在 24 小时内完成上架并回传库位。
citations = [('wms_inbound.txt', '1001-c0', 0.3078), ('wms_inbound.txt', '1001-c1', 0.112), ('wms_quality.docx', '1004-c0', 0.0768)]
[PASS] chat 带 history -> 200
history answer = [1][2] 盘点差异由仓库主管和采购主管审批。
...
PASS=93 FAIL=0 TOTAL=93
目标服务 provider=local_http embedding=hash-512
~~~

### 5.3 错误码（真实响应）

| 场景 | HTTP | 真实响应 |
|---|---|---|
| 上传 virus.exe | 415 | `{"ok":false,"code":"UNSUPPORTED_TYPE","message":"暂不支持的文件类型：.exe（支持 txt/md/pdf/docx/xlsx/csv）"}` |
| 上传空文件 | 400 | `{"ok":false,"code":"EMPTY_TEXT","message":"上传文件为空"}` |
| 上传损坏 PDF | 400 | `{"ok":false,"code":"PARSE_ERROR","message":"PDF 解析失败：Stream has ended unexpectedly"}` |
| 无/错 X-Internal-Token | 401 | `{"ok":false,"code":"UNAUTHORIZED","message":"X-Internal-Token 校验失败"}` |

### 5.4 检索质量（多文档 KB，provider=local_http 最终版，真实输出）

| 查询 | top3（文件名#块(score)） | 期望文档是否在 top3 |
|---|---|---|
| 入库验收需要经过哪些步骤 | wms_quality.docx#0(0.169)、wms_inbound.txt#0(0.160)、wms_temperature.pdf#0(0.066) | 是 |
| 出库为什么必须先进先出 | wms_outbound.md#0(0.361)、wms_outbound.md#1(0.197)、wms_quality.docx#0(0.044) | 是 |
| 盘点出现差异如何复盘处理 | wms_inventory_gbk.txt#0(0.580)、wms_inbound.txt#0(0.116)、wms_inbound.txt#1(0.095) | 是 |
| 来料质检的抽样比例是多少 | wms_quality.docx#0(0.240)、wms_inbound.txt#0(0.156)、wms_temperature.pdf#0(0.037) | 是 |
| 冷库的温度范围是多少 | wms_temperature.pdf#0(0.290)、wms_sku_sample.xlsx#0(0.038)、wms_inventory_gbk.txt#0(0.030) | 是 |

5/5 命中；score 严格降序；返回字段 `chunk_id/doc_id/filename/index/text/score` 完整。

## 6. 测试 3：LLM provider 接入与回退（mock llm-service）

命令：`.venv\Scripts\python.exe tests\test_llm_http.py`

覆盖：mock llm-service 在线时走 local_http（含 X-Internal-Token、messages/max_tokens/temperature 透传）；
不可用时回退 extractive；DeepSeek 无 key/不可用时回退 extractive；无检索结果明确说“未找到”；
**高置信命中但模型说“未找到”/退化回答时抽取式兜底**。

~~~text
测试 1/4：mock llm-service 可用时 provider=local_http  PASS ×12
测试 1.5/4：高置信命中但模型回答“未找到”/退化时，抽取式兜底
[PASS] 高置信+模型说未找到 -> provider 仍 local_http
[PASS] 高置信+模型说未找到 -> 抽取式兜底给出 -22
[PASS] 退化回答([1][2]) -> 抽取式兜底
[PASS] 退化回答兜底后 provider 仍 local_http
[PASS] 低置信(0.3)时保留模型原回答（不触发兜底）
测试 2/4：llm-service 不可用时回退 extractive  PASS ×4
测试 3/4：DeepSeek 未配置/不可用时回退  PASS ×2
测试 4/4：无检索结果  PASS ×3
结果：PASS=26 FAIL=0
~~~

## 7. 联调 bug 修复验证（Lead 复现 case）

**Lead 报告的问题**：多文档知识库中，短文档 top1 命中（score≈0.7）但 0.5B 小模型被其他无关资料干扰，chat 误答“知识库中未找到相关资料”。

**修复内容（已落地）**：

1. chat 检索上下文由 5 降到 3（`CHAT_TOP_K=3`、`LLM_CONTEXT_K=3`），citations/contexts 与使用的 3 条对齐；
2. `build_messages` 增加强约束：“[1] 是与问题最相关的资料；只要 [1] 或任一资料包含答案，必须直接回答并引用，不得因为其他资料无关而回答未找到”；
3. 后处理兜底：模型回答含“未找到/没有找到”且 top1.score ≥ `HIGH_CONFIDENCE_SCORE`(0.45) 时，改用抽取式原文回答；另外回答退化为 `[1][2]` 等无实质内容时也兜底；provider 仍保留 `local_http`；
4. 新增回归测试（集成测试 6.6 节，多文档 KB + 短文档 top1）。

**集成测试回归结果（真实输出）**：

~~~text
6.6 回归测试：多文档知识库 + 高置信短文档 top1（Lead 联调 bug）
[PASS] 多文档 KB ingest 8 个文档全部成功
  多文档 KB(9103) 已入库 8 个文档，其中短文档 _temp制度.md 含 -22℃
[PASS] 回归 retrieve top1 命中 _temp制度.md
  回归 retrieve top1 = _temp制度.md score=0.6433
[PASS] 回归 chat 必须回答 -22（不得误判未找到）
  回归 chat provider = local_http
  回归 chat answer = [1][2] 冷库应急温度上限为 -22℃。
[PASS] 回归 chat 不得只回答未找到
[PASS] 回归 chat citations 非空且第一条来自 _temp制度.md
[PASS] 回归 chat provider 保持 local_http（含兜底）
[PASS] 回归 KB 清理 deleted=8
~~~

**真实后端（Spring Boot 8088）端到端复验（2026-11-21 15:28，真实输出）**：

- KB 9 共 8 个文档（7 份 stage2 样例 + `_temp制度.md`），全部经后端 `POST /kb/{kbId}/documents` 上传成功；
- rag-service `/v1/retrieve` top1：`_temp制度.md score=0.702 text=“# 临时制度 / 冷库应急温度上限为 -22℃。”`；
- rag-service `/v1/chat`：`provider=local_http`，answer=`[1][2] 冷库应急温度上限为 -22℃。`；
- 后端 `POST /kb/9/chat`：`status=200, code=200, provider=local_http`，`answer=[1][2] 冷库应急温度上限为 -22℃。`，citations 3 条（top1 `_temp制度.md` 0.702）；
- 测试完成清理 KB 9，未影响已有 KB 8。

## 8. 契约逐项对照

| 契约要求 | 结果 | 证据 |
|---|---|---|
| POST /v1/ingest multipart（file/kb_id/doc_id/user_id/filename） | 通过 | 5+1 份文档真实入库；返回 chunks/chars/embedding/chunks_data |
| 错误码 PARSE_ERROR/UNSUPPORTED_TYPE/EMPTY_TEXT | 通过 | 4xx JSON，见 5.3 |
| POST /v1/retrieve 返回 chunk_id/doc_id/filename/index/text/score | 通过 | 5 组查询，score 降序 |
| POST /v1/chat 检索+生成，mode=rag/graph，graph_context，history 最近 6 轮 | 通过 | provider=local_http / extractive；citations/contexts |
| 无资料时明确“知识库中未找到” | 通过 | 空 KB 查询返回 `知识库中未找到相关资料，请先上传相关文档或换一个更具体的问法。`，citations=[] |
| DELETE /v1/doc/{id}、/v1/kb/{id} | 通过 | deleted=1/0、deleted=5/0；删除后 retrieve 为空 |
| GET /health 返回 status/embedding/llm | 通过 | `{"status":"ok","embedding":"hash-512","llm":"local_http",...}` |
| 所有 /v1/* 校验 X-Internal-Token | 通过 | 缺/错 token 均 401 |
| chunks_data 最多 300 条 | 通过 | 单文档 chunks=1~2；截断逻辑 `settings.max_chunks_data=300` |
| 只监听 127.0.0.1 | 通过 | uvicorn `--host 127.0.0.1` |

## 9. 服务进程与端口

- 测试过程中每次重启前都确认 8002 端口已释放；重启后 `Get-NetTCPConnection -LocalPort 8002 -State Listen` **仅 1 个监听进程**。
- 高级功能完成后的最终状态（按 Lead 要求保持运行）：`GET /health → {"status":"ok","embedding":"bge-small-zh-v1.5","embedding_provider":"auto","embedding_resolved":"bge","bge_available":true,"bge_service_online":true,"llm":"local_http",...}`，
  8002 运行中（单监听进程），LLM_PROVIDER=auto，EMBEDDING_PROVIDER=auto，LLM_SERVICE_URL=http://127.0.0.1:8004。
- 如需停止：结束该 uvicorn 进程（或关闭启动它的终端）即可释放 8002；启动命令见第 2 节。

## 10. 偏差与说明

1. **provider 命名**：llm-service 模式在 `/v1/chat` 响应中标记为 `local_http`（Lead 约定），不是契约示例里的 `local`。
2. **chat 上下文数量**：基础契约要求 4~6 条，但 Lead 联调后要求降到 3 条以稳定 0.5B 小模型；`CHAT_TOP_K/LLM_CONTEXT_K` 可通过环境变量调整。
3. **高分兜底语义**：高置信命中 + 模型说“未找到”时，answer 改用抽取式原文，provider 仍为 `local_http`（模型实际被调用过；Lead 明确“兜底也算 local_http”）。
4. **doc_id 透传**：后端传入的 doc_id 原样作为 rag 对外 doc_id（chunk_id=`{doc_id}-cN`）；未传时自动分配 1000001 起。重复 doc_id 触发覆盖（用于更新文档）。
5. **deleted 语义**：`DELETE /v1/kb/{id}` 返回被删除文档数（Spring 只判断 ok）。
6. **`/health` 额外字段**：llm_provider_config、llm_service_online、documents、chunks、version（Jackson 默认忽略未知字段，不影响后端）。
7. **未使用 Milvus/Neo4j**；基础向量为确定性哈希 512 维，预留 embedding 名称字段，后续可平滑替换 BGE。
8. **提示词/小模型局限**：Qwen2.5-0.5B 在 CPU 上单次回答约 8~40 秒；已通过 top3 上下文、强约束提示、抽取式兜底降低误判率。
9. **测试数据隔离**：集成测试固定使用 kb_id 9101/9102/9103 并在结束时清理；未改动 MySQL、未改动 Lead 已有知识库（真实后端复验只新建并清理 KB 9，KB 8 保持原样）。

## 11. 复现命令汇总

~~~powershell
cd <PROJECT_ROOT>\rag-service

# 依赖安装（首次）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 生成样例文档
.venv\Scripts\python.exe tests\make_sample_docs.py

# 启动服务（8002，LLM auto + BGE auto）
$env:LLM_PROVIDER="auto"; $env:LLM_SERVICE_URL="http://127.0.0.1:8004"; $env:LLM_SERVICE_TOKEN="dev-llm-token"
$env:EMBEDDING_PROVIDER="auto"; $env:EMBED_SERVICE_URL="http://127.0.0.1:8004"; $env:EMBED_SERVICE_TOKEN="dev-llm-token"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --log-level info

# 另一终端执行测试
.venv\Scripts\python.exe tests\test_units.py          # 24 PASS
.venv\Scripts\python.exe tests\test_bge_provider.py   # 39 PASS（mock BGE）
.venv\Scripts\python.exe tests\test_rag_service.py    # 111 PASS（EMBEDDING_PROVIDER=auto -> BGE）
.venv\Scripts\python.exe tests\test_llm_http.py       # 26 PASS
~~~

## 12. 高级功能（task-11）：BGE 语义向量 + 统计/重嵌入（2026-11-26）

### 12.1 前置与实现

- llm-service（8004）新增 `POST /v1/embed`（`X-Internal-Token: dev-llm-token`，Body `{"texts":[...],"is_query":bool}`，
  返回 `{"embeddings":[[512 floats]],"dim":512,"model":"bge-small-zh-v1.5"}`）；
  BGE 模型 `<WORK_DIR>/llm-models/bge-small-zh-v1.5`（Lead 首次下载损坏，重下并 SHA256 校验通过后重启）。
- rag-service 新增 `app/embeddings.py`：`EMBEDDING_PROVIDER=auto|http_bge|hash`；
  文档入库 `is_query=false`、检索 query `is_query=true`；BGE 不可用/请求失败自动回退 hash-512；
  `/health` 的 `embedding` 返回实际生效名称。
- 新增 `GET /v1/stats`、`POST /v1/reindex`；SQLite documents/chunks 已记录 embedding 名称，reindex 后整体切换。
- 向量维度保持 512（hash-512 与 bge-small-zh-v1.5 都是 512 维）。

### 12.2 独立 BGE 质量校验（真实请求，确认模型没有再次损坏）

~~~text
model: bge-small-zh-v1.5  dim: 512
doc pairwise cosine:  doc0-doc1: 0.434   doc0-doc2: 0.4536   doc1-doc2: 0.5219
query「冷冻库温度是多少？」- doc「冷库温度要求为 -18℃ 及以下，允许波动 ±2℃」: 0.6231
query-doc1: 0.346   query-doc2: 0.373
L2 norms: doc=1.0 query=1.0；query 向量 std=0.044（非塌缩）
~~~

### 12.3 新增接口真实输出

~~~text
# reindex 前（demo KB 12 仍是 hash 向量，服务已是 auto/BGE）
GET /v1/stats?kb_id=12&user_id=37
{"ok": true, "documents": 7, "chunks": 8, "chars": 2049, "embedding": "hash-512", "avg_chunk_chars": 264.88, "kb_id": 12, "user_id": 37}

# 重嵌入（hash -> bge）
POST /v1/reindex?kb_id=12&user_id=37
{"ok": true, "reindexed": 8, "embedding": "bge-small-zh-v1.5", "kb_id": 12, "user_id": 37}

# reindex 后
GET /v1/stats?kb_id=12&user_id=37
{"ok": true, "documents": 7, "chunks": 8, "chars": 2049, "embedding": "bge-small-zh-v1.5", "avg_chunk_chars": 264.88, "kb_id": 12, "user_id": 37}

# 鉴权
GET /v1/stats（无 token）-> 401；POST /v1/reindex（无 token）-> 401
~~~

### 12.4 hash 与 BGE 检索效果对比（同一 KB 12：7 文档 / 8 块，reindex 前后）

| 查询 | hash-512（reindex 前 top3） | bge-small-zh-v1.5（reindex 后 top3） |
|---|---|---|
| 冷冻库温度是多少？ | 入库管理制度.md 0.2325；温湿度管理制度.docx 0.2055；质量检验制度.md 0.1210 | **温湿度管理制度.docx 0.6293**；入库管理制度.md 0.5832；库位容量表.xlsx 0.5448 |
| 冷库的温度范围是多少 | 质量检验 0.1248；入库 0.1167；入库#c1 0.1045（温湿度未进 top3） | **温湿度管理制度.docx 0.6546**；入库 0.5990；库位容量表 0.5699 |
| 不合格品应该如何处理？ | 质量检验 0.3210；入库 0.2795；出库与盘点 0.0616 | 入库 0.5613；质量检验 0.5486；出库与盘点 0.4745 |
| 盘点差异怎么处理？ | 出库与盘点 0.2956；入库 0.0942；温湿度 0.0733 | 出库与盘点 0.4967；入库 0.4255；质量检验 0.4127 |

结论：BGE 对“冷冻库温度 / 冷库温度范围”类语义查询命中与分数明显提升（温湿度文档由第 2 名/未进 top3 → 第 1 名，0.2055→0.6293）；
hash 的 IDF 重加权仍适合离线兜底与小规模关键词检索。

### 12.5 向后兼容验证（切换 embedding 后旧数据不报错）

服务切到 `EMBEDDING_PROVIDER=auto`（BGE 可用）但 DB 仍是 hash 向量时，`/v1/retrieve` 结果与升级前完全一致
（冷冻库温度：入库 0.2325 → 温湿度 0.2055 → 质量检验 0.1210），因为检索会按 KB 内已存储的 embedding 名称选择 query 编码器；
执行 reindex 后才统一切换为 BGE 打分。

### 12.6 测试结果（本轮）

| 测试 | 结果 |
|---|---|
| tests/test_units.py | PASS=24 FAIL=0 |
| tests/test_bge_provider.py（mock BGE，含探测/is_query/token/回退/reindex/stats） | PASS=39 FAIL=0 |
| tests/test_rag_service.py（真实 8002，EMBEDDING_PROVIDER=auto → BGE） | **PASS=111 FAIL=0** |
| tests/test_llm_http.py | PASS=26 FAIL=0 |
| 历史基线：test_rag_service.py（hash 模式） | PASS=93 FAIL=0 |

集成测试 111 项含：BGE auto 健康检查、ingest 全部以 bge-small-zh-v1.5 入库、BGE 检索质量、
stats/reindex（含无 token 401、空 KB 0）、多文档回归、chat/citations 对齐、DELETE 清理。

### 12.7 真实后端 E2E（BGE reindex 后的 demo KB 12）

~~~text
GET /kb/list -> {"code":200,"data":[{"kbId":12,"name":"WMS制度知识库","docCount":7,...}]}
POST /kb/12/chat {"question":"冷冻库温度是多少？","mode":"rag","history":[]}
 -> status=200, code=200, provider=local_http
 answer: [1][2] 冷冻库温度要求为 -18℃ 及以下，允许波动 ±2℃。
 citations: [('温湿度管理制度.docx', 0.6293), ('入库管理制度.md', 0.5832), ('库位容量表.xlsx', 0.5448)]
~~~

说明：后端 `GET /kb/12/stats`、`GET /kb/12/search` 当前返回 `code:500`（后端 task-13 的统计/检索代理尚未部署，
不属于 rag-service 范围）；rag-service 的 `/v1/stats`、`/v1/reindex` 本身返回 200 正常，后端补齐后可直接对接。

### 12.8 服务进程与端口

- 8002 单监听进程（本轮 pid=36972，`Get-NetTCPConnection -LocalPort 8002 -State Listen` 仅 1 条）；
- `GET /health` → `{"status":"ok","embedding":"bge-small-zh-v1.5","embedding_provider":"auto","embedding_resolved":"bge","bge_available":true,"bge_service_online":true,"llm":"local_http","llm_provider_config":"auto","llm_service_online":true,"documents":7,"chunks":8,"version":"0.1.0"}`。

### 12.9 偏差/限制（高级功能）

1. `/v1/stats` 额外返回 `kb_id/user_id`，`/v1/reindex` 额外返回 `embedding`；后端可忽略未知字段。
2. `chars` 取 documents.chars 合计（与 chunk 字符数合计略有差异）；`avg_chunk_chars` 取 chunks.char_count 平均值。
3. BGE 调用失败时 ingest/reindex 自动回退 hash 并 WARNING，响应 `embedding` 返回实际使用的名称（便于发现降级）。
4. BGE 模型/服务不可用时，若 KB 已是 BGE 向量，query 回退 hash 编码会降低准确度，恢复后建议 reindex。
5. 演示库 KB 12 已 reindex 为 BGE 向量；其他历史 KB 若仍为 hash-512，`/v1/stats` 会如实显示 hash-512，需要时调用 reindex 切换。
