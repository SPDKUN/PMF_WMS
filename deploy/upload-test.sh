#!/usr/bin/env bash
# ==========================================================================
# PMF_WMS 4-3 第 2 周（4.7）共享上传目录验证脚本（WSL / Linux 侧）
# --------------------------------------------------------------------------
# 验证目标：backend-a 写入共享卷 /data/upload 的文件，backend-b 也能通过
#           /upload/** 静态资源映射读到，证明「负载均衡下双实例共享上传文件」生效。
#
# 验证步骤：
#   1) 在 backend-a 容器内写入 /data/upload/file/2/a/shared-test.txt
#      （写入的是两实例共享卷 /data/upload，不是某个容器的私有目录）；
#   2) 分别请求 backend-a(8088) 与 backend-b(8089) 的 /upload/2/a/shared-test.txt；
#   3) 比较两份响应内容是否一致、是否与写入内容一致；
#   4) 清理测试文件（只删测试文件及其产生的空目录，保留其它上传文件）。
#
# 用法（在 WSL Ubuntu 内，需有权访问 docker，建议 root）：
#   bash <PROJECT_ROOT>/deploy/upload-test.sh
#   Windows 宿主机也可这样调起（与 start-4-3.ps1 一致）：
#   wsl.exe -d Ubuntu -u root -- bash <PROJECT_ROOT>/deploy/upload-test.sh
#
# 前置条件：WSL 内 Docker 已启动，backend-a / backend-b 容器已运行。
# 关联改动：WebMvcConfig 的 /upload/** 已改为读取 file.upload.root-path
#           （compose 注入 FILE_UPLOAD_ROOT=/data/upload/file/，双实例共享 /data/upload 卷）。
# ==========================================================================
set -uo pipefail

# 根据脚本位置定位项目根目录（兼容从任意目录执行）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

CONTAINER_A="backend-a"
BASE_URL_A="http://127.0.0.1:8088"
BASE_URL_B="http://127.0.0.1:8089"
# /upload/** 下的相对访问路径，与共享卷内的实际文件路径一一对应
UPLOAD_RELATIVE_PATH="2/a/shared-test.txt"
SHARED_TEST_DIR="/data/upload/file/2/a"
SHARED_TEST_FILE="${SHARED_TEST_DIR}/shared-test.txt"
TEST_CONTENT="PMF_WMS shared upload test $(date '+%Y-%m-%d %H:%M:%S')"

TMP_A="$(mktemp)"
TMP_B="$(mktemp)"

# 清理：删除测试文件与随之产生的空目录；docker 未启动时静默跳过；同时删除临时文件
cleanup() {
    docker compose -f "${PROJECT_ROOT}/docker-compose.yml" exec -T "${CONTAINER_A}" sh -c "rm -f '${SHARED_TEST_FILE}'; rmdir '${SHARED_TEST_DIR}' '$(dirname "${SHARED_TEST_DIR}")' 2>/dev/null || true" >/dev/null 2>&1 || true
    rm -f "${TMP_A}" "${TMP_B}"
}
trap cleanup EXIT

echo "=================================================="
echo " 共享上传目录验证（backend-a 写入，双实例读取）"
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

# 1) 通过 backend-a 容器向共享目录写入测试文件
echo "[1/4] 在 ${CONTAINER_A} 容器内写入共享文件：${SHARED_TEST_FILE}"
if ! docker compose exec -T "${CONTAINER_A}" sh -c "mkdir -p '${SHARED_TEST_DIR}' && printf '%s' '${TEST_CONTENT}' > '${SHARED_TEST_FILE}'"; then
    echo "[错误] 写入共享目录失败，请确认 backend-a 容器已启动：docker compose ps" >&2
    exit 1
fi

# 2) 分别通过两个后端实例的 /upload/** 静态资源映射读取同一文件
echo "[2/4] 分别请求两个实例的 /upload/${UPLOAD_RELATIVE_PATH}"
echo "       A: ${BASE_URL_A}/upload/${UPLOAD_RELATIVE_PATH}"
echo "       B: ${BASE_URL_B}/upload/${UPLOAD_RELATIVE_PATH}"
http_a="$(curl -sS -o "${TMP_A}" -w '%{http_code}' --max-time 10 "${BASE_URL_A}/upload/${UPLOAD_RELATIVE_PATH}" 2>/dev/null)"
http_b="$(curl -sS -o "${TMP_B}" -w '%{http_code}' --max-time 10 "${BASE_URL_B}/upload/${UPLOAD_RELATIVE_PATH}" 2>/dev/null)"

# 3) 比较两个实例读到的内容，并核对与写入内容是否一致
content_a="$(cat "${TMP_A}")"
content_b="$(cat "${TMP_B}")"
echo "[3/4] 响应结果比较："
echo "       backend-a(8088)：HTTP ${http_a}，内容：${content_a}"
echo "       backend-b(8089)：HTTP ${http_b}，内容：${content_b}"
echo "       写入内容        ：${TEST_CONTENT}"

fail=0
if [ "${http_a}" != "200" ]; then
    echo "[失败] backend-a 读取失败（HTTP ${http_a}）"
    fail=1
fi
if [ "${http_b}" != "200" ]; then
    echo "[失败] backend-b 读取失败（HTTP ${http_b}）"
    fail=1
fi
if ! cmp -s "${TMP_A}" "${TMP_B}"; then
    echo "[失败] 两个实例读到的内容不一致"
    fail=1
fi
if [ "${content_a}" != "${TEST_CONTENT}" ]; then
    echo "[失败] backend-a 读到内容与写入内容不一致"
    fail=1
fi
if [ "${content_b}" != "${TEST_CONTENT}" ]; then
    echo "[失败] backend-b 读到内容与写入内容不一致"
    fail=1
fi

# 4) 清理测试文件（先主动执行一次，trap 再兜底一次，保证不留垃圾文件）
echo "[4/4] 清理测试文件：${SHARED_TEST_FILE}"
cleanup
trap - EXIT

echo "--------------------------------------------------"
if [ "${fail}" -eq 0 ]; then
    echo "[通过] 共享卷生效：backend-a 写入的文件，backend-b 也能通过 /upload/** 读到相同内容。"
    exit 0
else
    echo "[失败] 共享上传目录验证未通过，请排查："
    echo '  1) docker-compose.yml 是否为 backend-a / backend-b 挂载同一共享卷 /data/upload；'
    echo '  2) 容器环境变量 FILE_UPLOAD_ROOT 是否为 /data/upload/file/；'
    echo '  3) WebMvcConfig 是否已改为读取 file.upload.root-path（旧代码写死 D:/upload/file/ 会 404）；'
    echo '  4) 后端镜像是否已用最新代码重新构建（docker compose up -d --build backend-a backend-b）。'
    exit 1
fi
