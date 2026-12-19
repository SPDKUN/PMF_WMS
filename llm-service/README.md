# llm-service（本地小模型）

Qwen2.5-0.5B-Instruct CPU 推理，供 rag-service 调用。

启动：
~~~powershell
cd <PROJECT_ROOT>\llm-service
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8004
~~~

接口：
- GET /health
- POST /v1/generate（头 X-Internal-Token: dev-llm-token）
  {"messages":[{"role":"user","content":"..."}],"max_tokens":512,"temperature":0.2}
  -> {"text":"..."}

模型路径默认 <WORK_DIR>\llm-models\qwen2.5-0.5b-instruct，可用 LLM_MODEL_DIR 覆盖。
