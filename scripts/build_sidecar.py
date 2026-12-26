#!/usr/bin/env python3
"""Cross-platform PyInstaller Sidecar builder for CritiRead (macOS / Windows / Linux).

Outputs the standalone FastAPI backend executable to:
  src-tauri/binaries/critiread-backend-<target-triple>[.exe]
and runs an isolated ephemeral-port /api/health smoke test before returning.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import List, Optional

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
BINARIES_DIR = ROOT_DIR / "src-tauri" / "binaries"
BUILD_DIR = BACKEND_DIR / "build"

CREATE_NO_WINDOW = 0x08000000


def detect_target_triple(rustc_bin: str = "rustc") -> str:
    """Detect Rust host target triple via `rustc -vV`, with OS/arch fallback."""
    env = os.environ.copy()
    cargo_bin = str(Path.home() / ".cargo" / "bin")
    if cargo_bin not in env.get("PATH", ""):
        env["PATH"] = f"{cargo_bin}{os.pathsep}{env.get('PATH', '')}"

    try:
        proc = subprocess.run(
            [rustc_bin, "-vV"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if line.startswith("host:"):
                    triple = line.split(":", 1)[1].strip()
                    if triple:
                        return triple
    except OSError:
        pass

    sys_name = platform.system().lower()
    machine = platform.machine().lower()

    if sys_name == "darwin":
        return "aarch64-apple-darwin" if machine in ("arm64", "aarch64") else "x86_64-apple-darwin"
    if sys_name == "windows":
        return "aarch64-pc-windows-msvc" if machine in ("arm64", "aarch64") else "x86_64-pc-windows-msvc"
    if sys_name == "linux":
        return "aarch64-unknown-linux-gnu" if machine in ("arm64", "aarch64") else "x86_64-unknown-linux-gnu"

    raise RuntimeError(f"Unsupported host platform for target triple detection: {sys_name}/{machine}")


def sidecar_binary_name(target_triple: str) -> str:
    """Return expected Tauri externalBin filename for a given Rust target triple."""
    base = f"critiread-backend-{target_triple}"
    if "windows" in target_triple.lower():
        return f"{base}.exe"
    return base


def resolve_python_executable(explicit_python: Optional[str] = None) -> Path:
    """Prefer workspace backend/.venv Python; fall back to current interpreter (e.g. CI)."""
    if explicit_python:
        p = Path(explicit_python).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Specified Python executable not found: {p}")
        return p

    if os.name == "nt":
        venv_candidate = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    else:
        venv_candidate = BACKEND_DIR / ".venv" / "bin" / "python"

    if venv_candidate.is_file():
        return venv_candidate
    return Path(sys.executable).resolve()


def ensure_pyinstaller(python_exe: Path) -> None:
    """Ensure PyInstaller is installed in the target Python environment."""
    check = subprocess.run(
        [str(python_exe), "-m", "PyInstaller", "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check.returncode == 0:
        return

    req_build = BACKEND_DIR / "requirements-build.txt"
    print(f"[CritiRead] Installing PyInstaller from {req_build}...")
    subprocess.run(
        [str(python_exe), "-m", "pip", "install", "-r", str(req_build)],
        check=True,
    )


def build_pyinstaller_command(
    python_exe: Path,
    target_triple: str,
    dist_dir: Path = BINARIES_DIR,
    work_dir: Path = BUILD_DIR / "pyinstaller-work",
    spec_dir: Path = BUILD_DIR,
) -> List[str]:
    """Assemble deterministic cross-platform PyInstaller --onefile CLI arguments."""
    output_base = f"critiread-backend-{target_triple}"
    return [
        str(python_exe),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        output_base,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--paths",
        str(BACKEND_DIR),
        "--collect-all",
        "pymupdf",
        "--collect-data",
        "certifi",
        "--collect-submodules",
        "uvicorn",
        "--collect-submodules",
        "fastapi",
        "--collect-submodules",
        "starlette",
        "--collect-submodules",
        "httpx",
        "--collect-submodules",
        "httpcore",
        "--collect-submodules",
        "anyio",
        "--collect-submodules",
        "python_multipart",
        "--collect-submodules",
        "multipart",
        "--hidden-import",
        "sqlite3",
        "--hidden-import",
        "_sqlite3",
        str(BACKEND_DIR / "sidecar_entry.py"),
    ]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _terminate_process_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
            check=False,
        )
        try:
            proc.terminate()
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except OSError:
            try:
                proc.terminate()
            except OSError:
                pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def run_smoke_test(binary_path: Path, timeout_seconds: float = 60.0) -> None:
    """Start built Sidecar in an isolated temp dir on an ephemeral port and check /api/health."""
    port = _find_free_port()
    health_url = f"http://127.0.0.1:{port}/api/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    with tempfile.TemporaryDirectory(prefix="critiread_sidecar_smoke_") as tmp:
        tmp_path = Path(tmp)
        smoke_home = tmp_path / "home"
        smoke_data = tmp_path / "data"
        smoke_home.mkdir(parents=True, exist_ok=True)
        smoke_data.mkdir(parents=True, exist_ok=True)

        env = os.environ.copy()
        env["HOME"] = str(smoke_home)
        env["USERPROFILE"] = str(smoke_home)
        env["CRITIREAD_DATA_DIR"] = str(smoke_data)

        popen_kwargs: dict = {
            "env": env,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = CREATE_NO_WINDOW
        else:
            popen_kwargs["start_new_session"] = True

        print(f"[CritiRead] Running Sidecar smoke test on 127.0.0.1:{port}...")
        t0 = time.monotonic()
        proc = subprocess.Popen(
            [
                str(binary_path),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--data-dir",
                str(smoke_data),
                "--log-level",
                "warning",
            ],
            **popen_kwargs,
        )

        healthy = False
        last_err: Optional[str] = None
        try:
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    out, _ = proc.communicate(timeout=3)
                    raise RuntimeError(
                        f"Sidecar exited prematurely (rc={proc.returncode}): {out[:1000]}"
                    )
                try:
                    with opener.open(health_url, timeout=1.5) as resp:
                        if resp.status == 200:
                            body = resp.read().decode("utf-8", errors="replace")
                            parsed = json.loads(body)
                            if (
                                parsed.get("status") == "ok"
                                and parsed.get("service") == "critiread-backend"
                            ):
                                elapsed = time.monotonic() - t0
                                print(f"[CritiRead] Smoke test PASSED in {elapsed:.2f}s: {body}")
                                healthy = True
                                break
                            last_err = f"Unexpected payload: {body}"
                except Exception as exc:
                    last_err = str(exc)
                time.sleep(0.25)

            if not healthy:
                raise RuntimeError(
                    f"Sidecar health check timed out after {timeout_seconds:.0f}s ({health_url}): {last_err}"
                )

            if not (smoke_data / "critiread.db").is_file():
                raise RuntimeError("Isolated temp data dir did not initialize critiread.db")
        finally:
            _terminate_process_tree(proc)
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except OSError:
                    pass


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build CritiRead standalone Sidecar binary")
    parser.add_argument("--python", default="", help="Override Python executable for PyInstaller")
    parser.add_argument("--target", default="", help="Override Rust target triple")
    parser.add_argument("--skip-smoke", action="store_true", help="Skip /api/health smoke test")
    parser.add_argument(
        "--smoke-timeout",
        type=float,
        default=60.0,
        help="Smoke test cold-start timeout in seconds (default: 60)",
    )
    args = parser.parse_args(argv)

    target_triple = args.target.strip() or detect_target_triple()
    python_exe = resolve_python_executable(args.python.strip() or None)
    output_filename = sidecar_binary_name(target_triple)
    output_bin = BINARIES_DIR / output_filename

    BINARIES_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)

    ensure_pyinstaller(python_exe)

    print("============================================================")
    print(f"  Building CritiRead Sidecar: {output_filename}")
    print(f"  Python: {python_exe}")
    print("============================================================")

    cmd = build_pyinstaller_command(python_exe=python_exe, target_triple=target_triple)
    subprocess.run(cmd, cwd=str(ROOT_DIR), check=True)

    if not output_bin.is_file():
        raise FileNotFoundError(f"Expected Sidecar binary not found after build: {output_bin}")

    if os.name != "nt":
        try:
            os.chmod(output_bin, 0o755)
        except OSError:
            pass

    size_mb = output_bin.stat().st_size / (1024 * 1024)
    print(f"[CritiRead] Sidecar binary generated: {output_bin} ({size_mb:.1f} MB)")

    if not args.skip_smoke:
        run_smoke_test(output_bin, timeout_seconds=args.smoke_timeout)

    return 0


if __name__ == "__main__":
    sys.exit(main())
