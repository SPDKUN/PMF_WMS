@echo off
REM PMF_WMS rag-service 启动脚本（127.0.0.1:8002）
setlocal
cd /d %~dp0
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] 未找到 .venv，请先执行 README 中的安装步骤
  exit /b 1
)
set RAG_HOST=127.0.0.1
set RAG_PORT=8002
set LLM_PROVIDER=auto
set LLM_SERVICE_URL=http://127.0.0.1:8004
set LLM_SERVICE_TOKEN=dev-llm-token
set EMBEDDING_PROVIDER=auto
set EMBED_SERVICE_URL=http://127.0.0.1:8004
set EMBED_SERVICE_TOKEN=dev-llm-token
set CHAT_TOP_K=3
set LLM_CONTEXT_K=3
set RAG_MODEL_DIR=%~dp0models\qwen2.5-0.5b-instruct
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --log-level info
endlocal
