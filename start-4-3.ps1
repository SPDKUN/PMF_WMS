<#
.SYNOPSIS
    PMF_WMS 4-3 容器化一键启动脚本（Windows 宿主机）。
.DESCRIPTION
    优先使用 Windows 本机 docker CLI；若本机未安装 Docker CLI（当前环境即如此），
    则自动通过 WSL Ubuntu 调用 docker compose（WSL 内已安装 Docker 29.1.3 / Compose 2.40.3）。
    默认动作 up：构建镜像并后台启动全部容器，随后打印容器状态与访问地址。
.PARAMETER Action
    up（默认，构建并启动）/ ps（查看状态）/ logs（最近 100 行日志）/ restart（重启）/ down（停止并删除容器）
.EXAMPLE
    .\start-4-3.ps1
    .\start-4-3.ps1 -Action ps
    .\start-4-3.ps1 -Action down
#>
param(
    [ValidateSet('up', 'ps', 'logs', 'restart', 'down')]
    [string]$Action = 'up'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$wslDistro = 'Ubuntu'

# 把 Windows 路径转换为 WSL 路径：F:\a\b -> /mnt/f/a/b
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

# 1) 准备 .env（docker compose 会自动读取项目根目录的 .env）
$envFile = Join-Path $projectRoot '.env'
$envExample = Join-Path $projectRoot '.env.example'
if (-not (Test-Path $envFile)) {
    if (Test-Path $envExample) {
        Copy-Item -Path $envExample -Destination $envFile
        Write-Host "[提示] 未找到 .env，已从 .env.example 复制一份；如需修改数据库密码/大模型 Key 请编辑 .env。" -ForegroundColor Yellow
    }
    else {
        Write-Host "[警告] 项目根目录缺少 .env 与 .env.example，将直接使用 docker-compose.yml 内置默认值。" -ForegroundColor Yellow
    }
}

# 2) 选择 docker 调用方式：本机优先，其次 WSL
$localDocker = Get-Command docker -ErrorAction SilentlyContinue
if ($localDocker) {
    Write-Host "[信息] 使用 Windows 本机 Docker CLI：$($localDocker.Source)" -ForegroundColor Cyan
    $composeInvoker = {
        param([string[]]$ComposeArgs)
        & docker compose @ComposeArgs
    }
}
else {
    $wslProjectPath = ConvertTo-WslPath $projectRoot
    Write-Host "[信息] 未检测到 Windows Docker CLI，改用 WSL（$wslDistro）调用 docker compose。" -ForegroundColor Cyan
    Write-Host "[信息] WSL 项目路径：$wslProjectPath" -ForegroundColor DarkGray
    $composeInvoker = {
        param([string[]]$ComposeArgs)
        # systemctl start docker 可重复执行，Docker 已在运行时不会报错
        $command = "systemctl start docker 2>/dev/null || service docker start 2>/dev/null || true; " +
                   "cd '$wslProjectPath' && docker compose " + ($ComposeArgs -join ' ')
        & wsl.exe -d $wslDistro -u root -- bash -lc $command
    }
}

# 3) 按动作执行
$composeArgs = switch ($Action) {
    'up'      { @('up', '-d', '--build') }
    'ps'      { @('ps') }
    'logs'    { @('logs', '--tail=100') }
    'restart' { @('restart') }
    'down'    { @('down') }
}

Write-Host "==> docker compose $($composeArgs -join ' ')" -ForegroundColor Green
& $composeInvoker $composeArgs
if ($LASTEXITCODE -ne 0) {
    throw "docker compose 执行失败（退出码 $LASTEXITCODE），请检查 Docker 是否已启动。"
}

# 4) 启动/重启/查看状态后打印访问地址
if ($Action -in @('up', 'restart', 'ps')) {
    Write-Host ""
    Write-Host "==> docker compose ps" -ForegroundColor Green
    & $composeInvoker @('ps')

    Write-Host @"

------------------------------------------------------------------
 PMF_WMS 4-3 容器化部署访问地址
------------------------------------------------------------------
 前端（Nginx）    : http://localhost:18080
 后端 backend-a   : http://localhost:8088
 后端 backend-b   : http://localhost:8089
 Neo4j Browser    : http://localhost:7474
 MySQL            : 127.0.0.1:3307（root / 见 .env 的 DB_PASSWORD，库 pmf）
 Redis            : 127.0.0.1:6380
------------------------------------------------------------------
 说明：前端页面由 Nginx 托管 front/dist 构建产物，/api 由 Nginx 反向代理到双后端实例。
      首次启动 MySQL 会自动导入 deploy/mysql/init/01-pmf-data.sql（仅空数据卷时执行）。
------------------------------------------------------------------
"@ -ForegroundColor Green
}
