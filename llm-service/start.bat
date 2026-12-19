@echo off
chcp 65001 >nul
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [ERROR] .venv 不存在，请先创建虚拟环境并安装 requirements.txt
  pause
  exit /b 1
)
rem 如模型不在默认目录（<工作目录>/llm-models/），请先设置 LLM_MODEL_DIR 与 BGE_MODEL_DIR 环境变量
echo 启动 llm-service: http://127.0.0.1:8004
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8004
pause
