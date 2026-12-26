#!/usr/bin/env bash
# Backward-compatible thin wrapper invoking the cross-platform Python Sidecar builder.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

exec "$PYTHON_BIN" "$ROOT_DIR/scripts/build_sidecar.py" "$@"
