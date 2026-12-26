"""Offline Milestone 8 unit tests: Windows folder picker, Explorer reveal, and build_sidecar.py."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services import markdown_exporter  # noqa: E402
from app.services.db import reset_db_init_cache  # noqa: E402


def _load_build_sidecar_module():
    script_path = PROJECT_ROOT / "scripts" / "build_sidecar.py"
    spec = importlib.util.spec_from_file_location("critiread_build_sidecar", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class M8WindowsCrossPlatformTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_home = os.environ.get("HOME")
        self._old_userprofile = os.environ.get("USERPROFILE")
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")

        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m8_test_"))
        self.fake_home = self.tmpdir / "home"
        self.fake_data = self.tmpdir / "data"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self.fake_data.mkdir(parents=True, exist_ok=True)

        os.environ["HOME"] = str(self.fake_home)
        os.environ["USERPROFILE"] = str(self.fake_home)
        os.environ["CRITIREAD_DATA_DIR"] = str(self.fake_data)
        reset_db_init_cache()

    def tearDown(self) -> None:
        reset_db_init_cache()
        for k, v in (
            ("HOME", self._old_home),
            ("USERPROFILE", self._old_userprofile),
            ("CRITIREAD_DATA_DIR", self._old_data_dir),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_windows_powershell_folder_picker_ok_and_cancel(self) -> None:
        vault = self.tmpdir / "中文Obsidian库"
        (vault / ".obsidian").mkdir(parents=True, exist_ok=True)

        ok_proc = subprocess.CompletedProcess(
            args=["powershell"], returncode=0, stdout=f"{vault}\n", stderr=""
        )
        with mock.patch.object(markdown_exporter.sys, "platform", "win32"), mock.patch.object(
            markdown_exporter, "_run_powershell_folder_picker", return_value=ok_proc
        ) as m_ps:
            res = markdown_exporter.pick_folder_native("请选择仓库")
            self.assertTrue(res.supported)
            self.assertFalse(res.cancelled)
            self.assertEqual(res.path, str(vault.resolve()))
            self.assertTrue(res.is_valid_obsidian_vault)
            m_ps.assert_called_once()

        cancel_proc = subprocess.CompletedProcess(
            args=["powershell"], returncode=0, stdout="", stderr=""
        )
        with mock.patch.object(markdown_exporter.sys, "platform", "win32"), mock.patch.object(
            markdown_exporter, "_run_powershell_folder_picker", return_value=cancel_proc
        ):
            res_cancel = markdown_exporter.pick_folder_native("请选择仓库")
            self.assertTrue(res_cancel.supported)
            self.assertTrue(res_cancel.cancelled)
            self.assertIsNone(res_cancel.path)

    def test_02_windows_explorer_open_dir_and_reveal_file(self) -> None:
        settings = markdown_exporter.get_export_settings()
        notes_dir = Path(settings.effective_notes_dir)
        notes_dir.mkdir(parents=True, exist_ok=True)
        sample_note = notes_dir / "2026-12-26 - 测试笔记.md"
        sample_note.write_text("# 测试\n", encoding="utf-8")

        captured_cmds = []

        def fake_popen(cmd, *args, **kwargs):
            captured_cmds.append(cmd)
            return mock.MagicMock()

        with mock.patch.object(markdown_exporter.sys, "platform", "win32"), mock.patch.object(
            markdown_exporter.subprocess, "Popen", side_effect=fake_popen
        ):
            r_dir = markdown_exporter.open_in_file_manager(None)
            self.assertTrue(r_dir.ok)
            self.assertFalse(r_dir.revealed_file)
            self.assertEqual(captured_cmds[-1], ["explorer", str(notes_dir.resolve())])

            r_file = markdown_exporter.open_in_file_manager(str(sample_note))
            self.assertTrue(r_file.ok)
            self.assertTrue(r_file.revealed_file)
            self.assertEqual(
                captured_cmds[-1], ["explorer", f"/select,{sample_note.resolve()}"]
            )

    def test_03_build_sidecar_py_cross_platform_helpers(self) -> None:
        mod = _load_build_sidecar_module()

        self.assertEqual(
            mod.sidecar_binary_name("aarch64-apple-darwin"),
            "critiread-backend-aarch64-apple-darwin",
        )
        self.assertEqual(
            mod.sidecar_binary_name("x86_64-pc-windows-msvc"),
            "critiread-backend-x86_64-pc-windows-msvc.exe",
        )

        win_rustc = subprocess.CompletedProcess(
            args=["rustc", "-vV"],
            returncode=0,
            stdout="rustc 1.95.0\nhost: x86_64-pc-windows-msvc\nrelease: 1.95.0\n",
            stderr="",
        )
        with mock.patch.object(mod.subprocess, "run", return_value=win_rustc):
            self.assertEqual(mod.detect_target_triple(), "x86_64-pc-windows-msvc")

        cmd = mod.build_pyinstaller_command(
            python_exe=Path("python"),
            target_triple="x86_64-pc-windows-msvc",
        )
        self.assertIn("--onefile", cmd)
        self.assertIn("critiread-backend-x86_64-pc-windows-msvc", cmd)
        self.assertIn("pymupdf", cmd)
        self.assertIn("certifi", cmd)
        self.assertIn("python_multipart", cmd)


if __name__ == "__main__":
    unittest.main()
