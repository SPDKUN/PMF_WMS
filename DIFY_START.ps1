# Dify 本地启动脚本（WSL2 Docker Engine）
$ErrorActionPreference = 'SilentlyContinue'
$root = $PSScriptRoot
# 代理脚本使用系统 PATH 中的 python（如未配置，请先设置环境变量 DSH_PYTHON 指向本机 python.exe）
$python = if ($env:DSH_PYTHON) { $env:DSH_PYTHON } else { 'python' }

Write-Host '1. 启动 WSL 与 Docker ...'
$null = wsl.exe -d Ubuntu -u root -- bash -lc "systemctl start docker; sleep 2; cd /opt/dify/docker && docker compose up -d"

Write-Host '2. 保持 WSL 会话，避免空闲自动关闭 ...'
Start-Process -FilePath 'wsl.exe' -ArgumentList '-d','Ubuntu','-u','root','--','bash','-lc','while true; do sleep 3600; done' -WindowStyle Hidden

Write-Host '3. 获取 WSL IP ...'
$ips = wsl.exe -d Ubuntu -u root -- hostname -I
$ip = ($ips -split '\s+')[0]
Write-Host "   WSL IP = $ip"

Write-Host '4. 启动 localhost:80 -> WSL:80 代理 ...'
& "$root\start_dify_proxy.cmd" $ip

Write-Host '5. 等待 Dify ...'
$ok = $false
for ($i=0; $i -lt 40; $i++) {
  try {
    $r = Invoke-WebRequest -Uri 'http://localhost/console/api/setup' -UseBasicParsing -TimeoutSec 5
    if ($r.StatusCode -eq 200) { $ok = $true; break }
  } catch {}
  Start-Sleep -Seconds 2
}

if ($ok) {
  Write-Host 'Dify 已就绪：http://localhost'
  Write-Host '账号：<DIFY_ADMIN_EMAIL> / <DIFY_ADMIN_PASSWORD>（首次安装时自行设置，勿使用默认弱密码）'
  Write-Host '应用：工作室 -> WMS知识问答-HTTP-RAG -> 测试运行'
  Start-Process 'http://localhost'
} else {
  Write-Host 'Dify 未就绪，请查看：wsl -d Ubuntu -u root -- bash -lc "cd /opt/dify/docker && docker compose ps"'
}

Write-Host ''
Write-Host '提醒：Dify 的 HTTP 节点需要宿主机 RAG 8002；请先启动 PMF_WMS 的 rag-service（--host 0.0.0.0）。'
