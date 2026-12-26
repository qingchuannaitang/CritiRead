"""Standalone FastAPI Sidecar entrypoint for CritiRead Tauri v2 desktop builds."""

from __future__ import annotations

import argparse
import multiprocessing
import os
from pathlib import Path
import sys


def _configure_sys_path() -> None:
    if getattr(sys, "frozen", False):
        base_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base_dir = Path(__file__).resolve().parent
    base_str = str(base_dir)
    if base_str not in sys.path:
        sys.path.insert(0, base_str)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="CritiRead local FastAPI backend Sidecar server"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host address (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Bind TCP port (default: 8000)",
    )
    parser.add_argument(
        "--data-dir",
        default="",
        help="Override CRITIREAD_DATA_DIR for SQLite, papers, and settings storage",
    )
    parser.add_argument(
        "--log-level",
        default="info",
        choices=["critical", "error", "warning", "info", "debug"],
        help="Uvicorn log level (default: info)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    _configure_sys_path()
    args = parse_args(argv)

    if args.data_dir and args.data_dir.strip():
        resolved_data = Path(args.data_dir).expanduser().resolve()
        resolved_data.mkdir(parents=True, exist_ok=True)
        os.environ["CRITIREAD_DATA_DIR"] = str(resolved_data)

    # Import app AFTER CRITIREAD_DATA_DIR is configured; pass object directly for PyInstaller safety
    import uvicorn
    from app.main import app

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=args.log_level,
        reload=False,
        workers=1,
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
