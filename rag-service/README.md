# PMF_WMS rag-service（阶段2 任务2 + 高级功能：RAG / BGE 语义向量 / 统计）

Python FastAPI 实现的本地 RAG 服务，监听 `127.0.0.1:8002`，供 Spring Boot 后端（`/kb/**`）内部调用。
基础契约见 `docs/stage2_ai_contract.md`，高级功能契约见 `docs/stage2_advanced_contract.md`。
只写 `rag-service` 目录，不修改 backend / front / graph-service / llm-service，不使用 Milvus / Neo4j。

## 1. 能力概览

| 能力 | 实现 |
|---|---|
| 文档解析 | txt / md / pdf / docx / xlsx / csv；UTF-8（含 BOM）与 GBK/GB18030 自动识别 |
| 分块 | 段落优先，约 500 中文字符/块，相邻块 80 字符重叠；记录 chunk_index、chunk_id |
| 向量（基础） | 中文分词（jieba）+ 字符 2/3-gram + 词 bigram 的确定性哈希向量，512 维，L2 归一化；离线可用 |
| 向量（高级） | **BGE 语义向量** `bge-small-zh-v1.5`（512 维，L2 归一化）：通过 llm-service `POST /v1/embed` 获取；文档入库 is_query=false、检索 query is_query=true（BGE 中文检索指令）；BGE 不可用时自动回退 hash-512 |
| 存储 | SQLite `data/rag.db`，表 documents / chunks，chunks.vector 为 float32 BLOB，记录 embedding 名称（hash-512 / bge-small-zh-v1.5） |
| 检索 | numpy 余弦相似度 top_k；按 KB 内实际存储的 embedding 名称选择 query 编码器（未 reindex 的旧 hash 数据仍可检索） |
| 问答 | 先检索 top 3 上下文再生成（可配）；支持 rag / graph 模式与 graph_context；history 只取最近 6 轮；高置信抽取式兜底 |
| 大模型 | `LLM_PROVIDER=auto`：llm-service(8004，Qwen2.5-0.5B) → DeepSeek（有 key）→ 抽取式兜底 |
| 统计 | `GET /v1/stats?kb_id&user_id`：documents / chunks / chars / embedding / avg_chunk_chars |
| 重嵌入 | `POST /v1/reindex?kb_id&user_id`：用当前 embedding provider 重算该 KB 所有 chunk 向量（hash ↔ BGE 切换后使用） |
| 删除 | DELETE /v1/doc/{doc_id}、DELETE /v1/kb/{kb_id} |
| 鉴权 | 所有 /v1/* 校验 `X-Internal-Token`（默认 `dev-rag-token`） |

> 本地 Qwen2.5-0.5B-Instruct 与 BGE 模型由 Lead 统一部署在 llm-service（`http://127.0.0.1:8004`，
> token `dev-llm-token`）；rag-service 通过 HTTP 调用，自身不加载模型、不安装 torch/transformers。

## 2. 目录结构

~~~text
rag-service/
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI 路由、鉴权、异常处理（8002）
│   ├── config.py        # 全部环境变量配置
│   ├── parser.py        # 文档解析 + 编码兼容 + 契约错误码
│   ├── chunker.py       # 500 字分块 + 80 字重叠
│   ├── embedder.py      # 确定性 hash 向量（jieba + 字符 n-gram + IDF query 重加权）
│   ├── embeddings.py    # embedding provider 调度：BGE（HTTP）/ hash，探测与回退
│   ├── vector_store.py  # SQLite documents/chunks + numpy 余弦检索 + stats/reindex
│   └── llm.py           # 大模型 provider 调度 + prompt + 兜底
├── models/qwen2.5-0.5b-instruct/   # Lead 下载的本地模型（仅展示，不加载）
├── tests/
│   ├── data/                       # 5 份 WMS 制度样例（txt/md/docx/pdf + GBK txt）
│   ├── make_sample_docs.py         # 生成样例文档（含中文 PDF）
│   ├── test_units.py               # 单元测试（parser/chunker/embedder，24 项）
│   ├── test_rag_service.py         # HTTP 集成测试（111 项，含 BGE/stats/reindex/联调回归）
│   ├── test_llm_http.py            # LLM provider 接入 + 兜底测试（mock，26 项）
│   ├── test_bge_provider.py        # BGE embedding provider 测试（mock，39 项）
│   └── REPORT.md                   # 测试报告（真实命令与输出）
├── requirements.txt
├── start.bat
└── README.md
~~~

## 3. 安装与启动

### 3.1 创建虚拟环境并安装依赖（项目内 .venv，不装全局包）

~~~powershell
cd <PROJECT_ROOT>\rag-service
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

### 3.2 启动服务（端口 8002）

~~~powershell
cd <PROJECT_ROOT>\rag-service
$env:LLM_PROVIDER="auto"
$env:LLM_SERVICE_URL="http://127.0.0.1:8004"
$env:LLM_SERVICE_TOKEN="dev-llm-token"
$env:EMBEDDING_PROVIDER="auto"              # auto -> BGE 可用则 bge，否则 hash
$env:EMBED_SERVICE_URL="http://127.0.0.1:8004"
$env:EMBED_SERVICE_TOKEN="dev-llm-token"
$env:RAG_MODEL_DIR="<PROJECT_ROOT>\rag-service\models\qwen2.5-0.5b-instruct"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --log-level info
~~~

也可以直接执行 `start.bat`。启动日志示例（真实，BGE 就绪后）：

~~~text
INFO [rag.api] rag-service 0.1.0 启动，配置: {"host": "127.0.0.1", "port": 8002, ..., "embedding_provider": "auto", "embed_service_url": "http://127.0.0.1:8004", ...}
INFO [rag.api] LLM provider 状态: {"configured": "auto", "resolved": "local_http", ...}
INFO [rag.api] Embedding provider 状态: {"configured": "auto", "resolved": "bge", "name": "bge-small-zh-v1.5", "bge_available": true, "bge_service_online": true, ...}
INFO:     Uvicorn running on http://127.0.0.1:8002 (Press CTRL+C to quit)
~~~

## 4. 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| RAG_HOST / RAG_PORT | 127.0.0.1 / 8002 | 监听地址与端口 |
| INTERNAL_TOKEN | dev-rag-token | /v1/* 的 X-Internal-Token |
| RAG_DATA_DIR / RAG_DB_PATH | rag-service/data / data/rag.db | SQLite 数据目录 / 文件 |
| EMBEDDING_NAME / EMBEDDING_DIM | hash-512 / 512 | hash embedding 名称与维度（BGE 固定 512） |
| **EMBEDDING_PROVIDER** | auto | auto / http_bge / hash；auto 时 BGE 可用则 BGE，否则 hash |
| EMBED_SERVICE_URL / EMBED_SERVICE_TOKEN | 复用 LLM_SERVICE_URL / LLM_SERVICE_TOKEN | BGE embedding 服务地址与 token |
| EMBED_TIMEOUT / EMBED_BATCH_SIZE | 120 / 16 | BGE 请求超时（秒）/ 每批文本数 |
| EMBED_PROBE_TTL | 10 | BGE 可用性探测缓存秒数 |
| CHUNK_SIZE / CHUNK_OVERLAP | 500 / 80 | 分块长度与重叠 |
| DEFAULT_TOP_K / CHAT_TOP_K / LLM_CONTEXT_K | 5 / 3 / 3 | retrieve 默认 top_k / chat 检索数 / 进 prompt 的上下文数 |
| CHAT_HISTORY_ROUNDS | 6 | chat 只使用最近 6 轮 history |
| HIGH_CONFIDENCE_SCORE | 0.45 | 高分抽取式兜底阈值（模型误答“未找到”时） |
| MAX_CHUNKS_DATA / MAX_UPLOAD_MB | 300 / 50 | ingest 返回 graph 的块上限 / 上传大小上限 |
| LLM_PROVIDER | auto | auto/http_llm/local_http/local/deepseek/extractive |
| LLM_SERVICE_URL / LLM_SERVICE_TOKEN | http://127.0.0.1:8004 / dev-llm-token | 本地小模型服务 |
| LLM_SERVICE_TIMEOUT / LLM_MAX_TOKENS / LLM_TEMPERATURE | 120 / 512 / 0.2 | 生成参数 |
| DEEPSEEK_API_KEY 等 | 空 | 云端大模型可选配置 |
| RAG_MODEL_DIR | models/qwen2.5-0.5b-instruct | 本地模型目录（仅展示，不加载） |

## 5. 向量策略（hash / BGE）

### 5.1 EMBEDDING_PROVIDER

| 取值 | 行为 |
|---|---|
| `auto`（默认） | 探测 llm-service `/v1/embed/status`（回退 `/health.bge_loaded`）；BGE 就绪则用 BGE，否则用 hash-512 |
| `http_bge` | 优先 BGE；单次调用失败仍回退 hash（不返回 5xx），并记 WARNING |
| `hash` | 只用确定性 hash 向量（离线/演示/数据隔离场景） |

- BGE 模型：`bge-small-zh-v1.5`（512 维，L2 归一化，由 llm-service 懒加载）。
- 文档入库：`POST /v1/embed {"texts":[...],"is_query":false}`；
  检索 query：`is_query:true`（llm-service 加 BGE 中文检索指令）。请求头 `X-Internal-Token: dev-llm-token`。
- 任何 BGE 异常（超时/非 200/维度不对）都会回退 hash 并 WARNING，服务不会 5xx。
- 每个 document/chunk 都存 embedding 名称；检索时按 **KB 内数量最多的 embedding** 选择 query 编码器，
  所以切换 provider 后旧 hash 数据仍可正常检索；调用 `POST /v1/reindex` 后统一切换到 BGE。

### 5.2 切换与重嵌入

~~~powershell
# 1) 查看当前统计与实际 embedding
curl.exe -s -H "X-Internal-Token: dev-rag-token" "http://127.0.0.1:8002/v1/stats?kb_id=12&user_id=37"

# 2) 切换后重建该 KB 全部 chunk 向量（hash -> bge 或 bge -> hash）
curl.exe -s -X POST -H "X-Internal-Token: dev-rag-token" "http://127.0.0.1:8002/v1/reindex?kb_id=12&user_id=37"
~~~

### 5.3 hash 与 BGE 检索效果对比（真实数据，demo KB 12：7 文档 / 8 块）

同一 KB、同一批文档，只切换 embedding（reindex）后的 top3：

| 查询 | hash-512（reindex 前） | bge-small-zh-v1.5（reindex 后） |
|---|---|---|
| 冷冻库温度是多少？ | 入库管理制度.md 0.2325；温湿度管理制度.docx 0.2055；质量检验制度.md 0.1210 | **温湿度管理制度.docx 0.6293**；入库管理制度.md 0.5832；库位容量表.xlsx 0.5448 |
| 冷库的温度范围是多少 | 质量检验 0.1248；入库 0.1167；入库#c1 0.1045（温湿度未进 top3） | **温湿度管理制度.docx 0.6546**；入库 0.5990；库位容量表 0.5699 |
| 不合格品应该如何处理？ | 质量检验 0.3210；入库 0.2795；出库与盘点 0.0616 | 入库 0.5613；质量检验 0.5486；出库与盘点 0.4745 |
| 盘点差异怎么处理？ | 出库与盘点 0.2956；入库 0.0942；温湿度 0.0733 | 出库与盘点 0.4967；入库 0.4255；质量检验 0.4127 |

结论：BGE 对“冷冻库温度 / 冷库温度范围”这类语义查询命中率与区分度明显提升（温湿度文档从第 2 名/未进 top3
变为第 1 名，分数 0.20→0.63）；hash 的 IDF 重加权仍适合离线兜底与小规模关键词检索。

## 6. 大模型 provider 策略（沿用基础版）

`LLM_PROVIDER=auto`：llm-service（8004）→ DeepSeek（有 key）→ extractive 抽取式兜底；
任何调用失败自动回退，`/v1/chat` 始终有可用回答。高置信命中但小模型误答“未找到”时，自动改用抽取式原文
（provider 仍保留 `local_http`，阈值见 `HIGH_CONFIDENCE_SCORE`）。

## 7. 接口与真实示例

服务基础地址：`http://127.0.0.1:8002`；除 `GET /health` 外均需 `X-Internal-Token: dev-rag-token`。

### 7.1 GET /health（BGE 就绪时，真实输出）

~~~json
{"status":"ok","embedding":"bge-small-zh-v1.5","embedding_provider":"auto","embedding_resolved":"bge","bge_available":true,"bge_service_online":true,"llm":"local_http","llm_provider_config":"auto","llm_service_online":true,"documents":7,"chunks":8,"version":"0.1.0"}
~~~

`embedding` 为**实际生效**的 embedding：`bge-small-zh-v1.5` 或 `hash-512`。

### 7.2 POST /v1/ingest（multipart）

字段：`file`（必填）、`kb_id`、`doc_id`、`user_id`、`filename`（可选）。

~~~json
{"ok":true,"doc_id":1001,"chunks":2,"chars":535,"embedding":"bge-small-zh-v1.5","filename":"wms_inbound.txt","chunks_data":[{"chunk_id":"1001-c0","index":0,"text":"WMS 入库管理制度 ..."},{"chunk_id":"1001-c1","index":1,"text":"..."}]}
~~~

- `doc_id` 由后端传入时原样使用；未传自动分配 1000001 起；重复 doc_id 覆盖（用于更新文档）。
- `chunks_data` 最多 300 条给 graph-service；`chunk_id` 格式 `{doc_id}-c{index}`。
- 失败错误码：`UNSUPPORTED_TYPE`(415) / `EMPTY_TEXT`(400) / `PARSE_ERROR`(400)。

### 7.3 POST /v1/retrieve（JSON）

~~~json
{"query":"冷库的温度范围是多少","kb_id":9101,"user_id":37,"top_k":5}
~~~

~~~json
{"ok":true,"results":[{"chunk_id":"1005-c0","doc_id":1005,"filename":"wms_temperature.pdf","index":0,"text":"WMS 温湿度管理制度 ...","score":0.659},{"chunk_id":"1004-c0","doc_id":1004,"filename":"wms_quality.docx","index":0,"text":"WMS 质检管理制度 ...","score":0.514}]}
~~~

### 7.4 POST /v1/chat（JSON）

请求：`question`、`kb_id`、`user_id`、`mode`（rag|graph）、`graph_context`、`history`。
检索 top 3 上下文，citations/contexts 与回答中的 [1][2] 对齐。

~~~json
{"ok":true,
 "answer":"[1][2] 冷冻库温度要求为 -18℃ 及以下，允许波动 ±2℃。",
 "provider":"local_http",
 "citations":[{"doc_id":52,"filename":"温湿度管理制度.docx","chunk_id":"52-c0","text":"预制菜WMS 温湿度管理制度 ...","score":0.6293}],
 "contexts":["预制菜WMS 温湿度管理制度 ..."]}
~~~

无检索结果时：`{"ok":true,"answer":"知识库中未找到相关资料，请先上传相关文档或换一个更具体的问法。","provider":"extractive","citations":[],"contexts":[]}`。

### 7.5 GET /v1/stats?kb_id=&user_id=（新增）

真实输出（demo KB 12，BGE reindex 后）：

~~~json
{"ok":true,"documents":7,"chunks":8,"chars":2049,"embedding":"bge-small-zh-v1.5","avg_chunk_chars":264.88,"kb_id":12,"user_id":37}
~~~

- `chars`：该 KB 文档字符数合计；`avg_chunk_chars`：各 chunk 字符数平均值。
- `embedding`：KB 内 chunk 实际使用（数量最多）的 embedding 名称；空 KB 返回当前 provider 名称。

### 7.6 POST /v1/reindex?kb_id=&user_id=（新增）

~~~json
{"ok":true,"reindexed":8,"embedding":"bge-small-zh-v1.5","kb_id":12,"user_id":37}
~~~

- 用当前 EMBEDDING_PROVIDER 重算该 KB 全部 chunk 向量，并更新 chunks.vector / chunks.embedding / documents.embedding。
- 先完成全部向量计算再一次性事务更新，避免长时间持有 SQLite 写锁；BGE 失败时本接口自动用 hash 落库并返回实际 embedding。
- KB 为空返回 `reindexed: 0`。

### 7.7 DELETE /v1/doc/{doc_id}、DELETE /v1/kb/{kb_id}

~~~json
{"ok":true,"deleted":1}   // 删除单个文档：deleted=1/0
{"ok":true,"deleted":5}   // 删除知识库：deleted=被删除的文档数
~~~

## 8. 检索设计

1. **解析/分块**：txt 按 UTF-8(BOM)→GBK→GB18030；pdf 用 pypdf、docx 用 python-docx（含表格）、xlsx 用 openpyxl、csv 逐行展开；500 字分块 + 80 字重叠。
2. **hash 向量**：jieba 词 + 词 bigram + 字符 2/3-gram，blake2b 特征哈希 + 符号哈希到 512 维；query 侧做 IDF 重加权与未登录特征过滤，检索仍为 numpy 余弦。
3. **BGE 向量**：llm-service 返回 512 维归一化向量；文档 is_query=false、query is_query=true；失败回退 hash。
4. **混合数据兼容**：检索读取 KB 内 chunk 的 embedding 名称并按多数选择 query 编码器；仅对与 query 编码一致的 chunk 打分，
   因此“部分 reindex”的 KB 也不会算错分；建议切换后对 KB 执行一次 reindex。
5. **扩展**：换其他 embedding 只需在 `embeddings.py` 增加 provider 与 config，接口/存储/检索不变。

## 9. 测试（真实运行）

~~~powershell
.venv\Scripts\python.exe tests\test_units.py          # 24 PASS（parser/chunker/hash embedder）
.venv\Scripts\python.exe tests\test_bge_provider.py   # 39 PASS（mock BGE：探测/is_query/回退/reindex/stats）
.venv\Scripts\python.exe tests\test_rag_service.py    # 111 PASS（真实启动 8002，BGE auto 模式）
.venv\Scripts\python.exe tests\test_llm_http.py       # 26 PASS（LLM provider mock + 高置信兜底）
~~~

| 测试 | 结果 |
|---|---|
| test_units.py | PASS=24 FAIL=0 |
| test_bge_provider.py（mock BGE） | PASS=39 FAIL=0 |
| test_rag_service.py（EMBEDDING_PROVIDER=auto → BGE） | **PASS=111 FAIL=0** |
| test_rag_service.py（hash 模式，升级前基线） | PASS=93 FAIL=0 |
| test_llm_http.py | PASS=26 FAIL=0 |

集成测试覆盖：/health → 鉴权 → ingest(txt/md/docx/pdf/GBK/xlsx) → 错误码 → retrieve 质量 → chat(rag/history/graph/无结果)
→ 多文档回归 → **stats/reindex** → DELETE doc/kb → 复查为空。详见 [tests/REPORT.md](tests/REPORT.md)。

## 10. 真实 BGE 实测记录（2026-11-26）

llm-service 的 BGE 模型经 Lead 重新下载并 SHA256 校验通过后，实测：

- `GET /v1/embed/status` → `{"loaded":true,"model":"bge-small-zh-v1.5","dim":512}`；
- 独立质量校验（本服务自测）：query「冷冻库温度是多少？」与「冷库温度要求为 -18℃ 及以下，允许波动 ±2℃」余弦 **0.6231**；
  文档两两相似度 0.434 / 0.4536 / 0.5219；向量 L2=1.0、512 维、分布正常（非塌缩）。
- `GET /health` → `"embedding":"bge-small-zh-v1.5"`；
- demo KB 12（7 文档 / 8 块）`POST /v1/reindex` → `{"reindexed":8,"embedding":"bge-small-zh-v1.5"}`；
- reindex 后 `GET /v1/stats` embedding 由 hash-512 变为 bge-small-zh-v1.5；
- 真实后端（8088）`POST /kb/12/chat`「冷冻库温度是多少？」→ `code=200, provider=local_http`，
  answer「[1][2] 冷冻库温度要求为 -18℃ 及以下，允许波动 ±2℃。」，citations top1「温湿度管理制度.docx 0.6293」；
- reindex 前（DB 仍为 hash 向量）同样用 provider=auto 检索，结果与升级前一致（0.2325/0.2055…），验证了旧数据向后兼容。

## 11. 运维与数据

- 数据：`data/rag.db`（documents/chunks，含 embedding 名称）；删除该文件后重启自动重建空库。
- 重置 KB/文档：`DELETE /v1/kb/{kb_id}`、`DELETE /v1/doc/{doc_id}`。
- 切换 embedding：改 `EMBEDDING_PROVIDER` 重启 → 对需要切换的 KB 调 `POST /v1/reindex`。
- 用户隔离：由 Spring Boot 校验 `kb.user_id == JWT userId`；rag-service 按 kb_id 处理，user_id 落库用于审计。
- 只监听 127.0.0.1；文档内容只存 SQLite 文本与向量，不落原文件。

## 12. 与契约的对应及偏差

| 契约条目 | 实现 |
|---|---|
| POST /v1/ingest / retrieve / chat（基础） | 保持原行为；embedding 名称随实际 provider（hash-512 或 bge-small-zh-v1.5） |
| 环境变量 EMBEDDING_PROVIDER=auto\|http_bge\|hash | 已实现；auto 探测 BGE，失败回退 hash |
| GET /health embedding 返回实际 embedding | 已实现（另返回 embedding_provider/embedding_resolved/bge_available/bge_service_online） |
| GET /v1/stats?kb_id&user_id | 已实现；返回 documents/chunks/chars/embedding/avg_chunk_chars |
| POST /v1/reindex?kb_id&user_id | 已实现；返回 reindexed（+实际 embedding） |
| BGE query is_query=true、文档 false | 已实现（mock 测试断言请求体） |
| 向量维度 512、SQLite 记录 embedding 名称 | 已实现 |
| 只监听 127.0.0.1、保留旧接口行为 | 已实现 |
| 偏差 | /v1/stats 额外返回 kb_id/user_id；/v1/reindex 额外返回 embedding；空 KB reindexed=0；BGE 不可用时 reindex 用 hash 落库并在响应 embedding 中说明 |

## 13. 已知限制

- hash 向量语义泛化弱于 BGE（已用 IDF 重加权缓解）；BGE 模式下相似度整体偏高（无关文档也 0.4+），
  属 bge-small 特性，可用 top1 相对优势与 LLM 生成结合使用。
- PDF 只支持文本型；扫描件返回 `EMPTY_TEXT`，不做 OCR。
- SQLite + 单进程适合课程规模；更大规模可换 Milvus/pgvector（本阶段不使用）。
- Qwen2.5-0.5B CPU 推理约 8~40 秒/条，小模型偶发不严谨，已加 top3 上下文 + 强约束 prompt + 高分抽取式兜底。
- BGE 服务不可用时检索自动回退 hash：若 KB 已是 BGE 向量，此时 query 用 hash 编码会降低准确度（日志 WARNING），
  恢复 BGE 后建议 reindex。

## 14. 变更范围

只修改 `<PROJECT_ROOT>\rag-service` 目录（新增 app/embeddings.py、tests/test_bge_provider.py，
更新 config/main/vector_store/README/REPORT/start.bat）；未改 backend / front / graph-service / llm-service，
未操作 MySQL 既有数据；未安装全局依赖（依赖均在 rag-service/.venv）。
