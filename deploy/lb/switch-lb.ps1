<#
.SYNOPSIS
    PMF_WMS 4-3 第 2 周（4.7）Nginx 负载均衡策略热切换脚本（Windows 宿主机）。
.DESCRIPTION
    把 deploy/nginx/variants/upstream-<策略>.conf 复制覆盖到 deploy/nginx/conf.d/upstream.conf，
    然后通过 WSL Ubuntu 调用 docker compose exec -T nginx nginx -t 校验配置，
    校验通过后 nginx -s reload 热加载（不重启容器、不中断已有请求）。
    背景：deploy/nginx/nginx.conf 的 http 块 include /etc/nginx/conf.d/upstream.conf，
    当前生效的 upstream 由该文件定义，替换文件即可切换 轮询 / least_conn / ip_hash。
.PARAMETER Strategy
    roundrobin : 轮询（Nginx 默认策略）
    leastconn  : 最少连接（least_conn）
    iphash     : IP 哈希（ip_hash，同一客户端固定命中同一后端）
.EXAMPLE
    .\deploy\lb\switch-lb.ps1 -Strategy roundrobin
    .\deploy\lb\switch-lb.ps1 -Strategy leastconn
    .\deploy\lb\switch-lb.ps1 -Strategy iphash
.NOTES
    前置条件：WSL Ubuntu 内 Docker 已运行，pmf-wms 的 nginx 容器已启动
    （首次启动用项目根目录的 .\start-4-3.ps1）。
    本机没有 Windows Docker CLI，因此统一通过 wsl.exe 调用 docker compose。
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('roundrobin', 'leastconn', 'iphash')]
    [string]$Strategy
)

$ErrorActionPreference = 'Stop'

# deploy/lb/switch-lb.ps1 -> 项目根目录（PMF_WMS）
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)
$wslDistro = 'Ubuntu'

$variantFiles = @{
    roundrobin = 'upstream-round-robin.conf'
    leastconn  = 'upstream-least-conn.conf'
    iphash     = 'upstream-ip-hash.conf'
}
$strategyNames = @{
    roundrobin = '轮询（round-robin，Nginx 默认）'
    leastconn  = '最少连接（least_conn）'
    iphash     = 'IP 哈希（ip_hash，同一客户端固定命中同一后端）'
}

$confDir = Join-Path $projectRoot 'deploy/nginx/conf.d'
$variantDir = Join-Path $projectRoot 'deploy/nginx/variants'
$targetConf = Join-Path $confDir 'upstream.conf'
$variantPath = Join-Path $variantDir $variantFiles[$Strategy]

if (-not (Test-Path $variantPath)) {
    throw "找不到策略模板文件：$variantPath"
}

# Windows 路径转 WSL 路径：盘符 F: -> /mnt/f（与 start-4-3.ps1 的做法一致）
function ConvertTo-WslPath {
    param([string]$WindowsPath)
    $full = [System.IO.Path]::GetFullPath($WindowsPath)
    if ($full -notmatch '^([A-Za-z]):\\(.*)$') {
        throw "无法转换为 WSL 路径：$full"
    }
    $drive = $Matches[1].ToLowerInvariant()
    $rest = $Matches[2].Replace('\', '/')
    return "/mnt/$drive/$rest"
}

# 1) 用策略模板覆盖当前生效的 upstream 配置
New-Item -ItemType Directory -Force -Path $confDir | Out-Null
Copy-Item -Path $variantPath -Destination $targetConf -Force

# 复制后自检：确认文件内容确实是目标策略，避免复制失败或文件被其它进程占用
$confText = [System.IO.File]::ReadAllText($targetConf)
if ($confText -notmatch 'upstream\s+wms_backend') {
    throw "upstream.conf 内容异常：缺少 upstream wms_backend 定义。"
}
if ($confText -notmatch 'server\s+backend-a:8088' -or $confText -notmatch 'server\s+backend-b:8089') {
    throw "upstream.conf 内容异常：缺少 backend-a:8088 / backend-b:8089 两个 server。"
}
switch ($Strategy) {
    'leastconn' {
        if ($confText -notmatch 'least_conn\s*;') {
            throw "upstream.conf 未包含 least_conn 指令，切换失败。"
        }
    }
    'iphash' {
        if ($confText -notmatch 'ip_hash\s*;') {
            throw "upstream.conf 未包含 ip_hash 指令，切换失败。"
        }
    }
    'roundrobin' {
        if ($confText -match 'least_conn\s*;' -or $confText -match 'ip_hash\s*;') {
            throw "upstream.conf 混入了其它策略指令，切换失败。"
        }
    }
}
Write-Host "[1/3] 已写入 deploy/nginx/conf.d/upstream.conf" -ForegroundColor Green
Write-Host "      策略模板：deploy/nginx/variants/$($variantFiles[$Strategy])"
Write-Host "      目标策略：$($strategyNames[$Strategy])"

# 2) 通过 WSL 调用 docker compose：先 nginx -t 校验，再 nginx -s reload 热加载
$wslCmd = Get-Command wsl.exe -ErrorAction SilentlyContinue
if (-not $wslCmd) {
    throw "未找到 wsl.exe：本机没有 Windows Docker CLI，必须通过 WSL Ubuntu 调用 docker compose。"
}
$wslProjectPath = ConvertTo-WslPath $projectRoot
$remoteCommand = "cd '$wslProjectPath' && docker compose exec -T nginx nginx -t && docker compose exec -T nginx nginx -s reload"
Write-Host "[2/3] 通过 WSL（$wslDistro）校验并热加载 Nginx ..." -ForegroundColor Green
& wsl.exe -d $wslDistro -u root -- bash -lc $remoteCommand
if ($LASTEXITCODE -ne 0) {
    throw "Nginx 配置校验 / 热加载失败（退出码 $LASTEXITCODE）。请确认容器已启动：.\start-4-3.ps1 -Action ps"
}

# 3) 打印当前策略
Write-Host "[3/3] 当前负载均衡策略：$($strategyNames[$Strategy])" -ForegroundColor Green
Write-Host "      生效文件：deploy/nginx/conf.d/upstream.conf -> 容器内 /etc/nginx/conf.d/upstream.conf"
Write-Host "      验证分布：bash deploy/lb/verify-lb.sh $Strategy" -ForegroundColor Yellow
