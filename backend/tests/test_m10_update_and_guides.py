"""Offline M10 regression tests: version sync, update checker, external URL allowlist, and API key guides."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.services.db import reset_db_init_cache  # noqa: E402
from app.services.update_checker import (  # noqa: E402
    UpdateChecker,
    get_update_checker,
    is_newer_version,
    parse_semver,
    validate_external_url,
)
from app.version import APP_VERSION  # noqa: E402


class M10UpdateAndGuidesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")
        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m10_test_"))
        os.environ["CRITIREAD_DATA_DIR"] = str(self.tmpdir / "data")
        reset_db_init_cache()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        reset_db_init_cache()
        if self._old_data_dir is None:
            os.environ.pop("CRITIREAD_DATA_DIR", None)
        else:
            os.environ["CRITIREAD_DATA_DIR"] = self._old_data_dir
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_version_lockstep_across_workspace_and_health(self) -> None:
        root_pkg = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        fe_pkg = json.loads((PROJECT_ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
        tauri_conf = json.loads(
            (PROJECT_ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
        )
        cargo_toml = (PROJECT_ROOT / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
        m_cargo = re.search(r'(?m)^version\s*=\s*"([^"]+)"', cargo_toml)
        self.assertIsNotNone(m_cargo)
        cargo_ver = m_cargo.group(1)  # type: ignore[union-attr]

        fe_sys = (PROJECT_ROOT / "frontend" / "src" / "types" / "system.ts").read_text(
            encoding="utf-8"
        )
        m_fe_sys = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', fe_sys)
        self.assertIsNotNone(m_fe_sys)
        fe_sys_ver = m_fe_sys.group(1)  # type: ignore[union-attr]

        self.assertEqual(root_pkg["version"], APP_VERSION)
        self.assertEqual(fe_pkg["version"], APP_VERSION)
        self.assertEqual(tauri_conf["version"], APP_VERSION)
        self.assertEqual(cargo_ver, APP_VERSION)
        self.assertEqual(fe_sys_ver, APP_VERSION)

        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "critiread-backend")
        self.assertEqual(body["version"], APP_VERSION)

    def test_02_semver_and_update_checker_with_mock_transport(self) -> None:
        self.assertEqual(parse_semver("v0.1.10"), (0, 1, 10, 1))
        self.assertEqual(parse_semver("0.1.3-beta.1"), (0, 1, 3, 0))
        self.assertTrue(is_newer_version("v0.1.10", "0.1.3"))
        self.assertTrue(is_newer_version("0.2.0", "0.1.3"))
        self.assertTrue(is_newer_version("0.1.3", "0.1.3-beta.1"))
        self.assertFalse(is_newer_version("v0.1.3", "0.1.3"))
        self.assertFalse(is_newer_version("v0.1.2", "0.1.3"))

        # Newer release with both macOS DMG and Windows NSIS installer
        def handler_newer(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "tag_name": "v0.1.10",
                    "name": "CritiRead v0.1.10 (macOS & Windows)",
                    "html_url": "https://github.com/qingchuannaitang/CritiRead/releases/tag/v0.1.10",
                    "body": "### Highlights\n- New features",
                    "published_at": "2026-12-30T10:00:00Z",
                    "draft": False,
                    "prerelease": False,
                    "assets": [
                        {
                            "name": "CritiRead_0.1.10_aarch64.dmg",
                            "browser_download_url": "https://github.com/qingchuannaitang/CritiRead/releases/download/v0.1.10/CritiRead_0.1.10_aarch64.dmg",
                            "size": 120 * 1024 * 1024,
                        },
                        {
                            "name": "CritiRead_0.1.10_x64-setup.exe",
                            "browser_download_url": "https://github.com/qingchuannaitang/CritiRead/releases/download/v0.1.10/CritiRead_0.1.10_x64-setup.exe",
                            "size": 115 * 1024 * 1024,
                        },
                    ],
                },
            )

        checker = UpdateChecker(transport=httpx.MockTransport(handler_newer))
        app.dependency_overrides[get_update_checker] = lambda: checker
        res = self.client.get("/api/system/update-check?force=true")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertTrue(payload["checked"])
        self.assertTrue(payload["has_update"])
        self.assertEqual(payload["latest_version"], "0.1.10")
        self.assertEqual(payload["macos_asset"]["name"], "CritiRead_0.1.10_aarch64.dmg")
        self.assertEqual(payload["windows_asset"]["name"], "CritiRead_0.1.10_x64-setup.exe")

        # Prerelease or same version -> has_update=False
        def handler_prerelease(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "tag_name": "v9.9.9-rc1",
                    "name": "RC",
                    "html_url": "https://github.com/qingchuannaitang/CritiRead/releases/tag/v9.9.9-rc1",
                    "draft": False,
                    "prerelease": True,
                    "assets": [],
                },
            )

        checker_pre = UpdateChecker(transport=httpx.MockTransport(handler_prerelease))
        res_pre = asyncio.run(checker_pre.check_for_update(force=True, current_version="0.1.3"))
        self.assertTrue(res_pre.checked)
        self.assertFalse(res_pre.has_update)

        # Offline / network failure degrades gracefully to HTTP 200 with checked=False
        def handler_offline(_req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("offline")

        checker_off = UpdateChecker(transport=httpx.MockTransport(handler_offline))
        app.dependency_overrides[get_update_checker] = lambda: checker_off
        res_off = self.client.get("/api/system/update-check?force=true")
        self.assertEqual(res_off.status_code, 200)
        off_payload = res_off.json()
        self.assertFalse(off_payload["checked"])
        self.assertFalse(off_payload["has_update"])
        self.assertTrue(bool(off_payload["error"]))

    def test_03_open_external_url_allowlist_security(self) -> None:
        allowed_urls = [
            "https://github.com/qingchuannaitang/CritiRead/releases/tag/v0.1.3",
            "https://platform.deepseek.com/api_keys",
            "https://mineru.net/apiManage",
            "https://aistudio.baidu.com/paddleocr/task",
        ]
        for u in allowed_urls:
            self.assertEqual(validate_external_url(u), u)

        with patch("app.services.update_checker.subprocess.Popen") as mock_popen:
            if sys.platform == "win32":
                with patch("app.services.update_checker.os.startfile") as mock_start:
                    r = self.client.post(
                        "/api/system/open-url",
                        json={"url": "https://platform.deepseek.com/api_keys"},
                    )
                    self.assertEqual(r.status_code, 200)
                    mock_start.assert_called_once()
            else:
                r = self.client.post(
                    "/api/system/open-url",
                    json={"url": "https://platform.deepseek.com/api_keys"},
                )
                self.assertEqual(r.status_code, 200)
                mock_popen.assert_called_once()

        blocked_urls = [
            "http://platform.deepseek.com/api_keys",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "https://evil.example.com/phish",
        ]
        for bad in blocked_urls:
            r = self.client.post("/api/system/open-url", json={"url": bad})
            self.assertEqual(r.status_code, 403, f"Expected 403 for {bad}")

    def test_04_frontend_presets_deepseek_flash_and_onboarding_links(self) -> None:
        provider_presets = (
            PROJECT_ROOT / "frontend" / "src" / "lib" / "providerPresets.ts"
        ).read_text(encoding="utf-8")
        self.assertIn('key: "deepseek"', provider_presets)
        self.assertIn('model: "deepseek-flash"', provider_presets)
        self.assertNotIn('model: "deepseek-chat"', provider_presets)
        self.assertIn("https://platform.deepseek.com/api_keys", provider_presets)

        ocr_presets = (
            PROJECT_ROOT / "frontend" / "src" / "lib" / "ocrPresets.ts"
        ).read_text(encoding="utf-8")
        self.assertIn("https://mineru.net/apiManage", ocr_presets)
        self.assertIn("https://aistudio.baidu.com/paddleocr/task", ocr_presets)


if __name__ == "__main__":
    unittest.main()
