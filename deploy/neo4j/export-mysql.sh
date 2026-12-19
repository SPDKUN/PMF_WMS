#!/usr/bin/env bash
# ==========================================================================
# 4.8 MySQL → Neo4j 关系数据迁移：第 1 步「导出」
# --------------------------------------------------------------------------
# 作用：从 compose 的 MySQL 主库（服务名 mysql）把 WMS 的业务关系数据导出为
#       JSON Lines（每行一条 JSON_OBJECT），输出到 deploy/neo4j/data/*.json，
#       供 graph-service/scripts/migrate_wms.py 读取并写入 Neo4j。
#
# 导出表与字段（字段名以 SQL 表实际 SHOW COLUMNS 结果为准，脚本会先校验）：
#   warehouse(warehouse_id, warehouse_name, total_slots, available_slots, status)
#   zone(zone_id, zone_name, warehouse_id)
#   location(location_id, location_name, zone_id)
#   goods(goods_id, goods_name, quantity)
#   batch(batch_id, goods_id, batch_status, remaining_quantity)
#   inventory(goods_id, batch_id, warehouse_id, zone_id, location_id,
#             quantity, inventory_status)
#
# 为什么用 JSON_OBJECT：
#   - 一行一条记录，迁移脚本按行 json.loads 即可，不需要额外解析 CSV 转义；
#   - mysql 客户端用 -N -B -r（--raw 关闭反斜杠转义，保证 JSON 里的 \n、\" 不被打断）
#     和 --default-character-set=utf8mb4（中文正常输出）。
#
# 用法（在 Windows 项目根目录执行）：
#   wsl.exe -d Ubuntu -u root -- bash deploy/neo4j/export-mysql.sh
# 等价 WSL 内执行：
#   cd <项目根目录> && bash deploy/neo4j/export-mysql.sh
#
# 说明：
#   - 只读查询，不改数据库；密码从项目根目录 .env 的 DB_PASSWORD 读取（读不到用默认值）；
#   - 不执行 docker compose up/down，只用 docker compose exec 调 mysql 客户端；
#   - 容器可能因 WSL Docker 重启短暂不可用，脚本对「等待服务就绪」和「单表导出」都做了重试。
# ==========================================================================
set -euo pipefail

# ---------- 0. 路径：脚本内部 cd 到项目根目录（WSL 路径 /mnt/f/...） ----------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${PROJECT_ROOT}"

DATA_DIR="${DATA_DIR:-${PROJECT_ROOT}/deploy/neo4j/data}"
DB_NAME="${DB_NAME:-pmf}"
COMPOSE_SERVICE="${COMPOSE_SERVICE:-mysql}"
RETRY_TIMES="${RETRY_TIMES:-5}"
mkdir -p "${DATA_DIR}"

log()  { echo "[export-mysql] $*"; }
fail() { echo "[export-mysql][ERROR] $*" >&2; exit 1; }

# ---------- 1. 读取数据库密码（.env 的 DB_PASSWORD，默认与 docker-compose.yml 一致） ----------
DB_PASSWORD="${DB_PASSWORD:-}"
if [[ -z "${DB_PASSWORD}" && -f ".env" ]]; then
  DB_PASSWORD="$(grep -E '^DB_PASSWORD=' .env | tail -n 1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")"
fi
DB_PASSWORD="${DB_PASSWORD:-PmfWms_Dev_2026}"

# ---------- 2. 检查 docker / compose 与 mysql 服务 ----------
command -v docker >/dev/null 2>&1 || fail "未找到 docker 命令：请在 WSL Ubuntu 中执行本脚本（Windows 侧无 docker CLI）"
docker compose version >/dev/null 2>&1 || fail "未找到 docker compose（v2）插件"

# 用 MYSQL_PWD 传密码，避免命令行明文密码触发 mysql 客户端告警，也避免密码出现在进程列表里
mysql_exec() {
  docker compose exec -T -e MYSQL_PWD="${DB_PASSWORD}" "${COMPOSE_SERVICE}" \
    mysql -uroot -N -B -r --default-character-set=utf8mb4 "${DB_NAME}" -e "$1"
}

wait_mysql() {
  local i
  for ((i = 1; i <= RETRY_TIMES; i++)); do
    if docker compose ps --format '{{.Service}} {{.State}}' 2>/dev/null | grep -qE "^mysql[[:space:]]+running"; then
      if docker compose exec -T -e MYSQL_PWD="${DB_PASSWORD}" "${COMPOSE_SERVICE}" \
           mysqladmin -uroot ping --silent >/dev/null 2>&1; then
        return 0
      fi
    fi
    log "等待 MySQL 主库就绪（第 ${i}/${RETRY_TIMES} 次）..."
    sleep 3
  done
  return 1
}

wait_mysql || fail "MySQL 主库（compose 服务 mysql）未就绪：请确认容器已启动（WSL 内执行 docker compose ps），稍后重试"

# ---------- 3. 字段校验（以 SHOW COLUMNS 为准，防止表结构与预期不一致） ----------
check_columns() {
  local table="$1"; shift
  local cols
  cols="$(mysql_exec "SHOW COLUMNS FROM ${DB_NAME}.${table};" 2>/dev/null | cut -f1 | tr -d '\r')" || {
    fail "读取表 ${table} 的字段失败（表不存在或无权限）"
  }
  local col
  for col in "$@"; do
    if ! printf '%s\n' "${cols}" | grep -qx "${col}"; then
      fail "表 ${table} 缺少字段 ${col}；实际字段：$(printf '%s' "${cols}" | tr '\n' ' ')"
    fi
  done
}

check_columns warehouse warehouse_id warehouse_name total_slots available_slots status
check_columns zone zone_id zone_name warehouse_id
check_columns location location_id location_name zone_id
check_columns goods goods_id goods_name quantity
check_columns batch batch_id goods_id batch_status remaining_quantity
check_columns inventory goods_id batch_id warehouse_id zone_id location_id quantity inventory_status
log "6 张表字段校验通过（以 SHOW COLUMNS 为准）"

# ---------- 4. 导出：每行一个 JSON_OBJECT ----------
# 参数：表名、排序列、导出字段...
export_table() {
  local table="$1"
  local order_by="$2"
  shift 2
  local cols=("$@")
  local json_pairs="" col
  for col in "${cols[@]}"; do
    json_pairs+="'${col}', ${col}, "
  done
  json_pairs="${json_pairs%, }"
  local sql="SELECT JSON_OBJECT(${json_pairs}) FROM ${table} ORDER BY ${order_by}"
  local out="${DATA_DIR}/${table}.json"
  local tmp="${out}.tmp"
  local attempt rows first_line
  rm -f "${tmp}"
  for ((attempt = 1; attempt <= RETRY_TIMES; attempt++)); do
    if mysql_exec "${sql}" > "${tmp}" 2> "${tmp}.err"; then
      if [[ -s "${tmp}" ]]; then
        break
      fi
      log "表 ${table} 导出结果为空（第 ${attempt}/${RETRY_TIMES} 次），重试..."
    else
      log "表 ${table} 导出失败（第 ${attempt}/${RETRY_TIMES} 次）：$(tr '\n' ' ' < "${tmp}.err")"
    fi
    if (( attempt == RETRY_TIMES )); then
      rm -f "${tmp}" "${tmp}.err"
      fail "表 ${table} 导出失败（已重试 ${RETRY_TIMES} 次，请检查 MySQL 容器状态）"
    fi
    sleep 2
  done
  rm -f "${tmp}.err"

  # 校验：每行必须是合法 JSON（有 python3 时逐行 json.loads；否则做括号/行数兜底检查）
  if command -v python3 >/dev/null 2>&1; then
    if ! python3 - "${tmp}" "${table}" <<'PY'
import json, sys
path, table = sys.argv[1], sys.argv[2]
count = 0
with open(path, "r", encoding="utf-8") as fh:
    for lineno, line in enumerate(fh, 1):
        text = line.strip()
        if not text:
            continue
        try:
            obj = json.loads(text)
        except Exception as exc:
            print("[ERROR] %s 第 %d 行不是合法 JSON：%s" % (table, lineno, exc), file=sys.stderr)
            sys.exit(1)
        if not isinstance(obj, dict):
            print("[ERROR] %s 第 %d 行不是 JSON 对象" % (table, lineno), file=sys.stderr)
            sys.exit(1)
        count += 1
if count == 0:
    print("[ERROR] %s 导出 0 行" % table, file=sys.stderr)
    sys.exit(1)
PY
    then
      rm -f "${tmp}"
      fail "表 ${table} 导出的 JSON 校验失败（详见上方错误）"
    fi
  else
    rows="$(wc -l < "${tmp}" | tr -d ' ')"
    [[ "${rows}" -gt 0 ]] || { rm -f "${tmp}"; fail "表 ${table} 导出 0 行"; }
    first_line="$(head -n 1 "${tmp}")"
    [[ "${first_line}" == "{"* && "${first_line}" == *"}" ]] || { rm -f "${tmp}"; fail "表 ${table} 导出内容不像 JSON：${first_line:0:80}"; }
  fi

  mv -f "${tmp}" "${out}"
  rows="$(wc -l < "${out}" | tr -d ' ')"
  EXPORTED_ROWS["${table}"]="${rows}"
}

declare -A EXPORTED_ROWS=()
export_table warehouse  warehouse_id warehouse_id warehouse_name total_slots available_slots status
export_table zone       zone_id      zone_id zone_name warehouse_id
export_table location   location_id  location_id location_name zone_id
export_table goods      goods_id     goods_id goods_name quantity
export_table batch      batch_id     batch_id goods_id batch_status remaining_quantity
export_table inventory  inventory_id goods_id batch_id warehouse_id zone_id location_id quantity inventory_status

# ---------- 5. 汇总输出 ----------
log "导出完成，数据目录：${DATA_DIR}"
printf '  %-10s %6s  %s\n' "表" "行数" "文件"
TOTAL=0
for table in warehouse zone location goods batch inventory; do
  rows="${EXPORTED_ROWS[${table}]:-0}"
  TOTAL=$((TOTAL + rows))
  printf '  %-10s %6s  %s\n' "${table}" "${rows}" "${DATA_DIR}/${table}.json"
done
log "合计 ${TOTAL} 行；下一步：graph-service/.venv/Scripts/python.exe graph-service/scripts/migrate_wms.py"
