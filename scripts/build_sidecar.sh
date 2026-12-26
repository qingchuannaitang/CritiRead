#!/usr/bin/env bash
# Package CritiRead Python FastAPI backend into a standalone Tauri v2 Sidecar binary
set -euo pipefail

export PATH="$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
VENV_PYTHON="$BACKEND_DIR/.venv/bin/python"
VENV_PIP="$BACKEND_DIR/.venv/bin/pip"
BINARIES_DIR="$ROOT_DIR/src-tauri/binaries"
BUILD_DIR="$BACKEND_DIR/build"

if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "[CritiRead] 未找到后端虚拟环境：$VENV_PYTHON"
  exit 1
fi

if ! "$VENV_PYTHON" -m PyInstaller --version >/dev/null 2>&1; then
  echo "[CritiRead] 正在 backend/.venv 安装 PyInstaller..."
  "$VENV_PIP" install -r "$BACKEND_DIR/requirements-build.txt"
fi

# Detect Rust target triple (e.g. aarch64-apple-darwin or x86_64-apple-darwin)
TARGET_TRIPLE=""
if command -v rustc >/dev/null 2>&1; then
  TARGET_TRIPLE="$(rustc -vV | awk '/^host:/ {print $2}')"
fi
if [[ -z "$TARGET_TRIPLE" ]]; then
  OS_NAME="$(uname -s)"
  ARCH_NAME="$(uname -m)"
  if [[ "$OS_NAME" == "Darwin" ]]; then
    if [[ "$ARCH_NAME" == "arm64" ]]; then
      TARGET_TRIPLE="aarch64-apple-darwin"
    else
      TARGET_TRIPLE="x86_64-apple-darwin"
    fi
  elif [[ "$OS_NAME" == "Linux" ]]; then
    if [[ "$ARCH_NAME" == "aarch64" ]]; then
      TARGET_TRIPLE="aarch64-unknown-linux-gnu"
    else
      TARGET_TRIPLE="x86_64-unknown-linux-gnu"
    fi
  else
    echo "[CritiRead] 无法自动识别目标平台，请先安装 rustc"
    exit 1
  fi
fi

OUTPUT_NAME="critiread-backend-${TARGET_TRIPLE}"
OUTPUT_BIN="$BINARIES_DIR/$OUTPUT_NAME"

mkdir -p "$BINARIES_DIR" "$BUILD_DIR"

echo "============================================================"
echo "  Building CritiRead Sidecar: $OUTPUT_NAME"
echo "============================================================"

"$VENV_PYTHON" -m PyInstaller \
  --noconfirm \
  --clean \
  --onefile \
  --name "$OUTPUT_NAME" \
  --distpath "$BINARIES_DIR" \
  --workpath "$BUILD_DIR/pyinstaller-work" \
  --specpath "$BUILD_DIR" \
  --paths "$BACKEND_DIR" \
  --collect-all pymupdf \
  --collect-data certifi \
  --collect-submodules uvicorn \
  --collect-submodules fastapi \
  --collect-submodules starlette \
  --collect-submodules httpx \
  --collect-submodules httpcore \
  --collect-submodules anyio \
  --collect-submodules python_multipart \
  --collect-submodules multipart \
  --hidden-import sqlite3 \
  --hidden-import _sqlite3 \
  "$BACKEND_DIR/sidecar_entry.py"

chmod +x "$OUTPUT_BIN"
echo "[CritiRead] Sidecar binary generated: $OUTPUT_BIN"

# Isolated smoke test on an ephemeral port (never touches real backend/data or ~/Documents/CritiRead)
SMOKE_TMP="$(mktemp -d /tmp/critiread_sidecar_smoke.XXXXXX)"
SMOKE_HOME="$SMOKE_TMP/home"
SMOKE_DATA="$SMOKE_TMP/data"
mkdir -p "$SMOKE_HOME" "$SMOKE_DATA"

SMOKE_PORT="$("$VENV_PYTHON" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
SMOKE_PID=""

cleanup_smoke() {
  if [[ -n "$SMOKE_PID" ]] && kill -0 "$SMOKE_PID" 2>/dev/null; then
    kill -TERM "$SMOKE_PID" 2>/dev/null || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      if ! kill -0 "$SMOKE_PID" 2>/dev/null; then
        break
      fi
      sleep 0.2
    done
    if kill -0 "$SMOKE_PID" 2>/dev/null; then
      kill -KILL "$SMOKE_PID" 2>/dev/null || true
    fi
    wait "$SMOKE_PID" 2>/dev/null || true
  fi
  rm -rf "$SMOKE_TMP"
}
trap cleanup_smoke EXIT

echo "[CritiRead] Running Sidecar smoke test on 127.0.0.1:${SMOKE_PORT}..."
HOME="$SMOKE_HOME" "$OUTPUT_BIN" --host 127.0.0.1 --port "$SMOKE_PORT" --data-dir "$SMOKE_DATA" --log-level warning >/dev/null 2>&1 &
SMOKE_PID=$!

READY=0
for _ in $(seq 1 160); do
  if ! kill -0 "$SMOKE_PID" 2>/dev/null; then
    echo "[CritiRead] ERROR: Sidecar exited prematurely during smoke test!"
    exit 1
  fi
  HEALTH_OUT="$(curl -sS --noproxy '*' --max-time 1 "http://127.0.0.1:${SMOKE_PORT}/api/health" 2>/dev/null || true)"
  if [[ "$HEALTH_OUT" == *'"status":"ok"'* && "$HEALTH_OUT" == *'"critiread-backend"'* ]]; then
    READY=1
    echo "[CritiRead] Smoke test PASSED: $HEALTH_OUT"
    break
  fi
  sleep 0.25
done

if [[ "$READY" -ne 1 ]]; then
  echo "[CritiRead] ERROR: Sidecar health check timed out!"
  exit 1
fi
