# Dify 工作流 / 编排探索（阶段2任务2 加分项）

> 目标：探索把本项目的本地 RAG / GraphRAG 能力接入 Dify 的工作流编排。
> 现状：本机已通过 WSL2 Docker Engine 部署 Dify 1.20.0，并已导入/发布工作流 WMS知识问答-HTTP-RAG，实测返回 -18℃ 答案。入口与账号见 DIFY_DEPLOY.md。

---

## 1. 可被 Dify 调用的本地端点

| 服务 | 地址 | 鉴权 | 用途 |
|---|---|---|---|
| llm-service | http://127.0.0.1:8004/v1 | Bearer dev-llm-token 或 X-Internal-Token | OpenAI 兼容 chat/completions，本地 Qwen2.5-0.5B |
| llm-service | http://127.0.0.1:8004/v1/generate | 同上 | 简单 messages -> text |
| rag-service | http://127.0.0.1:8002/v1/retrieve | X-Internal-Token: dev-rag-token | 按 query/kb_id/user_id 检索向量库 |
| rag-service | http://127.0.0.1:8002/v1/chat | 同上 | 检索+生成（mode=rag/graph，可选 graph_context） |
| graph-service | http://127.0.0.1:8003/v1/retrieve | X-Internal-Token: dev-graph-token | 取 Neo4j 子图 context |
| graph-service | http://127.0.0.1:8003/v1/graph/{kb_id} | 同上 | 图谱 nodes/edges |

如果 Dify 跑在 Docker 中，容器内的 127.0.0.1 不是宿主机，需使用：
- Windows Docker Desktop：http://host.docker.internal:8004
- 或宿主机局域网 IP（注意防火墙/只监听 127.0.0.1 时需改成 0.0.0.0，生产不建议）。

---

## 2. 方案 A：Dify 内置知识库 + 本地模型（最简，推荐先做）

1. Dify 设置 → 模型供应商 → 添加 OpenAI-API-compatible：
   - Base URL：http://host.docker.internal:8004/v1
   - API Key：dev-llm-token
   - Model Name：qwen2.5-0.5b-instruct
   - 上下文长度：4096；最大 token：512
2. Dify 创建知识库，上传本项目同样的制度文档（txt/md/pdf/docx/xlsx/csv），选择分段（500 字/80 重叠）。
3. 创建 Workflow 应用：
   - Start（变量 question）
   - Knowledge Retrieval 节点：选择知识库，query=question，top_k=3
   - LLM 节点：模型选本地 Qwen，system prompt 要求“只依据上下文回答并标注 [1][2]”，user prompt 拼接检索结果 + question
   - Answer 节点：输出 LLM 文本
4. 验证：问“冷冻库温度要求是多少？”，应回答 -18℃ 并带引用。

---

## 3. 方案 B：Dify 调用本项目 RAG（复用现有知识库与引用）

Workflow 节点：
1. Start：输入 question、kb_id、user_id。
2. HTTP Request：
   - POST http://host.docker.internal:8002/v1/retrieve
   - Header：X-Internal-Token: dev-rag-token；Content-Type: application/json
   - Body：{"query":"{{question}}","kb_id":{{kb_id}},"user_id":{{user_id}},"top_k":3}
3. Code 节点（Python）：把返回 results 拼成 contexts 文本，并保留 citations。
4. HTTP Request：
   - POST http://host.docker.internal:8002/v1/chat
   - Header：X-Internal-Token: dev-rag-token
   - Body：{"question":"{{question}}","kb_id":{{kb_id}},"user_id":{{user_id}},"mode":"rag","history":[]}
   - 直接拿到 answer/provider/citations，可跳过 LLM 节点。
5. Answer：输出 answer + 引用列表。

---

## 4. 方案 C：GraphRAG 工作流（Neo4j 子图 + RAG 生成）

1. Start：question、kb_id、user_id。
2. HTTP Request → graph-service：
   - POST http://host.docker.internal:8003/v1/retrieve
   - Header：X-Internal-Token: dev-graph-token
   - Body：{"query":"{{question}}","kb_id":{{kb_id}},"user_id":{{user_id}},"top_k":10}
   - 取 data.context 作为 graph_context。
3. HTTP Request → rag-service /v1/chat：
   - Body：{"question":"{{question}}","kb_id":{{kb_id}},"user_id":{{user_id}},"mode":"graph","graph_context":"{{graph_context}}","history":[]}
4. Answer：输出 answer；可选把 graph nodes/edges 传给前端图谱组件。

---

## 5. Dify 验收清单（安装后逐项打勾）

- [ ] 本地模型供应商连通：Dify 模型测试返回中文
- [ ] 知识库上传 7 种文档，检索能命中
- [ ] 方案 A 回答带引用
- [ ] 方案 B 的 HTTP 请求返回 200，answer 含检索内容
- [ ] 方案 C GraphRAG 回答含图谱实体/关系
- [ ] 敏感信息：不要把 dev token 暴露到公网；Dify 只在内网/本机运行
- [ ] 超时：8004 首次加载模型约 9s，Dify HTTP 节点超时建议 >=120s

---

## 6. 与课程加分点的对应

- “探索工作流和编排”：完成 Dify 模型接入、知识库检索、RAG/GraphRAG 两套工作流设计。
- 若课堂要求“在 Dify 上做得好可加分”：安装 Dify 后优先跑方案 A/B，并录屏展示工作流节点与运行日志。
- 本项目已有完整自研 RAG/GraphRAG，Dify 作为“编排层对照/加分展示”，不替代主系统。
