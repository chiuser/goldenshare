#!/usr/bin/env bash
set -Eeuo pipefail

# 统一一键发版入口（兼容旧命令）：
#   bash scripts/deploy-systemd.sh main
# 内部转发到最新分层发布脚本。

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAYERED_SCRIPT="${SCRIPT_DIR}/deploy-layered-systemd.sh"
BRANCH="main"

usage() {
  cat <<'EOF'
用法:
  bash scripts/deploy-systemd.sh [branch] [options]

选项:
  --branch <name>         指定分支（等价于位置参数）
  --platform-only         仅发布 platform(web)
  --ops-only              仅发布 ops(scheduler/date-completeness/task-completion/minute workers)
  --foundation-only       仅发布 foundation(worker/task-completion/minute workers)
  --qtf-only              仅安装后端、执行迁移并同步/重启 QTF worker
  --seed-default-source   启用“默认单源规则缺失检测 + 按需初始化”（默认启用）
  --skip-seed-default-source 关闭“默认单源规则缺失检测 + 按需初始化”
  --seed-source <key>     初始化使用的数据源（默认 tushare）
  --seed-moneyflow-multi-source    启用“moneyflow 多源骨架检测 + 按需初始化”（默认关闭）
  --skip-seed-moneyflow-multi-source 关闭“moneyflow 多源骨架检测 + 按需初始化”
  --sync-units            启用“systemd unit 差异检测 + 按需同步”（默认启用）
  --skip-sync-units       关闭“systemd unit 差异检测 + 按需同步”
  --with-dev-deps         安装开发依赖（等价 pip install -e '.[dev]'）
  --pip-install-target <spec> 覆盖 pip 安装目标（默认 .）
  --indicator-version <版本> 就地构建指定的正式算子版本，默认使用源码 snapshot
  --skip-build            跳过前端构建
  --skip-wealth-build     跳过财势乾坤行情系统前端构建
  --with-realtime         显式发布/重启 realtime collector（*-only 模式默认不处理）
  --skip-realtime         跳过 realtime collector 发布/重启
  --skip-migration        跳过数据库迁移
  --maintenance-migration 维护窗口模式：只拉代码、安装后端并执行迁移，不构建、不 seed、不同步 unit、不重启服务
  --full                  全量发布（默认）
  -h, --help              显示帮助

示例:
  bash scripts/deploy-systemd.sh dev-interface --platform-only
  bash scripts/deploy-systemd.sh --branch dev-interface --skip-build
  bash scripts/deploy-systemd.sh dev-interface --seed-default-source --seed-source tushare
  bash scripts/deploy-systemd.sh dev-interface --maintenance-migration
EOF
}

# 默认保持“全量发布”行为
export DEPLOY_FOUNDATION="${DEPLOY_FOUNDATION:-1}"
export DEPLOY_OPS="${DEPLOY_OPS:-1}"
export DEPLOY_PLATFORM="${DEPLOY_PLATFORM:-1}"
export DEPLOY_REALTIME="${DEPLOY_REALTIME:-1}"
export DEPLOY_QTF="${DEPLOY_QTF:-1}"
export RUN_DB_MIGRATION="${RUN_DB_MIGRATION:-1}"
export RUN_FRONTEND_BUILD="${RUN_FRONTEND_BUILD:-1}"
export RUN_WEALTH_BUILD="${RUN_WEALTH_BUILD:-1}"
export RUN_DEFAULT_SINGLE_SOURCE_SEED="${RUN_DEFAULT_SINGLE_SOURCE_SEED:-1}"
export DEFAULT_SINGLE_SOURCE_SEED_KEY="${DEFAULT_SINGLE_SOURCE_SEED_KEY:-tushare}"
export RUN_MONEYFLOW_MULTI_SOURCE_SEED="${RUN_MONEYFLOW_MULTI_SOURCE_SEED:-0}"
export RUN_SYNC_UNITS="${RUN_SYNC_UNITS:-1}"
export PIP_INSTALL_TARGET="${PIP_INSTALL_TARGET:-.}"
ONLY_MODE=0
export QTF_ONLY_MODE="${QTF_ONLY_MODE:-0}"
MAINTENANCE_MIGRATION_MODE=0
REALTIME_OVERRIDE=""

if [[ $# -gt 0 && "${1}" != -* ]]; then
  BRANCH="$1"
  shift
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --branch)
      shift
      [[ $# -gt 0 ]] || { echo "缺少 --branch 参数值"; exit 1; }
      BRANCH="$1"
      ;;
    --platform-only)
      export DEPLOY_FOUNDATION=0
      export DEPLOY_OPS=0
      export DEPLOY_PLATFORM=1
      export DEPLOY_QTF=0
      ONLY_MODE=1
      ;;
    --ops-only)
      export DEPLOY_FOUNDATION=0
      export DEPLOY_OPS=1
      export DEPLOY_PLATFORM=0
      export DEPLOY_QTF=0
      ONLY_MODE=1
      ;;
    --foundation-only)
      export DEPLOY_FOUNDATION=1
      export DEPLOY_OPS=0
      export DEPLOY_PLATFORM=0
      export DEPLOY_QTF=0
      ONLY_MODE=1
      ;;
    --qtf-only)
      export DEPLOY_FOUNDATION=0
      export DEPLOY_OPS=0
      export DEPLOY_PLATFORM=0
      export DEPLOY_REALTIME=0
      export DEPLOY_QTF=1
      export QTF_ONLY_MODE=1
      export RUN_FRONTEND_BUILD=0
      export RUN_WEALTH_BUILD=0
      export RUN_DEFAULT_SINGLE_SOURCE_SEED=0
      export RUN_MONEYFLOW_MULTI_SOURCE_SEED=0
      ONLY_MODE=1
      ;;
    --skip-build)
      export RUN_FRONTEND_BUILD=0
      export RUN_WEALTH_BUILD=0
      ;;
    --skip-wealth-build)
      export RUN_WEALTH_BUILD=0
      ;;
    --with-realtime)
      REALTIME_OVERRIDE=1
      ;;
    --skip-realtime)
      REALTIME_OVERRIDE=0
      ;;
    --seed-default-source)
      export RUN_DEFAULT_SINGLE_SOURCE_SEED=1
      ;;
    --skip-seed-default-source)
      export RUN_DEFAULT_SINGLE_SOURCE_SEED=0
      ;;
    --seed-source)
      shift
      [[ $# -gt 0 ]] || { echo "缺少 --seed-source 参数值"; exit 1; }
      export DEFAULT_SINGLE_SOURCE_SEED_KEY="$1"
      ;;
    --seed-moneyflow-multi-source)
      export RUN_MONEYFLOW_MULTI_SOURCE_SEED=1
      ;;
    --skip-seed-moneyflow-multi-source)
      export RUN_MONEYFLOW_MULTI_SOURCE_SEED=0
      ;;
    --sync-units)
      export RUN_SYNC_UNITS=1
      ;;
    --skip-sync-units)
      export RUN_SYNC_UNITS=0
      ;;
    --with-dev-deps)
      export PIP_INSTALL_TARGET=".[dev]"
      ;;
    --pip-install-target)
      shift
      [[ $# -gt 0 ]] || { echo "缺少 --pip-install-target 参数值"; exit 1; }
      export PIP_INSTALL_TARGET="$1"
      ;;
    --indicator-version)
      shift
      [[ $# -gt 0 && -n "$1" && "$1" != -* ]] || { echo "缺少 --indicator-version 版本号"; exit 1; }
      export INDICATOR_VERSION="$1"
      ;;
    --skip-migration)
      export RUN_DB_MIGRATION=0
      ;;
    --maintenance-migration)
      MAINTENANCE_MIGRATION_MODE=1
      ;;
    --full)
      export DEPLOY_FOUNDATION=1
      export DEPLOY_OPS=1
      export DEPLOY_PLATFORM=1
      export DEPLOY_REALTIME=1
      export DEPLOY_QTF=1
      export QTF_ONLY_MODE=0
      ONLY_MODE=0
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "未知参数: $1"
      usage
      exit 1
      ;;
  esac
  shift
done

if [[ "${MAINTENANCE_MIGRATION_MODE}" == "1" && "${QTF_ONLY_MODE}" == "1" ]]; then
  echo "--maintenance-migration 不能与 --qtf-only 同时使用"
  exit 1
fi

if [[ "${MAINTENANCE_MIGRATION_MODE}" == "1" ]]; then
  # 该模式只收敛部署脚本的动作边界，不负责暂停 schedule 或停止服务。
  # 调用方必须先完成维护窗口预检和停服；这里确保迁移完成前不会被脚本意外拉起。
  export DEPLOY_FOUNDATION=0
  export DEPLOY_OPS=0
  export DEPLOY_PLATFORM=0
  export DEPLOY_REALTIME=0
  export DEPLOY_QTF=0
  export QTF_ONLY_MODE=0
  export MAINTENANCE_MIGRATION_MODE=1
  export RUN_DB_MIGRATION=1
  export RUN_FRONTEND_BUILD=0
  export RUN_WEALTH_BUILD=0
  export RUN_DEFAULT_SINGLE_SOURCE_SEED=0
  export RUN_MONEYFLOW_MULTI_SOURCE_SEED=0
  export RUN_SYNC_UNITS=0
  ONLY_MODE=1
elif [[ "${QTF_ONLY_MODE}" == "1" ]]; then
  export DEPLOY_FOUNDATION=0
  export DEPLOY_OPS=0
  export DEPLOY_PLATFORM=0
  export DEPLOY_REALTIME=0
  export DEPLOY_QTF=1
  export RUN_DB_MIGRATION=1
  export RUN_FRONTEND_BUILD=0
  export RUN_WEALTH_BUILD=0
  export RUN_DEFAULT_SINGLE_SOURCE_SEED=0
  export RUN_MONEYFLOW_MULTI_SOURCE_SEED=0
  export RUN_SYNC_UNITS=1
elif [[ -n "${REALTIME_OVERRIDE}" ]]; then
  export DEPLOY_REALTIME="${REALTIME_OVERRIDE}"
elif [[ "${ONLY_MODE}" == "1" ]]; then
  export DEPLOY_REALTIME=0
fi

# 兼容旧变量：RESTART_SCHEDULER=0 等价于 DEPLOY_OPS=0
if [[ -n "${RESTART_SCHEDULER:-}" && "${RESTART_SCHEDULER}" == "0" && -z "${DEPLOY_OPS+x}" ]]; then
  export DEPLOY_OPS=0
fi

if [[ ! -x "${LAYERED_SCRIPT}" ]]; then
  echo "缺少可执行脚本: ${LAYERED_SCRIPT}"
  echo "请执行: chmod +x scripts/deploy-layered-systemd.sh"
  exit 1
fi

exec "${LAYERED_SCRIPT}" "${BRANCH}"
