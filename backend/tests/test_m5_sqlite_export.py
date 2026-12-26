"""Offline Milestone 5 unit tests: SQLite migration & persistence, safe cascade delete, structured Markdown export & local save."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pymupdf
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.schemas.provider import ProviderCreate, RoutingConfig  # noqa: E402
from app.schemas.session import ReadingSession, default_checklist_items  # noqa: E402
from app.services.db import reset_db_init_cache  # noqa: E402
from app.services.llm_router import LLMRouter, get_llm_router  # noqa: E402
from app.services.pdf_parser import delete_paper  # noqa: E402
from app.services.provider_store import ProviderStore, get_provider_store  # noqa: E402

REAL_DATA_DIR = BACKEND_ROOT / "data"


def _make_sample_6page_pdf() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page()
        p1.insert_text((72, 72), "Neural Adaptation Study: Multi-Omic / Clinical Insights?", fontsize=15)
        p1.insert_text((72, 118), "Abstract", fontsize=13)
        p1.insert_textbox(
            pymupdf.Rect(72, 140, 520, 230),
            "We combine organoids, mouse models, and retrospective clinical cohorts.",
            fontsize=10,
        )
        p1.insert_text((72, 245), "1. Introduction", fontsize=13)
        p1.insert_textbox(
            pymupdf.Rect(72, 268, 520, 340),
            "Prior studies lacked acute single-cell resolution during remodeling.",
            fontsize=10,
        )

        p2 = doc.new_page()
        p2.insert_textbox(
            pymupdf.Rect(72, 72, 520, 140),
            "Here we ask whether factor X directly drives remodeling within 6h.",
            fontsize=10,
        )
        p2.insert_text((72, 165), "2. Methods", fontsize=13)
        p2.insert_textbox(
            pymupdf.Rect(72, 188, 520, 300),
            "C57BL/6 mice (n=20). Raw data in GEO GSE888888. FDR correction applied.",
            fontsize=10,
        )

        p3 = doc.new_page()
        p3.insert_text((72, 72), "3. Results", fontsize=13)
        p3.insert_textbox(
            pymupdf.Rect(72, 96, 520, 240),
            "Cluster E4 rose 2.6-fold (p < 0.001). Figure 1. Dose-response curve.",
            fontsize=10,
        )

        p4 = doc.new_page()
        p4.insert_text((72, 72), "4. Discussion", fontsize=13)
        p4.insert_textbox(
            pymupdf.Rect(72, 96, 520, 240),
            "Our findings establish a broad biomarker across clinical populations.",
            fontsize=10,
        )

        p5 = doc.new_page()
        p5.insert_text((72, 72), "Funding", fontsize=12)
        p5.insert_text((72, 92), "Supported by Grant XYZ-2026.", fontsize=10)
        p5.insert_text((72, 128), "Competing interests", fontsize=12)
        p5.insert_text((72, 148), "Authors declare patent US-77777.", fontsize=10)
        p5.insert_text((72, 190), "References", fontsize=13)
        p5.insert_text((72, 212), "1. Smith et al. Nature 2024.", fontsize=10)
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


class M5SqliteAndExportTest(unittest.TestCase):
    def setUp(self) -> None:
        self._real_snapshot_before = _snapshot_real_data_dir()
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")
        self._old_home = os.environ.get("HOME")
        self._old_userprofile = os.environ.get("USERPROFILE")
        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m5_test_"))
        self.fake_home = self.tmpdir / "home"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        os.environ["HOME"] = str(self.fake_home)
        os.environ["USERPROFILE"] = str(self.fake_home)
        os.environ["CRITIREAD_DATA_DIR"] = str(self.tmpdir)
        reset_db_init_cache()

        self.store = ProviderStore(self.tmpdir / "providers.json")
        self.chat_id = self.store.create(
            ProviderCreate(
                name="PolishChat",
                protocol="openai_compatible",
                base_url="https://polish.mock/v1",
                api_key="sk-polish-12345678",
                model="polish-v1",
                supports_vision=False,
                enabled=True,
            )
        ).providers[-1].id
        self.store.set_routing(
            RoutingConfig(
                chat_provider_id=self.chat_id,
                vision_provider_id=None,
                fallback_provider_ids=[],
            )
        )

        self.captured_llm_requests: List[Dict[str, Any]] = []

        def mock_handler(request: httpx.Request) -> httpx.Response:
            body_text = request.content.decode("utf-8", errors="replace")
            self.captured_llm_requests.append(
                {"host": request.url.host, "json": json.loads(body_text)}
            )
            polished = (
                "```markdown\n"
                "---\n"
                'title: "SHOULD_BE_STRIPPED"\n'
                "---\n\n"
                "# Neural Adaptation Study: Multi-Omic / Clinical Insights?\n\n"
                "## 核心摘要与终局裁决\n\n"
                "> **一句话最终裁决**：体外与动物机制证据稳健，但临床外推缺乏前瞻性验证。\n\n"
                "### 三栏全景底稿\n\n"
                "| 稳健部分 | 不稳健部分 | 结论强度 |\n"
                "| --- | --- | --- |\n"
                "| 小鼠 E4 亚群激活可复现 | 缺乏样本量估算与前瞻队列 | 机制中等、临床偏低 |\n\n"
                "## 阶段一：定位与立论\n\n"
                "### Step 1 · 混合设计定位\n类器官 + 动物 + 回顾性队列。\n\n"
                "### Step 2 · 核心可检验问题\n因子 X 是否在 6h 内直接驱动重塑。\n\n"
                "### Step 3 · 已知与知识空白\n缺少急性单细胞动态证据。\n\n"
                "## 阶段二：方法与数据\n\n"
                "### Step 4 · 方法学 5 项审计与致命缺陷排序\n\n"
                "| 审计维度 | 状态 | 原文位置 | 记录 |\n"
                "| --- | --- | --- | --- |\n"
                "| Power analysis | ✅ | p.2 未见 | 缺先验估算 |\n\n"
                "最大单一缺陷：回顾性临床队列缺少混杂校正。\n\n"
                "### Step 5 · 独立数据结论\n仅支持短期小鼠 E4 激活。\n\n"
                "## 阶段三：对照与反证\n\n"
                "### Step 6 · 标题/摘要与讨论措辞落差\n讨论区外推为广谱临床标志物存在夸大。\n\n"
                "### Step 7 · 资助/利益冲突、混杂因素与遗漏局限\n- 资助：Grant XYZ-2026；专利 US-77777。\n"
                "```"
            )
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": polished}}]},
            )

        self.router = LLMRouter(self.store, transport=httpx.MockTransport(mock_handler))
        app.dependency_overrides[get_provider_store] = lambda: self.store
        app.dependency_overrides[get_llm_router] = lambda: self.router

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        reset_db_init_cache()
        if self._old_data_dir is None:
            os.environ.pop("CRITIREAD_DATA_DIR", None)
        else:
            os.environ["CRITIREAD_DATA_DIR"] = self._old_data_dir
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        if self._old_userprofile is None:
            os.environ.pop("USERPROFILE", None)
        else:
            os.environ["USERPROFILE"] = self._old_userprofile
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        # Hard guard: real backend/data/ must never be touched
        self.assertEqual(self._real_snapshot_before, _snapshot_real_data_dir())

    def test_01_sqlite_migration_crud_and_restart_persistence(self) -> None:
        # 1. Seed a legacy M2/M4 folder BEFORE SQLite exists
        legacy_id = "legacy2018aa"
        legacy_dir = self.tmpdir / "papers" / legacy_id
        legacy_dir.mkdir(parents=True, exist_ok=True)
        pdf_bytes = _make_sample_6page_pdf()
        (legacy_dir / "original.pdf").write_bytes(pdf_bytes)

        legacy_parsed = {
            "paper_id": legacy_id,
            "filename": "Liao 等 - 2018 - DSE论文.pdf",
            "title": "DSE Clinical Cohort Study",
            "sha256": "abc123def456",
            "total_pages": 5,
            "figure_pages": [3],
            "discussion_start_page": 4,
            "created_at": "2026-12-25T10:00:00+08:00",
            "updated_at": "2026-12-25T10:05:00+08:00",
            "sections": {
                "metadata": {"detected": True, "start_page": 1, "end_page": 1, "text": "Liao et al. 2018"},
                "abstract": {"detected": True, "start_page": 1, "end_page": 1, "text": "Cohort abstract"},
                "introduction": {"detected": True, "start_page": 1, "end_page": 2, "text": "Intro text"},
                "methods": {"detected": True, "start_page": 2, "end_page": 2, "text": "Methods text"},
                "results": {"detected": True, "start_page": 3, "end_page": 3, "text": "Results text"},
                "discussion_conclusion": {"detected": True, "start_page": 4, "end_page": 4, "text": "Discussion text"},
                "references": {"detected": True, "start_page": 5, "end_page": 5, "text": "Ref text"},
            },
            "pages": [{"page_num": i, "text": f"Page {i} text", "redacted": False} for i in range(1, 6)],
        }
        (legacy_dir / "parsed.json").write_text(
            json.dumps(legacy_parsed, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        checklist = default_checklist_items()
        checklist[0].checked = True
        checklist[0].locator = "p.2 Methods 未见"
        checklist[0].note = "无样本量估算"
        legacy_session = ReadingSession(
            paper_id=legacy_id,
            mode="coach",
            current_step=5,
            sub_round=1,
            checklist=checklist,
            created_at="2026-12-25T10:01:00+08:00",
            updated_at="2026-12-25T10:30:00+08:00",
        )
        legacy_session.thread_notes.step5_independent_conclusion = "仅支持短期效应"
        (legacy_dir / "session.json").write_text(
            legacy_session.model_dump_json(indent=2), encoding="utf-8"
        )

        # 2. Trigger lifespan startup & verify automatic migration into critiread.db
        with TestClient(app) as client:
            db_file = self.tmpdir / "critiread.db"
            self.assertTrue(db_file.is_file())

            with sqlite3.connect(str(db_file)) as conn:
                p_row = conn.execute("SELECT title FROM papers WHERE paper_id = ?", (legacy_id,)).fetchone()
                s_row = conn.execute("SELECT current_step FROM sessions WHERE paper_id = ?", (legacy_id,)).fetchone()
                self.assertEqual(p_row, ("DSE Clinical Cohort Study",))
                self.assertEqual(s_row, (5,))

            # 3. Delete legacy JSON files on disk to prove reads come strictly from SQLite
            (legacy_dir / "parsed.json").unlink()
            (legacy_dir / "session.json").unlink()

            list_resp = client.get("/api/papers")
            self.assertEqual(list_resp.status_code, 200)
            items = list_resp.json()
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["paper_id"], legacy_id)
            self.assertEqual(items[0]["current_step"], 5)
            self.assertTrue(items[0]["has_session_activity"])
            self.assertFalse(items[0]["is_completed"])

            sess_resp = client.get(f"/api/papers/{legacy_id}/session")
            self.assertEqual(sess_resp.status_code, 200)
            self.assertEqual(
                sess_resp.json()["thread_notes"]["step5_independent_conclusion"],
                "仅支持短期效应",
            )

            # 4. Update session in SQLite
            patch_resp = client.patch(
                f"/api/papers/{legacy_id}/session",
                json={
                    "current_step": 7,
                    "sub_round": 2,
                    "final_verdict": "动物证据稳健，临床外推需前瞻队列验证。",
                },
            )
            self.assertEqual(patch_resp.status_code, 200)

        # 5. Simulate process restart: wipe mirrored session.json & clear init cache
        if (legacy_dir / "session.json").exists():
            (legacy_dir / "session.json").unlink()
        reset_db_init_cache()

        with TestClient(app) as restarted_client:
            reloaded = restarted_client.get(f"/api/papers/{legacy_id}/session")
            self.assertEqual(reloaded.status_code, 200)
            self.assertEqual(reloaded.json()["current_step"], 7)
            self.assertEqual(
                reloaded.json()["final_verdict"],
                "动物证据稳健，临床外推需前瞻队列验证。",
            )
            reloaded_list = restarted_client.get("/api/papers").json()
            self.assertTrue(reloaded_list[0]["is_completed"])

    def test_02_delete_paper_cascade_and_path_traversal_guard(self) -> None:
        with TestClient(app) as client:
            up = client.post(
                "/api/papers/upload",
                files={"file": ("delete_me.pdf", _make_sample_6page_pdf(), "application/pdf")},
            )
            self.assertEqual(up.status_code, 200)
            paper_id = up.json()["paper_id"]

            # Create a session record for cascade test
            client.patch(f"/api/papers/{paper_id}/session", json={"current_step": 3})
            self.assertTrue((self.tmpdir / "papers" / paper_id).is_dir())

            # Path traversal attempts via HTTP & direct service call
            for bad_id in ("bad..id123", "ab", "foo$bar123", "..%2Fproviders.json"):
                resp = client.delete(f"/api/papers/{bad_id}")
                self.assertIn(resp.status_code, (400, 404))
            for raw_bad in ("../providers.json", "../../etc/passwd", "a/b/c", ".."):
                with self.assertRaises(ValueError):
                    delete_paper(raw_bad)
            self.assertTrue((self.tmpdir / "providers.json").is_file())

            # Valid deletion cascades SQLite rows and removes folder
            del_resp = client.delete(f"/api/papers/{paper_id}")
            self.assertEqual(del_resp.status_code, 200, del_resp.text)
            self.assertTrue(del_resp.json()["ok"])
            self.assertFalse((self.tmpdir / "papers" / paper_id).exists())

            with sqlite3.connect(str(self.tmpdir / "critiread.db")) as conn:
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM papers WHERE paper_id = ?", (paper_id,)).fetchone()
                )
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM sessions WHERE paper_id = ?", (paper_id,)).fetchone()
                )

            self.assertEqual(client.get(f"/api/papers/{paper_id}").status_code, 404)

    def test_03_export_markdown_template_and_mock_ai_polish_structure(self) -> None:
        with TestClient(app) as client:
            up = client.post(
                "/api/papers/upload",
                files={
                    "file": (
                        "Liao 等 - 2018 - Neural Adaptation Study.pdf",
                        _make_sample_6page_pdf(),
                        "application/pdf",
                    )
                },
            )
            self.assertEqual(up.status_code, 200)
            paper_id = up.json()["paper_id"]

            # Populate Step 4 & Step 7 checklists, panorama, and final verdict
            client.patch(
                f"/api/papers/{paper_id}/session",
                json={
                    "current_step": 7,
                    "sub_round": 2,
                    "checklist_updates": [
                        {
                            "id": "s4_power",
                            "checked": True,
                            "locator": "p.2 Methods 未见",
                            "note": "未做先验样本量估算",
                        },
                        {
                            "id": "s4_data_open",
                            "checked": True,
                            "locator": "p.2 GEO GSE888888",
                            "note": "已开放原始测序数据",
                        },
                        {
                            "id": "s7_funding_coi",
                            "checked": True,
                            "locator": "p.5 Patent US-77777",
                            "note": "存在检测专利利益关联",
                        },
                    ],
                    "panorama": {
                        "capability_review": "能够严格隔离 Discussion 独立审图。",
                        "robust_parts": "小鼠 E4 亚群急性激活效应显著且数据开源",
                        "fragile_parts": "缺少先验样本量论证与临床前瞻队列",
                        "conclusion_strength": "动物机制中等偏高，临床转化证据偏弱",
                    },
                    "final_verdict": "体外与动物机制证据稳健，但临床外推缺乏前瞻性验证。",
                },
            )

            # 1. Template mode (zero LLM calls)
            self.captured_llm_requests.clear()
            tpl_resp = client.post(
                f"/api/papers/{paper_id}/export-markdown",
                json={"style": "template"},
            )
            self.assertEqual(tpl_resp.status_code, 200, tpl_resp.text)
            self.assertEqual(len(self.captured_llm_requests), 0)
            tpl_data = tpl_resp.json()
            md = tpl_data["markdown"]

            # Validate YAML Frontmatter keys
            self.assertTrue(md.startswith("---\n"))
            fm_end = md.index("\n---\n", 4)
            fm_block = md[4:fm_end]
            for key in (
                "title:",
                'authors: "Liao 等"',
                'year: "2018"',
                "file_name:",
                "study_design:",
                "evidence_level:",
                "verdict:",
                'progress: "7/7"',
                "date_read:",
                "tags: [critiread, nature-7-step]",
            ):
                self.assertIn(key, fm_block)

            # Validate 3-Phase / 7-Step structure + tables
            for required_section in (
                "一句话最终裁决",
                "三栏全景底稿",
                "稳健部分",
                "不稳健部分",
                "结论强度",
                "阶段一：定位与立论",
                "Step 1",
                "Step 2",
                "Step 3",
                "阶段二：方法与数据",
                "Step 4",
                "Power analysis",
                "p.2 Methods 未见",
                "Step 5",
                "阶段三：对照与反证",
                "Step 6",
                "Step 7",
                "Patent US-77777",
            ):
                self.assertIn(required_section, md)

            # 2. Mock AI polish mode
            ai_resp = client.post(
                f"/api/papers/{paper_id}/export-markdown",
                json={"style": "ai_polish"},
            )
            self.assertEqual(ai_resp.status_code, 200, ai_resp.text)
            self.assertEqual(len(self.captured_llm_requests), 1)
            ai_data = ai_resp.json()
            self.assertEqual(ai_data["provider_id"], self.chat_id)
            ai_md = ai_data["markdown"]
            self.assertTrue(ai_md.startswith("---\n"))
            self.assertNotIn("SHOULD_BE_STRIPPED", ai_md)
            self.assertIn("tags: [critiread, nature-7-step]", ai_md)
            self.assertIn("## 阶段一：定位与立论", ai_md)
            self.assertIn("## 阶段二：方法与数据", ai_md)
            self.assertIn("## 阶段三：对照与反证", ai_md)

    def test_04_export_settings_and_local_save_dedup_no_overwrite(self) -> None:
        vault_dir = self.tmpdir / "obsidian_vault"
        vault_dir.mkdir(parents=True, exist_ok=True)
        not_a_dir = self.tmpdir / "plain_file.txt"
        not_a_dir.write_text("hello", encoding="utf-8")

        with TestClient(app) as client:
            # Invalid export dir checks
            bad_missing = client.put(
                "/api/settings/export",
                json={"export_dir": str(self.tmpdir / "does_not_exist")},
            )
            self.assertEqual(bad_missing.status_code, 400)

            bad_file = client.put(
                "/api/settings/export",
                json={"export_dir": str(not_a_dir)},
            )
            self.assertEqual(bad_file.status_code, 400)

            # Valid export dir save & reload
            ok_set = client.put(
                "/api/settings/export",
                json={"export_dir": str(vault_dir)},
            )
            self.assertEqual(ok_set.status_code, 200, ok_set.text)
            self.assertTrue(ok_set.json()["is_valid"])

            got_set = client.get("/api/settings/export")
            self.assertEqual(got_set.status_code, 200)
            self.assertEqual(got_set.json()["export_dir"], str(vault_dir.resolve()))
            self.assertTrue(got_set.json()["is_valid"])

            # Upload paper whose title has illegal filename characters (: / ?)
            up = client.post(
                "/api/papers/upload",
                files={"file": ("dirty_title.pdf", _make_sample_6page_pdf(), "application/pdf")},
            )
            paper_id = up.json()["paper_id"]

            # First save
            s1 = client.post(
                f"/api/papers/{paper_id}/export-markdown/save",
                json={"markdown": "# First Note Version\n"},
            )
            self.assertEqual(s1.status_code, 200, s1.text)
            path1 = Path(s1.json()["saved_path"])
            self.assertTrue(path1.is_file())
            self.assertEqual(path1.parent, vault_dir.resolve())
            self.assertNotIn(":", path1.name)
            self.assertNotIn("?", path1.name)
            self.assertTrue(path1.name.endswith(" - 精读笔记.md"))
            self.assertEqual(path1.read_text(encoding="utf-8"), "# First Note Version\n")

            # Second save with same title must append (1) and NOT overwrite path1
            s2 = client.post(
                f"/api/papers/{paper_id}/export-markdown/save",
                json={"markdown": "# Second Note Version\n"},
            )
            self.assertEqual(s2.status_code, 200, s2.text)
            path2 = Path(s2.json()["saved_path"])
            self.assertNotEqual(path1, path2)
            self.assertTrue(path2.name.endswith(" - 精读笔记 (1).md"))
            self.assertEqual(path1.read_text(encoding="utf-8"), "# First Note Version\n")
            self.assertEqual(path2.read_text(encoding="utf-8"), "# Second Note Version\n")


if __name__ == "__main__":
    unittest.main()
