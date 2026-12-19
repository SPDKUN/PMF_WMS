@echo off
chcp 65001 >nul
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [ERROR] .venv 不存在，请先按 README 创建虚拟环境并安装 requirements.txt
  pause
  exit /b 1
)
echo 启动 face-service: http://127.0.0.1:8001
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
pause
