"""Offline Milestone 5.5 unit tests: dual-mode artifact storage, auto-created workspace subdirs, Obsidian detection & Finder security boundary."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

import pymupdf
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services.db import reset_db_init_cache  # noqa: E402

REAL_DATA_DIR = BACKEND_ROOT / "data"


def _make_minimal_pdf() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page()
        p1.insert_text((72, 72), "CritiRead M5.5 Storage Test Paper", fontsize=15)
        p1.insert_text((72, 118), "Abstract", fontsize=12)
        p1.insert_text((72, 140), "Testing standalone and Obsidian export storage modes.", fontsize=10)
        return doc.tobytes()


def _snapshot_real_data_dir() -> Dict[str, Any]:
    if not REAL_DATA_DIR.exists():
        return {}
    snap: Dict[str, Any] = {}
    for p in sorted(REAL_DATA_DIR.rglob("*")):
        rel = str(p.relative_to(REAL_DATA_DIR))
        st = p.stat()
        snap[rel] = (p.is_dir(), st.st_size, int(st.st_mtime_ns))
    return snap


class M55StorageAndFinderTest(unittest.TestCase):
    def setUp(self) -> None:
        self._real_snapshot_before = _snapshot_real_data_dir()
        self._old_home = os.environ.get("HOME")
        self._old_userprofile = os.environ.get("USERPROFILE")
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")

        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m55_test_"))
        self.fake_home = self.tmpdir / "fake_home"
        self.fake_data = self.tmpdir / "data"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self.fake_data.mkdir(parents=True, exist_ok=True)

        os.environ["HOME"] = str(self.fake_home)
        os.environ["USERPROFILE"] = str(self.fake_home)
        os.environ["CRITIREAD_DATA_DIR"] = str(self.fake_data)
        reset_db_init_cache()

    def tearDown(self) -> None:
        reset_db_init_cache()
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        if self._old_userprofile is None:
            os.environ.pop("USERPROFILE", None)
        else:
            os.environ["USERPROFILE"] = self._old_userprofile
        if self._old_data_dir is None:
            os.environ.pop("CRITIREAD_DATA_DIR", None)
        else:
            os.environ["CRITIREAD_DATA_DIR"] = self._old_data_dir
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        self.assertEqual(self._real_snapshot_before, _snapshot_real_data_dir())

    def test_01_first_init_creates_default_standalone_workspace_and_subdirs(self) -> None:
        expected_root = (self.fake_home / "Documents" / "CritiRead").resolve()
        self.assertFalse(expected_root.exists())

        with TestClient(app) as client:
            self.assertTrue(expected_root.is_dir())
            for sub in ("notes", "cards", "figures"):
                self.assertTrue((expected_root / sub).is_dir(), f"missing subdir {sub}")

            resp = client.get("/api/settings/export")
            self.assertEqual(resp.status_code, 200, resp.text)
            data = resp.json()
            self.assertEqual(data["storage_mode"], "standalone")
            self.assertEqual(data["standalone_dir"], str(expected_root))
            self.assertEqual(data["default_standalone_dir"], str(expected_root))
            self.assertEqual(data["effective_notes_dir"], str((expected_root / "notes").resolve()))
            self.assertEqual(data["export_dir"], str((expected_root / "notes").resolve()))
            self.assertTrue(data["is_valid"])

    def test_02_standalone_and_obsidian_modes_detection_and_export_save(self) -> None:
        with TestClient(app) as client:
            up = client.post(
                "/api/papers/upload",
                files={"file": ("storage_test.pdf", _make_minimal_pdf(), "application/pdf")},
            )
            self.assertEqual(up.status_code, 200)
            paper_id = up.json()["paper_id"]

            # 1. Default standalone mode saves directly into <fake_home>/Documents/CritiRead/notes
            save_standalone = client.post(
                f"/api/papers/{paper_id}/export-markdown/save",
                json={"markdown": "# Standalone Note\n"},
            )
            self.assertEqual(save_standalone.status_code, 200, save_standalone.text)
            s_json = save_standalone.json()
            self.assertEqual(s_json["storage_mode"], "standalone")
            saved_p1 = Path(s_json["saved_path"])
            self.assertTrue(saved_p1.is_file())
            self.assertEqual(
                saved_p1.parent,
                (self.fake_home / "Documents" / "CritiRead" / "notes").resolve(),
            )

            # 2. Switch to Obsidian mode with a folder WITHOUT .obsidian (non-blocking)
            vault_plain = self.tmpdir / "plain_vault"
            vault_plain.mkdir(parents=True, exist_ok=True)
            put_plain = client.put(
                "/api/settings/export",
                json={
                    "storage_mode": "obsidian",
                    "obsidian_vault_dir": str(vault_plain),
                    "obsidian_subfolder": "CritiRead/2026",
                },
            )
            self.assertEqual(put_plain.status_code, 200, put_plain.text)
            p_data = put_plain.json()
            self.assertEqual(p_data["storage_mode"], "obsidian")
            self.assertFalse(p_data["is_valid_obsidian_vault"])
            self.assertTrue(p_data["is_valid"])
            self.assertEqual(
                p_data["effective_notes_dir"],
                str((vault_plain / "CritiRead" / "2026").resolve()),
            )

            # Saving should recursively create CritiRead/2026 and succeed even without .obsidian
            save_obs_plain = client.post(
                f"/api/papers/{paper_id}/export-markdown/save",
                json={"markdown": "# Obsidian Subfolder Note\n"},
            )
            self.assertEqual(save_obs_plain.status_code, 200, save_obs_plain.text)
            o_json = save_obs_plain.json()
            self.assertEqual(o_json["storage_mode"], "obsidian")
            saved_p2 = Path(o_json["saved_path"])
            self.assertTrue(saved_p2.is_file())
            self.assertEqual(saved_p2.parent, (vault_plain / "CritiRead" / "2026").resolve())

            # 3. Folder WITH .obsidian directory -> is_valid_obsidian_vault=True, empty subfolder -> vault root
            vault_real = self.tmpdir / "real_obsidian_vault"
            (vault_real / ".obsidian").mkdir(parents=True, exist_ok=True)
            put_real = client.put(
                "/api/settings/export",
                json={
                    "storage_mode": "obsidian",
                    "obsidian_vault_dir": str(vault_real),
                    "obsidian_subfolder": "",
                },
            )
            self.assertEqual(put_real.status_code, 200, put_real.text)
            r_data = put_real.json()
            self.assertTrue(r_data["is_valid_obsidian_vault"])
            self.assertEqual(r_data["effective_notes_dir"], str(vault_real.resolve()))

            save_root = client.post(
                f"/api/papers/{paper_id}/export-markdown/save",
                json={"markdown": "# Vault Root Note\n"},
            )
            self.assertEqual(save_root.status_code, 200, save_root.text)
            self.assertEqual(Path(save_root.json()["saved_path"]).parent, vault_real.resolve())

            # 4. Path traversal inside obsidian_subfolder is rejected
            bad_sub = client.put(
                "/api/settings/export",
                json={
                    "storage_mode": "obsidian",
                    "obsidian_vault_dir": str(vault_real),
                    "obsidian_subfolder": "../outside",
                },
            )
            self.assertEqual(bad_sub.status_code, 400)

            # 5. Reset standalone dir restores default path
            reset_resp = client.put(
                "/api/settings/export",
                json={"storage_mode": "standalone", "reset_standalone_dir": True},
            )
            self.assertEqual(reset_resp.status_code, 200)
            self.assertEqual(
                reset_resp.json()["standalone_dir"],
                str((self.fake_home / "Documents" / "CritiRead").resolve()),
            )

    def test_03_open_folder_security_boundary_and_finder_reveal(self) -> None:
        launched_cmds: List[List[str]] = []

        def fake_launch(cmd: List[str]) -> None:
            launched_cmds.append(cmd)

        outside_dir = self.tmpdir / "outside_secret"
        outside_dir.mkdir(parents=True, exist_ok=True)
        outside_file = outside_dir / "secret.txt"
        outside_file.write_text("do not open", encoding="utf-8")

        with mock.patch(
            "app.services.markdown_exporter._run_file_manager_cmd",
            side_effect=fake_launch,
        ):
            with TestClient(app) as client:
                settings = client.get("/api/settings/export").json()
                notes_dir = Path(settings["effective_notes_dir"])
                sample_note = notes_dir / "2026-12-26 - Test - 精读笔记.md"
                sample_note.write_text("# Hello\n", encoding="utf-8")

                # Symlink inside notes_dir pointing outside workspace must be blocked
                evil_link = notes_dir / "escape_link.txt"
                evil_link.symlink_to(outside_file)

                # Out-of-bounds paths MUST be rejected with HTTP 403 and 0 launcher calls
                for forbidden in (
                    "/etc",
                    "/etc/passwd",
                    str(outside_dir),
                    str(outside_file),
                    str(notes_dir / ".." / ".." / ".." / "outside_secret"),
                    str(evil_link),
                ):
                    r_bad = client.post(
                        "/api/settings/export/open-folder",
                        json={"path": forbidden},
                    )
                    self.assertEqual(
                        r_bad.status_code,
                        403,
                        f"Expected 403 for forbidden path {forbidden}, got {r_bad.status_code}: {r_bad.text}",
                    )
                self.assertEqual(len(launched_cmds), 0)

                # Valid default open (directory)
                r_dir = client.post("/api/settings/export/open-folder", json={})
                self.assertEqual(r_dir.status_code, 200, r_dir.text)
                self.assertFalse(r_dir.json()["revealed_file"])
                self.assertEqual(r_dir.json()["opened_path"], str(notes_dir.resolve()))
                self.assertEqual(len(launched_cmds), 1)
                if sys.platform == "darwin":
                    self.assertEqual(launched_cmds[-1], ["open", str(notes_dir.resolve())])

                # Valid file reveal inside configured workspace
                r_file = client.post(
                    "/api/settings/export/open-folder",
                    json={"path": str(sample_note)},
                )
                self.assertEqual(r_file.status_code, 200, r_file.text)
                self.assertTrue(r_file.json()["revealed_file"])
                self.assertEqual(len(launched_cmds), 2)
                if sys.platform == "darwin":
                    self.assertEqual(
                        launched_cmds[-1], ["open", "-R", str(sample_note.resolve())]
                    )

    def test_04_pick_folder_mocked_osascript_and_legacy_v1_compat(self) -> None:
        # 1. Seed legacy v1 export_settings.json before starting app
        legacy_vault = self.tmpdir / "legacy_obsidian"
        (legacy_vault / ".obsidian").mkdir(parents=True, exist_ok=True)
        legacy_sub = legacy_vault / "MyNotes"
        legacy_sub.mkdir(parents=True, exist_ok=True)

        (self.fake_data / "export_settings.json").write_text(
            json.dumps({"export_dir": str(legacy_sub), "updated_at": "2026-12-25T12:00:00+08:00"}),
            encoding="utf-8",
        )

        with TestClient(app) as client:
            migrated = client.get("/api/settings/export").json()
            self.assertEqual(migrated["storage_mode"], "obsidian")
            self.assertEqual(migrated["obsidian_vault_dir"], str(legacy_vault.resolve()))
            self.assertEqual(migrated["obsidian_subfolder"], "MyNotes")
            self.assertTrue(migrated["is_valid_obsidian_vault"])
            self.assertEqual(migrated["effective_notes_dir"], str(legacy_sub.resolve()))

            # 2. Mock osascript returning chosen Obsidian vault & user cancel
            if sys.platform == "darwin":
                ok_proc = subprocess.CompletedProcess(
                    args=["osascript"], returncode=0, stdout=f"{legacy_vault}\n", stderr=""
                )
                with mock.patch(
                    "app.services.markdown_exporter._run_osascript", return_value=ok_proc
                ):
                    pick_ok = client.post(
                        "/api/settings/export/pick-folder",
                        json={"prompt": "选择仓库"},
                    )
                    self.assertEqual(pick_ok.status_code, 200)
                    self.assertTrue(pick_ok.json()["supported"])
                    self.assertFalse(pick_ok.json()["cancelled"])
                    self.assertEqual(pick_ok.json()["path"], str(legacy_vault.resolve()))
                    self.assertTrue(pick_ok.json()["is_valid_obsidian_vault"])

                cancel_proc = subprocess.CompletedProcess(
                    args=["osascript"],
                    returncode=1,
                    stdout="",
                    stderr="execution error: User canceled. (-128)",
                )
                with mock.patch(
                    "app.services.markdown_exporter._run_osascript", return_value=cancel_proc
                ):
                    pick_cancel = client.post("/api/settings/export/pick-folder", json={})
                    self.assertEqual(pick_cancel.status_code, 200)
                    self.assertTrue(pick_cancel.json()["cancelled"])
                    self.assertIsNone(pick_cancel.json()["path"])


if __name__ == "__main__":
    unittest.main()
