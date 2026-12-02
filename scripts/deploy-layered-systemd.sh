#!/usr/bin/env bash
set -Eeuo pipefail
export SYSTEMD_PAGER=""
export SYSTEMD_LESS=""
export PAGER=cat

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="${REPO_DIR:-/opt/goldenshare/goldenshare}"
BRANCH="${1:-main}"
ENV_FILE="${ENV_FILE:-/etc/goldenshare/web.env}"
SYSTEMCTL_BIN="${SYSTEMCTL_BIN:-/usr/bin/systemctl}"

WEB_SERVICE="${WEB_SERVICE:-goldenshare-web.service}"
WORKER_SERVICE="${WORKER_SERVICE:-goldenshare-ops-worker.service}"
SCHEDULER_SERVICE="${SCHEDULER_SERVICE:-goldenshare-ops-scheduler.service}"
DATE_COMPLETENESS_WORKER_SERVICE="${DATE_COMPLETENESS_WORKER_SERVICE:-goldenshare-date-completeness-worker.service}"
TASK_COMPLETION_WORKER_SERVICE="${TASK_COMPLETION_WORKER_SERVICE:-goldenshare-ops-task-completion-worker.service}"
STK_MINS_WORKER_SERVICE="${STK_MINS_WORKER_SERVICE:-goldenshare-ops-stk-mins-worker.service}"
INDEX_MINS_WORKER_SERVICE="${INDEX_MINS_WORKER_SERVICE:-goldenshare-ops-index-mins-worker.service}"
QTF_WORKER_SERVICE="${QTF_WORKER_SERVICE:-goldenshare-qtf-worker.service}"
REALTIME_COLLECTOR_SERVICE="${REALTIME_COLLECTOR_SERVICE:-goldenshare-realtime-collector.service}"

DEPLOY_FOUNDATION="${DEPLOY_FOUNDATION:-1}"
DEPLOY_OPS="${DEPLOY_OPS:-1}"
DEPLOY_PLATFORM="${DEPLOY_PLATFORM:-1}"
DEPLOY_REALTIME="${DEPLOY_REALTIME:-1}"
DEPLOY_QTF="${DEPLOY_QTF:-1}"
QTF_ONLY_MODE="${QTF_ONLY_MODE:-0}"
MAINTENANCE_MIGRATION_MODE="${MAINTENANCE_MIGRATION_MODE:-0}"
RUN_DB_MIGRATION="${RUN_DB_MIGRATION:-1}"
RUN_FRONTEND_BUILD="${RUN_FRONTEND_BUILD:-1}"
RUN_WEALTH_BUILD="${RUN_WEALTH_BUILD:-1}"
RUN_DEFAULT_SINGLE_SOURCE_SEED="${RUN_DEFAULT_SINGLE_SOURCE_SEED:-1}"
DEFAULT_SINGLE_SOURCE_SEED_KEY="${DEFAULT_SINGLE_SOURCE_SEED_KEY:-tushare}"
RUN_MONEYFLOW_MULTI_SOURCE_SEED="${RUN_MONEYFLOW_MULTI_SOURCE_SEED:-0}"
RUN_SYNC_UNITS="${RUN_SYNC_UNITS:-1}"
PIP_INSTALL_TARGET="${PIP_INSTALL_TARGET:-.}"
DEPLOY_LOCK_FILE="${DEPLOY_LOCK_FILE:-/tmp/goldenshare-deploy.lock}"
DEPLOY_LOCK_WAIT_SECONDS="${DEPLOY_LOCK_WAIT_SECONDS:-30}"
SYSTEMD_UNIT_DIR="${SYSTEMD_UNIT_DIR:-/etc/systemd/system}"
WEB_UNIT_SRC="${WEB_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-web.service}"
WORKER_UNIT_SRC="${WORKER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-ops-worker.service}"
SCHEDULER_UNIT_SRC="${SCHEDULER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-ops-scheduler.service}"
DATE_COMPLETENESS_WORKER_UNIT_SRC="${DATE_COMPLETENESS_WORKER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-date-completeness-worker.service}"
TASK_COMPLETION_WORKER_UNIT_SRC="${TASK_COMPLETION_WORKER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-ops-task-completion-worker.service}"
STK_MINS_WORKER_UNIT_SRC="${STK_MINS_WORKER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-ops-stk-mins-worker.service}"
INDEX_MINS_WORKER_UNIT_SRC="${INDEX_MINS_WORKER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-ops-index-mins-worker.service}"
QTF_WORKER_UNIT_SRC="${QTF_WORKER_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-qtf-worker.service}"
REALTIME_COLLECTOR_UNIT_SRC="${REALTIME_COLLECTOR_UNIT_SRC:-${SCRIPT_DIR}/goldenshare-realtime-collector.service}"

HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:8000/api/health}"
HEALTH_V1_URL="${HEALTH_V1_URL:-http://127.0.0.1:8000/api/v1/health}"
EXPECTED_WEB_ENTRY_MODULE="${EXPECTED_WEB_ENTRY_MODULE:-src.app.web.run}"

log() {
  echo "[$(date '+%F %T')] $*"
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "缺少命令: $1"
    exit 1
  }
}

require_file() {
  [[ -f "$1" ]] || {
    echo "缺少文件: $1"
    exit 1
  }
}

sudo_systemctl() {
  sudo -n "${SYSTEMCTL_BIN}" "$@"
}

sync_systemd_unit() {
  local src="$1"
  local dst="$2"
  if [[ ! -f "${src}" ]]; then
    echo "缺少 unit 源文件: ${src}"
    exit 1
  fi
  if [[ -f "${dst}" ]] && cmp -s "${src}" "${dst}"; then
    return 1
  fi
  if ! sudo -n install -m 644 "${src}" "${dst}" >/dev/null 2>&1; then
    echo "同步 unit 失败: ${dst}"
    echo "请确认部署用户具备 sudo 安装 unit 权限，或使用 --skip-sync-units 跳过。"
    exit 1
  fi
  log "已同步 unit: ${dst}"
  return 0
}

sync_units_if_needed() {
  if [[ "${RUN_SYNC_UNITS}" != "1" ]]; then
    log "4/13 跳过 unit 同步（RUN_SYNC_UNITS=0）"
    return
  fi
  local changed=0
  local web_dst="${SYSTEMD_UNIT_DIR}/${WEB_SERVICE}"
  local worker_dst="${SYSTEMD_UNIT_DIR}/${WORKER_SERVICE}"
  local scheduler_dst="${SYSTEMD_UNIT_DIR}/${SCHEDULER_SERVICE}"
  local date_completeness_worker_dst="${SYSTEMD_UNIT_DIR}/${DATE_COMPLETENESS_WORKER_SERVICE}"
  local task_completion_worker_dst="${SYSTEMD_UNIT_DIR}/${TASK_COMPLETION_WORKER_SERVICE}"
  local stk_mins_worker_dst="${SYSTEMD_UNIT_DIR}/${STK_MINS_WORKER_SERVICE}"
  local index_mins_worker_dst="${SYSTEMD_UNIT_DIR}/${INDEX_MINS_WORKER_SERVICE}"
  local qtf_worker_dst="${SYSTEMD_UNIT_DIR}/${QTF_WORKER_SERVICE}"
  local realtime_collector_dst="${SYSTEMD_UNIT_DIR}/${REALTIME_COLLECTOR_SERVICE}"

  if [[ "${QTF_ONLY_MODE}" == "1" ]]; then
    if sync_systemd_unit "${QTF_WORKER_UNIT_SRC}" "${qtf_worker_dst}"; then
      changed=1
    fi
    if [[ "${changed}" == "1" ]]; then
      sudo_systemctl daemon-reload
    fi
    return
  fi

  if sync_systemd_unit "${WEB_UNIT_SRC}" "${web_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${WORKER_UNIT_SRC}" "${worker_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${SCHEDULER_UNIT_SRC}" "${scheduler_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${DATE_COMPLETENESS_WORKER_UNIT_SRC}" "${date_completeness_worker_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${TASK_COMPLETION_WORKER_UNIT_SRC}" "${task_completion_worker_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${STK_MINS_WORKER_UNIT_SRC}" "${stk_mins_worker_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${INDEX_MINS_WORKER_UNIT_SRC}" "${index_mins_worker_dst}"; then
    changed=1
  fi
  if [[ "${DEPLOY_QTF}" == "1" ]] && sync_systemd_unit "${QTF_WORKER_UNIT_SRC}" "${qtf_worker_dst}"; then
    changed=1
  fi
  if sync_systemd_unit "${REALTIME_COLLECTOR_UNIT_SRC}" "${realtime_collector_dst}"; then
    changed=1
  fi

  if [[ "${changed}" == "1" ]]; then
    log "检测到 unit 变更，执行 systemd daemon-reload"
    sudo_systemctl daemon-reload
  else
    log "unit 无变化，跳过同步写入"
  fi
}

assert_web_entry_module() {
  local output
  output="$(sudo_systemctl cat "${WEB_SERVICE}" 2>/dev/null || true)"
  if [[ -z "${output}" ]]; then
    echo "无法读取 ${WEB_SERVICE} 配置，请检查 systemd 状态。"
    exit 1
  fi
  if ! printf '%s\n' "${output}" | grep -q "${EXPECTED_WEB_ENTRY_MODULE}"; then
    echo "当前 ${WEB_SERVICE} 未指向期望入口模块: ${EXPECTED_WEB_ENTRY_MODULE}"
    echo "请同步 unit 后重试。"
    exit 1
  fi
}

acquire_deploy_lock() {
  require_cmd flock
  mkdir -p "$(dirname "${DEPLOY_LOCK_FILE}")"
  exec 9>"${DEPLOY_LOCK_FILE}"
  if ! flock -w "${DEPLOY_LOCK_WAIT_SECONDS}" 9; then
    echo "获取部署锁超时（${DEPLOY_LOCK_FILE}），请稍后重试。"
    exit 1
  fi
}

ensure_sudo_ready() {
  if ! sudo -n -l "${SYSTEMCTL_BIN}" daemon-reload >/dev/null 2>&1; then
    cat <<'EOF'
当前用户无法无密码执行 sudo。
请先为部署用户配置受控 sudo 权限，至少允许：
  - systemctl daemon-reload
  - systemctl restart/status goldenshare-web.service
  - systemctl restart/status goldenshare-ops-worker.service
  - systemctl restart/status goldenshare-ops-scheduler.service
  - systemctl restart/status/enable goldenshare-date-completeness-worker.service
  - systemctl restart/status/enable goldenshare-ops-task-completion-worker.service
  - systemctl restart/status/enable goldenshare-ops-stk-mins-worker.service
  - systemctl restart/status/enable goldenshare-ops-index-mins-worker.service
  - systemctl restart/status/enable goldenshare-qtf-worker.service
  - systemctl restart/status goldenshare-realtime-collector.service
  - systemctl enable goldenshare-realtime-collector.service
EOF
    exit 1
  fi
}

check_sudo_permission() {
  if sudo -n -l "$@" >/dev/null 2>&1; then
    return 0
  fi
  printf '  -'
  printf ' %q' "$@"
  printf '\n'
  return 1
}

ensure_qtf_sudo_ready() {
  if [[ "${DEPLOY_QTF}" != "1" ]]; then
    return
  fi
  local missing=0
  local qtf_worker_dst="${SYSTEMD_UNIT_DIR}/${QTF_WORKER_SERVICE}"

  if [[ "${RUN_SYNC_UNITS}" == "1" ]]; then
    check_sudo_permission /usr/bin/install -m 644 "${QTF_WORKER_UNIT_SRC}" "${qtf_worker_dst}" || missing=1
  fi
  check_sudo_permission "${SYSTEMCTL_BIN}" daemon-reload || missing=1
  check_sudo_permission "${SYSTEMCTL_BIN}" enable "${QTF_WORKER_SERVICE}" || missing=1
  check_sudo_permission "${SYSTEMCTL_BIN}" restart "${QTF_WORKER_SERVICE}" || missing=1
  check_sudo_permission "${SYSTEMCTL_BIN}" status "${QTF_WORKER_SERVICE}" || missing=1

  if [[ "${missing}" == "1" ]]; then
    echo "QTF 部署缺少以上无密码 sudo 精确权限；尚未拉代码、安装依赖、构建、迁移或重启服务。"
    echo "请先安全更新 /etc/sudoers.d/goldenshare-deploy 并通过 visudo -cf 校验。"
    exit 1
  fi
}

ensure_runtime_ready() {
  require_file "${ENV_FILE}"
  require_file "${REPO_DIR}/.venv/bin/python"
  require_file "${REPO_DIR}/.venv/bin/pip"
  require_file "${REPO_DIR}/.venv/bin/goldenshare"
}

load_runtime_env() {
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
}

verify_technical_indicator_installation() {
  log "校验技术指标包与主工程配置"
  .venv/bin/python -I -B scripts/check_technical_indicator_package.py --installed
  GOLDENSHARE_ENV_FILE="${ENV_FILE}" .venv/bin/python - <<'PY'
from src.app.runtime.technical_indicators.composition import build_runtime_config
from src.foundation.config.settings import get_settings

config = build_runtime_config(get_settings())
print(f"技术指标包与主工程配置校验通过，数据源={config.data_location}")
PY
}

restart_layer_services() {
  local layer="$1"
  case "${layer}" in
    foundation)
      log "重启 Foundation 执行层（worker）"
      sudo_systemctl restart "${WORKER_SERVICE}"
      ;;
    ops)
      log "重启 Ops 调度层（scheduler）"
      sudo_systemctl restart "${SCHEDULER_SERVICE}"
      log "启用 Ops 审计执行层（date completeness worker）自启动"
      sudo_systemctl enable "${DATE_COMPLETENESS_WORKER_SERVICE}" >/dev/null
      log "重启 Ops 审计执行层（date completeness worker）"
      sudo_systemctl restart "${DATE_COMPLETENESS_WORKER_SERVICE}"
      ;;
    platform)
      log "重启 Platform 接口层（web）"
      sudo_systemctl restart "${WEB_SERVICE}"
      ;;
    *)
      echo "未知层: ${layer}"
      exit 1
      ;;
  esac
}

restart_task_completion_worker_if_needed() {
  if [[ "${DEPLOY_FOUNDATION}" == "1" || "${DEPLOY_OPS}" == "1" ]]; then
    log "启用 Ops 任务完成副作用 worker 自启动"
    sudo_systemctl enable "${TASK_COMPLETION_WORKER_SERVICE}" >/dev/null
    log "重启 Ops 任务完成副作用 worker"
    sudo_systemctl restart "${TASK_COMPLETION_WORKER_SERVICE}"
  else
    log "跳过 Ops 任务完成副作用 worker 重启（DEPLOY_FOUNDATION=0 且 DEPLOY_OPS=0）"
  fi
}

restart_minute_workers_if_needed() {
  if [[ "${DEPLOY_FOUNDATION}" == "1" || "${DEPLOY_OPS}" == "1" ]]; then
    log "启用股票分钟线专用 worker 自启动"
    sudo_systemctl enable "${STK_MINS_WORKER_SERVICE}" >/dev/null
    log "重启股票分钟线专用 worker"
    sudo_systemctl restart "${STK_MINS_WORKER_SERVICE}"
    log "启用指数分钟线专用 worker 自启动"
    sudo_systemctl enable "${INDEX_MINS_WORKER_SERVICE}" >/dev/null
    log "重启指数分钟线专用 worker"
    sudo_systemctl restart "${INDEX_MINS_WORKER_SERVICE}"
    if [[ "${DEPLOY_FOUNDATION}" != "1" && "${DEPLOY_OPS}" == "1" ]]; then
      log "重启通用 worker 以加载分钟线排除规则（Ops-only 发布）"
      sudo_systemctl restart "${WORKER_SERVICE}"
    fi
  else
    log "跳过分钟线专用 worker 重启（DEPLOY_FOUNDATION=0 且 DEPLOY_OPS=0）"
  fi
}

restart_qtf_worker_if_needed() {
  if [[ "${DEPLOY_QTF}" == "1" ]]; then
    log "启用 QTF worker 自启动"
    sudo_systemctl enable "${QTF_WORKER_SERVICE}" >/dev/null
    log "重启 QTF worker"
    sudo_systemctl restart "${QTF_WORKER_SERVICE}"
  else
    log "跳过 QTF worker 重启（DEPLOY_QTF=0）"
  fi
}

print_service_status() {
  local service_name="$1"
  local output
  if output="$(sudo_systemctl status "${service_name}" 2>&1)"; then
    printf '%s\n' "${output}" | cat
    return 0
  fi
  if printf '%s' "${output}" | grep -qiE "password is required|not allowed to run sudo|a terminal is required"; then
    log "跳过状态打印（sudo 规则未覆盖: systemctl status ${service_name}）"
    return 0
  fi
  printf '%s\n' "${output}" | cat
  return 0
}

health_check() {
  local url="$1"
  local label="$2"
  local ok=0
  for i in {1..30}; do
    if curl -fsS "${url}" >/dev/null 2>&1; then
      ok=1
      log "${label} 健康检查通过（第 ${i} 次）"
      break
    fi
    sleep 1
  done
  if [[ "${ok}" -ne 1 ]]; then
    echo "${label} 健康检查失败：30秒内 ${url} 未就绪"
    exit 1
  fi
}

main() {
  log "开始分层发版，分支=${BRANCH}"
  require_cmd git
  if [[ "${RUN_FRONTEND_BUILD}" == "1" || "${RUN_WEALTH_BUILD}" == "1" ]]; then
    require_cmd npm
  fi
  require_cmd curl
  require_cmd sudo
  require_cmd cmp
  require_cmd install
  require_cmd "${SYSTEMCTL_BIN}"

  ensure_qtf_sudo_ready
  acquire_deploy_lock
  if [[ "${MAINTENANCE_MIGRATION_MODE}" != "1" ]]; then
    ensure_sudo_ready
  fi
  ensure_runtime_ready

  cd "${REPO_DIR}"

  log "1/12 拉取代码"
  git fetch --all --prune
  git checkout "${BRANCH}"
  git pull --ff-only origin "${BRANCH}"

  log "2/12 安装后端依赖（target=${PIP_INSTALL_TARGET}）"
  local indicator_package_status
  indicator_package_status="$(git status --porcelain --untracked-files=all -- packages/technical_indicators)"
  if [[ -n "${indicator_package_status}" ]]; then
    log "技术指标包目录存在未提交的改动，停止安装"
    exit 1
  fi
  .venv/bin/python -I -B scripts/check_technical_indicator_package.py --before-install
  .venv/bin/pip install ./packages/technical_indicators -e "${PIP_INSTALL_TARGET}"
  verify_technical_indicator_installation

  if [[ "${RUN_FRONTEND_BUILD}" == "1" ]]; then
    log "3/12 构建前端"
    cd "${REPO_DIR}/frontend"
    npm ci
    npm run build
    cd "${REPO_DIR}"
  else
    log "3/12 跳过前端构建（RUN_FRONTEND_BUILD=0）"
  fi

  if [[ "${RUN_WEALTH_BUILD}" == "1" ]]; then
    log "4/12 构建财势乾坤行情系统前端"
    cd "${REPO_DIR}/wealth"
    npm ci
    npm run build
    cd "${REPO_DIR}"
  else
    log "4/12 跳过财势乾坤行情系统前端构建（RUN_WEALTH_BUILD=0）"
  fi

  sync_units_if_needed
  if [[ "${QTF_ONLY_MODE}" != "1" && "${MAINTENANCE_MIGRATION_MODE}" != "1" ]]; then
    assert_web_entry_module
  fi

  if [[ "${RUN_DB_MIGRATION}" == "1" ]]; then
    log "5/12 执行数据库迁移"
    load_runtime_env
    .venv/bin/goldenshare init-db
  else
    log "5/12 跳过数据库迁移（RUN_DB_MIGRATION=0）"
  fi

  if [[ "${RUN_DEFAULT_SINGLE_SOURCE_SEED}" == "1" ]]; then
    log "6/12 检测默认单源规则缺失（source=${DEFAULT_SINGLE_SOURCE_SEED_KEY}）"
    load_runtime_env
    seed_preview="$(
      .venv/bin/goldenshare ops-seed-default-single-source --source-key "${DEFAULT_SINGLE_SOURCE_SEED_KEY}"
    )"
    echo "${seed_preview}"
    missing_total="$(
      printf '%s\n' "${seed_preview}" \
        | awk -F= '/^created_(mapping_rules|cleansing_rules|resolution_policies|source_statuses)=/{sum+=$2} END{print sum+0}'
    )"
    if [[ "${missing_total}" -gt 0 ]]; then
      log "检测到缺失规则 ${missing_total} 项，执行按需初始化"
      .venv/bin/goldenshare ops-seed-default-single-source --apply --source-key "${DEFAULT_SINGLE_SOURCE_SEED_KEY}"
    else
      log "未检测到缺失规则，跳过初始化写入"
    fi
  else
    log "6/12 跳过默认单源规则检测/初始化（RUN_DEFAULT_SINGLE_SOURCE_SEED=0）"
  fi

  if [[ "${RUN_MONEYFLOW_MULTI_SOURCE_SEED}" == "1" ]]; then
    log "7/12 检测 moneyflow 多源融合骨架"
    load_runtime_env
    moneyflow_preview="$(
      .venv/bin/goldenshare ops-seed-moneyflow-multi-source
    )"
    echo "${moneyflow_preview}"
    moneyflow_delta="$(
      printf '%s\n' "${moneyflow_preview}" \
        | awk -F= '/^(created_mapping_rules|created_cleansing_rules|created_source_statuses|created_resolution_policy|updated_resolution_policy)=/{sum+=$2} END{print sum+0}'
    )"
    if [[ "${moneyflow_delta}" -gt 0 ]]; then
      log "检测到 moneyflow 多源骨架需写入 ${moneyflow_delta} 项，执行按需初始化"
      .venv/bin/goldenshare ops-seed-moneyflow-multi-source --apply
    else
      log "未检测到 moneyflow 多源骨架变更，跳过初始化写入"
    fi
  else
    log "7/12 跳过 moneyflow 多源骨架检测/初始化（RUN_MONEYFLOW_MULTI_SOURCE_SEED=0）"
  fi

  if [[ "${MAINTENANCE_MIGRATION_MODE}" == "1" ]]; then
    log "8/12 维护迁移模式：保持 systemd 与全部服务当前状态"
  else
    log "8/12 重新加载 systemd 配置"
    sudo_systemctl daemon-reload
  fi

  if [[ "${DEPLOY_FOUNDATION}" == "1" ]]; then
    restart_layer_services foundation
  else
    log "跳过 Foundation 层重启（DEPLOY_FOUNDATION=0）"
  fi

  if [[ "${DEPLOY_OPS}" == "1" ]]; then
    restart_layer_services ops
  else
    log "跳过 Ops 层重启（DEPLOY_OPS=0）"
  fi

  restart_task_completion_worker_if_needed
  restart_minute_workers_if_needed
  restart_qtf_worker_if_needed

  if [[ "${DEPLOY_PLATFORM}" == "1" ]]; then
    restart_layer_services platform
  else
    log "跳过 Platform 层重启（DEPLOY_PLATFORM=0）"
  fi

  if [[ "${DEPLOY_REALTIME}" == "1" ]]; then
    log "启用 Realtime 实时采集层自启动（collector）"
    sudo_systemctl enable "${REALTIME_COLLECTOR_SERVICE}" >/dev/null
    log "重启 Realtime 实时采集层（collector）"
    sudo_systemctl restart "${REALTIME_COLLECTOR_SERVICE}"
  else
    log "跳过 Realtime 实时采集层重启（DEPLOY_REALTIME=0）"
  fi

  if [[ "${MAINTENANCE_MIGRATION_MODE}" == "1" ]]; then
    log "9/12 Foundation 只读自检"
    load_runtime_env
    .venv/bin/goldenshare list-resources >/dev/null
    log "10-12/12 维护迁移模式：跳过 Ops 状态协调、Web 健康检查和服务状态读取"
  elif [[ "${QTF_ONLY_MODE}" != "1" ]]; then
    log "9/12 Foundation 自检"
    load_runtime_env
    .venv/bin/goldenshare list-resources >/dev/null

    log "10/12 Ops 自检"
    .venv/bin/goldenshare ops-reconcile-task-runs >/dev/null

    log "11/12 Platform 健康检查"
    health_check "${HEALTH_URL}" "Platform /api/health"
    health_check "${HEALTH_V1_URL}" "Platform /api/v1/health"
  else
    log "9-11/12 QTF-only：跳过其他子系统自检和 Web 健康检查"
  fi

  if [[ "${MAINTENANCE_MIGRATION_MODE}" == "1" ]]; then
    log "维护迁移完成；服务仍保持调用前状态，必须由维护流程单独验收并恢复"
  else
    log "12/12 服务状态"
  fi
  if [[ "${QTF_ONLY_MODE}" != "1" && "${MAINTENANCE_MIGRATION_MODE}" != "1" ]]; then
    print_service_status "${WEB_SERVICE}"
    print_service_status "${WORKER_SERVICE}"
    print_service_status "${SCHEDULER_SERVICE}"
    print_service_status "${DATE_COMPLETENESS_WORKER_SERVICE}"
    print_service_status "${TASK_COMPLETION_WORKER_SERVICE}"
    print_service_status "${STK_MINS_WORKER_SERVICE}"
    print_service_status "${INDEX_MINS_WORKER_SERVICE}"
    print_service_status "${REALTIME_COLLECTOR_SERVICE}"
  fi
  if [[ "${DEPLOY_QTF}" == "1" ]]; then
    print_service_status "${QTF_WORKER_SERVICE}"
  fi

  log "分层发版完成"
}

main "$@"
