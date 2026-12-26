#!/usr/bin/env bash
# CritiRead 一键启动脚本（macOS / Linux，兼容 macOS /bin/bash 3.2）
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"

UVICORN_BIN="$BACKEND_DIR/.venv/bin/uvicorn"

if [[ ! -x "$UVICORN_BIN" ]]; then
  echo "[CritiRead] 未检测到后端虚拟环境：$UVICORN_BIN"
  echo "请先执行首次初始化："
  echo "  cd backend && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt"
  exit 1
fi

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "[CritiRead] 未检测到前端依赖目录：$FRONTEND_DIR/node_modules"
  echo "请先执行："
  echo "  cd \"$FRONTEND_DIR\" && npm install"
  exit 1
fi

BACKEND_PID=""
FRONTEND_PID=""
CLEANED_UP=0

cleanup() {
  if [[ "$CLEANED_UP" -eq 1 ]]; then
    return
  fi
  CLEANED_UP=1
  echo ""
  echo "[CritiRead] 正在优雅关闭前后端服务..."

  if [[ -n "$FRONTEND_PID" ]] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill -TERM "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill -TERM "$BACKEND_PID" 2>/dev/null || true
  fi

  if [[ -n "$FRONTEND_PID" ]]; then
    wait "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [[ -n "$BACKEND_PID" ]]; then
    wait "$BACKEND_PID" 2>/dev/null || true
  fi

  echo "[CritiRead] 前后端服务已安全关闭。"
}

trap cleanup SIGINT SIGTERM EXIT

echo "============================================================"
echo "  CritiRead 本地科研文献批判性精读工作台启动中..."
echo "============================================================"

(
  cd "$BACKEND_DIR"
  exec "$UVICORN_BIN" app.main:app --reload --host 127.0.0.1 --port "$BACKEND_PORT"
) &
BACKEND_PID=$!

(
  cd "$FRONTEND_DIR"
  exec npm run dev -- --port "$FRONTEND_PORT"
) &
FRONTEND_PID=$!

echo ""
echo "  前端工作台：  http://localhost:${FRONTEND_PORT}"
echo "  后端健康检查：http://localhost:${BACKEND_PORT}/api/health"
echo "  退出方式：    按一次 Ctrl + C 自动同时关闭前后端服务"
echo "============================================================"
echo ""

# Portable wait loop compatible with macOS /bin/bash 3.2 (without `wait -n`)
while true; do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "[CritiRead] 后端进程已退出，正在停止前端服务..."
    break
  fi
  if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    echo "[CritiRead] 前端进程已退出，正在停止后端服务..."
    break
  fi
  sleep 1
done
