#!/usr/bin/env python3
"""Cross-platform PyInstaller --onedir Sidecar builder for CritiRead (macOS / Windows / Linux).

Builds an unpacked PyInstaller --onedir runtime (zero decompression overhead on daily launch!),
runs an isolated ephemeral-port /api/health smoke test, and packs the directory into an
uncompressed POSIX tar archive at:
  src-tauri/resources/sidecar-runtime.tar
which the Rust Tauri shell extracts ONCE per version into app_data_dir/sidecar-runtime/.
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
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import List, Optional

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
BUILD_DIR = BACKEND_DIR / "build"
ONEDIR_DIST_DIR = BUILD_DIR / "onedir-dist"
RESOURCES_DIR = ROOT_DIR / "src-tauri" / "resources"
OUTPUT_TAR_PATH = RESOURCES_DIR / "sidecar-runtime.tar"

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
    """Return executable filename inside the --onedir runtime folder."""
    if "windows" in target_triple.lower():
        return "critiread-backend.exe"
    return "critiread-backend"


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
    target_triple: str = "",
    dist_dir: Path = ONEDIR_DIST_DIR,
    work_dir: Path = BUILD_DIR / "pyinstaller-work",
    spec_dir: Path = BUILD_DIR,
) -> List[str]:
    """Assemble deterministic cross-platform PyInstaller --onedir CLI arguments."""
    _ = target_triple  # kept for call-site compatibility
    return [
        str(python_exe),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "critiread-backend",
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


def pack_onedir_tar(onedir_root: Path, output_tar: Path) -> Path:
    """Pack --onedir directory contents into an uncompressed POSIX tar preserving symlinks & modes."""
    if not onedir_root.is_dir():
        raise FileNotFoundError(f"PyInstaller --onedir folder not found: {onedir_root}")
    output_tar.parent.mkdir(parents=True, exist_ok=True)
    tmp_tar = output_tar.parent / f".tmp-{os.getpid()}-{output_tar.name}"
    try:
        with tarfile.open(tmp_tar, "w", format=tarfile.PAX_FORMAT) as tf:
            for item in sorted(onedir_root.iterdir(), key=lambda p: p.name):
                tf.add(item, arcname=item.name, recursive=True)
        os.replace(str(tmp_tar), str(output_tar))
    finally:
        if tmp_tar.exists():
            try:
                tmp_tar.unlink()
            except OSError:
                pass
    return output_tar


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


def run_smoke_test(binary_path: Path, timeout_seconds: float = 60.0) -> float:
    """Start built --onedir Sidecar in an isolated temp dir on an ephemeral port and check /api/health."""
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

        print(f"[CritiRead] Running --onedir Sidecar smoke test on 127.0.0.1:{port}...")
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
        elapsed = 0.0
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
                    with opener.open(health_url, timeout=1.0) as resp:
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
                time.sleep(0.1)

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
    return elapsed


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build CritiRead --onedir Sidecar runtime tar")
    parser.add_argument("--python", default="", help="Override Python executable for PyInstaller")
    parser.add_argument("--target", default="", help="Override Rust target triple")
    parser.add_argument("--skip-smoke", action="store_true", help="Skip /api/health smoke test")
    parser.add_argument(
        "--smoke-timeout",
        type=float,
        default=60.0,
        help="Smoke test timeout in seconds (default: 60)",
    )
    args = parser.parse_args(argv)

    target_triple = args.target.strip() or detect_target_triple()
    python_exe = resolve_python_executable(args.python.strip() or None)
    exe_name = sidecar_binary_name(target_triple)
    onedir_root = ONEDIR_DIST_DIR / "critiread-backend"
    output_bin = onedir_root / exe_name

    ONEDIR_DIST_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    RESOURCES_DIR.mkdir(parents=True, exist_ok=True)

    ensure_pyinstaller(python_exe)

    print("============================================================")
    print(f"  Building CritiRead --onedir Sidecar ({target_triple})")
    print(f"  Python: {python_exe}")
    print("============================================================")

    if onedir_root.exists():
        shutil.rmtree(onedir_root, ignore_errors=True)

    cmd = build_pyinstaller_command(python_exe=python_exe, target_triple=target_triple)
    subprocess.run(cmd, cwd=str(ROOT_DIR), check=True)

    if not output_bin.is_file():
        raise FileNotFoundError(f"Expected Sidecar binary not found after build: {output_bin}")

    if os.name != "nt":
        try:
            os.chmod(output_bin, 0o755)
        except OSError:
            pass

    if not args.skip_smoke:
        run_smoke_test(output_bin, timeout_seconds=args.smoke_timeout)

    print(f"[CritiRead] Packing --onedir runtime into {OUTPUT_TAR_PATH}...")
    pack_onedir_tar(onedir_root, OUTPUT_TAR_PATH)
    tar_mb = OUTPUT_TAR_PATH.stat().st_size / (1024 * 1024)
    print(f"[CritiRead] Sidecar runtime archive ready: {OUTPUT_TAR_PATH} ({tar_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
