# 启动 PMF_WMS graph-service（默认 127.0.0.1:8003）
# 用法：
#   .\run.ps1
#   .\run.ps1 -Port 8013
param(
    [int]$Port = 8003,
    [string]$Address = "127.0.0.1"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "[graph-service] 未找到 .venv，请先执行："
    Write-Host "  python -m venv .venv"
    Write-Host "  .venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}

$env:PYTHONPATH = $root
$env:PYTHONIOENCODING = "utf-8"
Set-Location $root
Write-Host "[graph-service] http://$Address`:$Port"
& $python -m uvicorn app.main:app --host $Address --port $Port --log-level info
