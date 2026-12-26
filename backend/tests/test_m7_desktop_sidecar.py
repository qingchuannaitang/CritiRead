import importlib
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _snapshot_tree(root: Path) -> list[tuple[str, int]]:
    if not root.exists():
        return []
    snap: list[tuple[str, int]] = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            snap.append((str(p.relative_to(root)), p.stat().st_size))
    return snap


class TestM7DesktopSidecar(unittest.TestCase):
    def setUp(self) -> None:
        self.real_data_dir = BACKEND_DIR / "data"
        self.real_data_before = _snapshot_tree(self.real_data_dir)
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="critiread_m7_test_")
        self.tmp_root = Path(self.tmp_dir.name)
        self.tmp_data = self.tmp_root / "data"
        self.tmp_home = self.tmp_root / "home"
        self.tmp_data.mkdir(parents=True, exist_ok=True)
        self.tmp_home.mkdir(parents=True, exist_ok=True)

        self._orig_env = {
            "CRITIREAD_DATA_DIR": os.environ.get("CRITIREAD_DATA_DIR"),
            "CRITIREAD_EXTRA_ORIGINS": os.environ.get("CRITIREAD_EXTRA_ORIGINS"),
            "HOME": os.environ.get("HOME"),
            "USERPROFILE": os.environ.get("USERPROFILE"),
        }
        os.environ["CRITIREAD_DATA_DIR"] = str(self.tmp_data)
        os.environ["HOME"] = str(self.tmp_home)
        os.environ["USERPROFILE"] = str(self.tmp_home)

    def tearDown(self) -> None:
        for k, v in self._orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp_dir.cleanup()
        self.assertEqual(
            self.real_data_before,
            _snapshot_tree(self.real_data_dir),
            "Real backend/data/ must remain completely untouched",
        )

    def test_01_tauri_cors_origins_and_extra_origins(self) -> None:
        os.environ["CRITIREAD_EXTRA_ORIGINS"] = "https://custom.local:8443, http://127.0.0.1:4173"
        import app.main as main_mod

        importlib.reload(main_mod)
        client = TestClient(main_mod.app)

        expected_origins = [
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "https://custom.local:8443",
            "http://127.0.0.1:4173",
        ]
        for origin in expected_origins:
            resp = client.options(
                "/api/health",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            self.assertEqual(resp.status_code, 200, f"Preflight failed for {origin}")
            self.assertEqual(
                resp.headers.get("access-control-allow-origin"),
                origin,
                f"CORS allow-origin mismatch for {origin}",
            )

        # Clean up extra origins env and reload default app
        os.environ.pop("CRITIREAD_EXTRA_ORIGINS", None)
        importlib.reload(main_mod)

    def test_02_sidecar_entry_ephemeral_port_health_and_clean_exit(self) -> None:
        port = _find_free_port()
        sidecar_script = BACKEND_DIR / "sidecar_entry.py"
        self.assertTrue(sidecar_script.is_file(), "backend/sidecar_entry.py must exist")

        env = os.environ.copy()
        env["HOME"] = str(self.tmp_home)
        env["USERPROFILE"] = str(self.tmp_home)
        env["CRITIREAD_DATA_DIR"] = str(self.tmp_data)

        proc = subprocess.Popen(
            [
                sys.executable,
                str(sidecar_script),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--data-dir",
                str(self.tmp_data),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        health_url = f"http://127.0.0.1:{port}/api/health"
        try:
            deadline = time.time() + 15.0
            last_err = None
            healthy = False
            while time.time() < deadline:
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=2)
                    self.fail(
                        f"sidecar_entry.py exited prematurely ({proc.returncode}): "
                        f"stdout={out.decode(errors='ignore')} stderr={err.decode(errors='ignore')}"
                    )
                try:
                    with httpx.Client(trust_env=False, timeout=1.0) as client:
                        r = client.get(health_url)
                    if r.status_code == 200:
                        payload = r.json()
                        self.assertEqual(payload.get("status"), "ok")
                        self.assertEqual(payload.get("service"), "critiread-backend")
                        healthy = True
                        break
                    last_err = f"HTTP {r.status_code}: {r.text[:120]}"
                except Exception as exc:
                    last_err = exc
                time.sleep(0.2)

            self.assertTrue(healthy, f"Sidecar never became healthy on {health_url}: {last_err}")
            self.assertTrue(
                (self.tmp_data / "critiread.db").is_file(),
                "Isolated temp data dir should contain initialized critiread.db",
            )
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            self.assertIsNotNone(proc.returncode, "Sidecar process must exit cleanly after terminate")


if __name__ == "__main__":
    unittest.main()
