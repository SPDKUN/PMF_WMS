#!/usr/bin/env bash
# ==========================================================================
# PMF_WMS 4-3 第 2 周（4.7）Nginx 负载均衡策略验证脚本（WSL / Linux 侧）
# --------------------------------------------------------------------------
# 功能：
#   1) 把 deploy/nginx/variants/upstream-<策略>.conf 复制覆盖到
#      deploy/nginx/conf.d/upstream.conf（与 switch-lb.ps1 的切换动作一致）；
#   2) docker compose exec -T nginx nginx -t 校验配置，通过后 nginx -s reload 热加载；
#   3) 对 http://127.0.0.1:18080/api/h 连续请求 12 次，从响应头 X-Upstream
#      统计命中 backend-a / backend-b 的次数，输出策略名 + 统计结果。
#
# 用法（在 WSL Ubuntu 内，需有权访问 docker，建议 root）：
#   bash <PROJECT_ROOT>/deploy/lb/verify-lb.sh roundrobin
#   bash .../verify-lb.sh leastconn
#   bash .../verify-lb.sh iphash
#   Windows 宿主机也可这样调起（与 start-4-3.ps1 一致）：
#   wsl.exe -d Ubuntu -u root -- bash <PROJECT_ROOT>/deploy/lb/verify-lb.sh roundrobin
#
# 前置条件：WSL 内 Docker 已启动，pmf-wms 的 nginx / backend-a / backend-b 容器已运行。
# 原理说明：deploy/nginx/nginx.conf 的 location /api/ 内配置了
#       add_header X-Upstream $upstream_addr always;
#   $upstream_addr 是 Nginx 内置变量，值为本次请求实际命中的上游地址
#   （IP:端口，例如 172.20.0.5:8088），因此脚本按端口归类：
#       8088 -> backend-a； 8089 -> backend-b。
# ==========================================================================
set -uo pipefail   # 不用 set -e：单次 curl 失败交由末尾统一判断，便于输出完整统计

# 根据脚本位置定位项目根目录（兼容从任意目录执行）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

CONF_DIR="${PROJECT_ROOT}/deploy/nginx/conf.d"
VARIANT_DIR="${PROJECT_ROOT}/deploy/nginx/variants"
TARGET_CONF="${CONF_DIR}/upstream.conf"

NGINX_PORT=18080
REQUEST_COUNT=12
TARGET_URL="http://127.0.0.1:${NGINX_PORT}/api/h"

STRATEGY="${1:-}"
case "${STRATEGY}" in
    roundrobin)
        VARIANT="${VARIANT_DIR}/upstream-round-robin.conf"
        STRATEGY_NAME="轮询（round-robin，Nginx 默认）"
        ;;
    leastconn)
        VARIANT="${VARIANT_DIR}/upstream-least-conn.conf"
        STRATEGY_NAME="最少连接（least_conn）"
        ;;
    iphash)
        VARIANT="${VARIANT_DIR}/upstream-ip-hash.conf"
        STRATEGY_NAME="IP 哈希（ip_hash）"
        ;;
    *)
        echo "用法: bash $0 roundrobin|leastconn|iphash" >&2
        exit 1
        ;;
esac

echo "=================================================="
echo " 负载均衡验证：策略 ${STRATEGY}（${STRATEGY_NAME}）"
echo "=================================================="

# 0) 环境检查（不自动 docker compose up，避免与 Lead 的构建 / 联调冲突）
if ! command -v docker >/dev/null 2>&1; then
    echo "[错误] 未找到 docker 命令，请在 WSL Ubuntu 内运行本脚本。" >&2
    exit 1
fi
if ! docker info >/dev/null 2>&1; then
    echo "[错误] Docker 未运行：请先在 WSL 内启动 Docker（systemctl start docker）。" >&2
    exit 1
fi

cd "${PROJECT_ROOT}" || { echo "[错误] 无法进入项目目录：${PROJECT_ROOT}" >&2; exit 1; }

if [ ! -f "${VARIANT}" ]; then
    echo "[错误] 找不到策略模板文件：${VARIANT}" >&2
    exit 1
fi

# 1) 切换当前生效的 upstream 配置（与 deploy/lb/switch-lb.ps1 相同动作）
echo "[1/3] 切换 upstream 配置：deploy/nginx/conf.d/upstream.conf <- deploy/nginx/variants/$(basename "${VARIANT}")"
mkdir -p "${CONF_DIR}"
if ! cp -f "${VARIANT}" "${TARGET_CONF}"; then
    echo "[错误] 复制策略模板失败：${VARIANT}" >&2
    exit 1
fi

# 2) nginx -t 校验 + nginx -s reload 热加载（不重启容器、不中断业务）
echo "[2/3] 校验并热加载 Nginx（docker compose exec -T nginx）..."
if ! docker compose exec -T nginx nginx -t; then
    echo "[错误] nginx -t 未通过，请检查 deploy/nginx/nginx.conf 与 conf.d/upstream.conf。" >&2
    exit 1
fi
if ! docker compose exec -T nginx nginx -s reload; then
    echo "[错误] nginx -s reload 失败，请检查 nginx 容器状态：docker compose ps" >&2
    exit 1
fi
sleep 2   # 等待新的 worker 进程接管，避免把旧配置处理的请求计入统计

# 3) 连续请求 12 次，从响应头 X-Upstream 统计各后端命中次数
HEADER_DUMP="$(mktemp)"
trap 'rm -f "${HEADER_DUMP}"' EXIT

echo "[3/3] 请求 ${TARGET_URL} 共 ${REQUEST_COUNT} 次，统计 X-Upstream ..."
count_a=0
count_b=0
count_unknown=0
count_failed=0
for ((i = 1; i <= REQUEST_COUNT; i++)); do
    : > "${HEADER_DUMP}"
    http_code="$(curl -sS -o /dev/null -D "${HEADER_DUMP}" -w '%{http_code}' --max-time 10 "${TARGET_URL}" 2>/dev/null)"
    # 响应头为 CRLF，先去掉 CR 再取 X-Upstream 的值（形如 172.20.0.5:8088）
    upstream_addr="$(tr -d '\r' < "${HEADER_DUMP}" | awk -F': ' 'tolower($1) == "x-upstream" { print $2; exit }')"

    if [ "${http_code}" != "200" ]; then
        count_failed=$((count_failed + 1))
        printf '  第 %2d 次：HTTP %s（请求未成功），X-Upstream=%s\n' "${i}" "${http_code:-000}" "${upstream_addr:-<空>}"
        continue
    fi
    if [ -z "${upstream_addr}" ]; then
        count_unknown=$((count_unknown + 1))
        printf '  第 %2d 次：HTTP 200，但响应头无 X-Upstream\n' "${i}"
        continue
    fi

    # 重试时 $upstream_addr 可能是逗号分隔的地址列表，这里按首个命中端口归类
    case "${upstream_addr}" in
        *:8088*) count_a=$((count_a + 1)); hit="backend-a" ;;
        *:8089*) count_b=$((count_b + 1)); hit="backend-b" ;;
        *)       count_unknown=$((count_unknown + 1)); hit="未识别" ;;
    esac
    printf '  第 %2d 次：X-Upstream=%-22s -> %s\n' "${i}" "${upstream_addr}" "${hit}"
done

echo "--------------------------------------------------"
echo " 策略      ：${STRATEGY}（${STRATEGY_NAME}）"
echo " 请求地址  ：${TARGET_URL}"
echo " 请求次数  ：${REQUEST_COUNT}"
echo " backend-a ：${count_a} 次（X-Upstream 端口 8088）"
echo " backend-b ：${count_b} 次（X-Upstream 端口 8089）"
echo " 请求失败  ：${count_failed} 次"
echo " 未识别    ：${count_unknown} 次"
echo "--------------------------------------------------"

# 4) 结果判定
if [ "${count_failed}" -gt 0 ] || [ "${count_unknown}" -gt 0 ]; then
    echo "[失败] 存在请求失败或缺少 X-Upstream 响应头，请检查："
    echo '  1) 容器是否全部 healthy：docker compose ps（nginx / backend-a / backend-b）'
    echo '  2) nginx.conf 的 location /api/ 是否配置 add_header X-Upstream $upstream_addr always;'
    echo '  3) 经 Nginx 访问后端是否正常：curl -i http://127.0.0.1:18080/api/h'
    exit 1
fi

if [ "${STRATEGY}" = "iphash" ]; then
    echo "说明：ip_hash 策略下同一客户端（同一源 IP）固定命中同一后端，"
    echo "      即本机连续 12 次请求应全部由同一个 backend 处理（会话保持）。"
    if [ "${count_a}" -gt 0 ] && [ "${count_b}" -gt 0 ]; then
        echo "[提示] 本次统计命中了两个后端，请确认测试源 IP 是否变化、后端是否发生过故障切换。"
    else
        echo "[通过] 12 次请求全部命中同一后端，ip_hash 会话保持生效。"
    fi
else
    if [ "${count_a}" -gt 0 ] && [ "${count_b}" -gt 0 ]; then
        echo "[通过] backend-a / backend-b 均被命中，${STRATEGY_NAME} 负载均衡生效。"
    else
        echo "[失败] 12 次请求只命中了一个后端，请检查双实例是否都 healthy、"
        echo "       deploy/nginx/conf.d/upstream.conf 是否同时包含 backend-a:8088 与 backend-b:8089。"
        exit 1
    fi
fi
