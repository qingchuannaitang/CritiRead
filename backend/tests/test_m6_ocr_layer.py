"""Offline Milestone 6 unit tests: GLM-OCR, MinerU v4, PaddleOCR adapters, auto-fallback, 0o600 secret store, scan detection & anti-spoiler conservation."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pymupdf
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.schemas.ocr import OcrEngineCreate, OcrRoutingConfig  # noqa: E402
from app.schemas.provider import ProviderCreate, RoutingConfig  # noqa: E402
from app.services.db import reset_db_init_cache  # noqa: E402
from app.services.llm_router import LLMRouter, get_llm_router  # noqa: E402
from app.services.ocr_router import OcrRouter, get_ocr_router  # noqa: E402
from app.services.ocr_store import OcrStore, get_ocr_store  # noqa: E402
from app.services.provider_store import ProviderStore, get_provider_store  # noqa: E402

REAL_DATA_DIR = BACKEND_ROOT / "data"
SENTINEL_OCR_DISCUSSION = "SENTINEL_M6_OCR_DISCUSSION_NEVER_LEAK_7788"


def _make_n_page_pdf(num_pages: int, *, sparse: bool = False) -> bytes:
    with pymupdf.open() as doc:
        for i in range(1, num_pages + 1):
            page = doc.new_page()
            if sparse:
                page.insert_text((72, 72), f"p{i}", fontsize=9)
            else:
                page.insert_text((72, 72), f"Academic Paper Page {i}", fontsize=13)
                page.insert_textbox(
                    pymupdf.Rect(72, 100, 520, 260),
                    f"Page {i} body content with sufficient academic prose and experimental details for baseline parsing. " * 4,
                    fontsize=10,
                )
        return doc.tobytes()


def _make_tiny_png() -> bytes:
    with pymupdf.open() as doc:
        p = doc.new_page(width=64, height=64)
        p.insert_text((10, 32), "Fig", fontsize=10)
        return p.get_pixmap(alpha=False).tobytes("png")


def _snapshot_real_data_dir() -> Dict[str, Any]:
    if not REAL_DATA_DIR.exists():
        return {}
    snap: Dict[str, Any] = {}
    for p in sorted(REAL_DATA_DIR.rglob("*")):
        rel = str(p.relative_to(REAL_DATA_DIR))
        st = p.stat()
        snap[rel] = (p.is_dir(), st.st_size, int(st.st_mtime_ns))
    return snap


class M6OcrLayerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._real_snapshot_before = _snapshot_real_data_dir()
        self._old_home = os.environ.get("HOME")
        self._old_userprofile = os.environ.get("USERPROFILE")
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")

        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m6_test_"))
        self.fake_home = self.tmpdir / "home"
        self.fake_data = self.tmpdir / "data"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self.fake_data.mkdir(parents=True, exist_ok=True)

        os.environ["HOME"] = str(self.fake_home)
        os.environ["USERPROFILE"] = str(self.fake_home)
        os.environ["CRITIREAD_DATA_DIR"] = str(self.fake_data)
        reset_db_init_cache()

        self.ocr_store = OcrStore(self.fake_data / "ocr_settings.json")
        app.dependency_overrides[get_ocr_store] = lambda: self.ocr_store

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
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

    def test_01_glm_ocr_auto_pagination_payload_and_markdown_merge(self) -> None:
        captured_batches: List[Dict[str, Any]] = []

        def glm_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            self.assertEqual(request.headers.get("authorization"), "Bearer sk-glm-secret-9999")
            self.assertEqual(body["model"], "glm-ocr")
            self.assertTrue(body["file"].startswith("data:application/pdf;base64,"))

            sub_pdf_bytes = base64.b64decode(body["file"].split(",", 1)[1])
            with pymupdf.open(stream=sub_pdf_bytes, filetype="pdf") as sub_doc:
                sub_len = len(sub_doc)
            captured_batches.append(
                {
                    "sub_len": sub_len,
                    "start_page_id": body["start_page_id"],
                    "end_page_id": body["end_page_id"],
                }
            )
            batch_offset = 0 if len(captured_batches) == 1 else 20
            layout_details = [
                [
                    {"label": "text", "content": f"GLM Page {batch_offset + i + 1} | $E=mc^2$"},
                    {"label": "table", "content": f"| Col | Val |\n| --- | --- |\n| P | {batch_offset + i + 1} |"},
                ]
                for i in range(sub_len)
            ]
            return httpx.Response(200, json={"layout_details": layout_details})

        ocr_router = OcrRouter(self.ocr_store, transport=httpx.MockTransport(glm_handler))
        app.dependency_overrides[get_ocr_router] = lambda: ocr_router

        eng = self.ocr_store.create(
            OcrEngineCreate(
                name="GLM-OCR 智谱",
                provider_type="glm_ocr",
                api_url="https://open.bigmodel.cn/api/paas/v4/layout_parsing",
                api_key="sk-glm-secret-9999",
                model="glm-ocr",
                auth_scheme="Bearer",
            )
        ).engines[-1]

        with TestClient(app) as client:
            up = client.post(
                "/api/papers/upload",
                files={"file": ("long_25p.pdf", _make_n_page_pdf(25), "application/pdf")},
            )
            self.assertEqual(up.status_code, 200)
            paper_id = up.json()["paper_id"]

            rep = client.post(
                f"/api/papers/{paper_id}/reparse",
                json={"engine_id": eng.id},
            )
            self.assertEqual(rep.status_code, 200, rep.text)
            data = rep.json()
            self.assertEqual(data["parse_engine"], "glm_ocr")
            self.assertEqual(data["parse_engine_name"], "GLM-OCR 智谱")
            self.assertEqual(len(captured_batches), 2)
            self.assertEqual(captured_batches[0]["sub_len"], 20)
            self.assertEqual(captured_batches[1]["sub_len"], 5)
            self.assertEqual(len(data["pages"]), 25)
            self.assertIn("GLM Page 1 | $E=mc^2$", data["pages"][0]["text"])
            self.assertIn("GLM Page 25 | $E=mc^2$", data["pages"][24]["text"])

    def test_02_mineru_four_step_pipeline_zip_and_extracted_figures(self) -> None:
        tiny_png = _make_tiny_png()
        zip_buf = io.BytesIO()
        content_list = [
            {"type": "title", "text": "Abstract", "text_level": 2, "page_idx": 0},
            {"type": "text", "text": "MinerU page 1 abstract.", "page_idx": 0},
            {"type": "title", "text": "Methods", "text_level": 2, "page_idx": 1},
            {"type": "equation", "text": "$$y = \\alpha x + \\beta$$", "page_idx": 1},
            {"type": "title", "text": "Results", "text_level": 2, "page_idx": 2},
            {
                "type": "image",
                "img_path": "images/fig1_crop.png",
                "image_caption": ["Figure 1. High-res cropped chart."],
                "page_idx": 2,
            },
            {"type": "title", "text": "Discussion", "text_level": 2, "page_idx": 3},
            {"type": "text", "text": "MinerU page 4 discussion body.", "page_idx": 3},
        ]
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("full.md", "## Abstract\nMinerU full md.\n")
            zf.writestr("doc_content_list.json", json.dumps(content_list))
            zf.writestr("images/fig1_crop.png", tiny_png)
        zip_bytes = zip_buf.getvalue()

        poll_count = {"n": 0}
        steps_seen: List[str] = []

        def mineru_handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if request.method == "POST" and url.endswith("/file-urls/batch"):
                steps_seen.append("step1_apply")
                self.assertEqual(request.headers.get("authorization"), "Bearer mineru-tok-888")
                body = json.loads(request.content.decode("utf-8"))
                self.assertTrue(body["enable_formula"])
                self.assertTrue(body["enable_table"])
                self.assertTrue(body["files"][0]["is_ocr"])
                return httpx.Response(
                    200,
                    json={
                        "code": 0,
                        "data": {
                            "batch_id": "batch_m6_001",
                            "file_urls": ["https://oss.mineru.mock/upload/presigned-1"],
                        },
                    },
                )
            if request.method == "PUT" and url == "https://oss.mineru.mock/upload/presigned-1":
                steps_seen.append("step2_put_pdf")
                # CRITICAL: Presigned PUT MUST NOT include Authorization header
                self.assertNotIn("authorization", {k.lower() for k in request.headers.keys()})
                self.assertTrue(request.content.startswith(b"%PDF-"))
                return httpx.Response(200)
            if request.method == "GET" and url.endswith("/extract-results/batch/batch_m6_001"):
                steps_seen.append("step3_poll")
                self.assertEqual(request.headers.get("authorization"), "Bearer mineru-tok-888")
                poll_count["n"] += 1
                state = "running" if poll_count["n"] == 1 else "done"
                return httpx.Response(
                    200,
                    json={
                        "code": 0,
                        "data": {
                            "extract_result": [
                                {
                                    "state": state,
                                    "full_zip_url": "https://cdn.mineru.mock/results/batch_m6_001.zip"
                                    if state == "done"
                                    else "",
                                }
                            ]
                        },
                    },
                )
            if request.method == "GET" and url == "https://cdn.mineru.mock/results/batch_m6_001.zip":
                steps_seen.append("step4_download_zip")
                self.assertNotIn("authorization", {k.lower() for k in request.headers.keys()})
                return httpx.Response(200, content=zip_bytes)
            return httpx.Response(404, text=f"unexpected {request.method} {url}")

        ocr_router = OcrRouter(self.ocr_store, transport=httpx.MockTransport(mineru_handler))
        app.dependency_overrides[get_ocr_router] = lambda: ocr_router

        eng = self.ocr_store.create(
            OcrEngineCreate(
                name="MinerU v4",
                provider_type="mineru",
                api_url="https://mineru.net/api/v4",
                api_key="mineru-tok-888",
                auth_scheme="Bearer",
                extra_options={"poll_interval_sec": 0.01},
            )
        ).engines[-1]

        with TestClient(app) as client:
            up = client.post(
                "/api/papers/upload",
                files={"file": ("mineru_4p.pdf", _make_n_page_pdf(4), "application/pdf")},
            )
            paper_id = up.json()["paper_id"]

            rep = client.post(
                f"/api/papers/{paper_id}/reparse",
                json={"engine_id": eng.id},
            )
            self.assertEqual(rep.status_code, 200, rep.text)
            data = rep.json()
            self.assertEqual(
                steps_seen,
                ["step1_apply", "step2_put_pdf", "step3_poll", "step3_poll", "step4_download_zip"],
            )
            self.assertEqual(data["parse_engine"], "mineru")
            self.assertEqual(data["extracted_figures_count"], 1)
            self.assertIn("MinerU page 1 abstract.", data["pages"][0]["text"])
            self.assertIn("\\alpha x + \\beta", data["pages"][1]["text"])
            self.assertIn("Figure 1. High-res cropped chart.", data["pages"][2]["text"])
            self.assertIn("MinerU page 4 discussion body.", data["pages"][3]["text"])
            saved_fig = self.fake_data / "papers" / paper_id / "extracted_figures" / "fig1_crop.png"
            self.assertTrue(saved_fig.is_file())
            self.assertEqual(saved_fig.read_bytes(), tiny_png)

    def test_03_paddle_ocr_token_auth_pagination_and_ping_test(self) -> None:
        tiny_png_b64 = base64.b64encode(_make_tiny_png()).decode("ascii")
        pdf_batches: List[int] = []
        ping_seen = {"ok": False}

        def paddle_handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers.get("authorization"), "token paddle-access-777")
            body = json.loads(request.content.decode("utf-8"))
            if body["fileType"] == 1:
                ping_seen["ok"] = True
                raw_img = base64.b64decode(body["file"])
                self.assertTrue(raw_img.startswith(b"\x89PNG\r\n\x1a\n"))
                return httpx.Response(
                    200,
                    json={
                        "errorCode": 0,
                        "result": {
                            "layoutParsingResults": [
                                {"markdown": {"text": "CritiRead OCR Ping"}}
                            ]
                        },
                    },
                )

            self.assertEqual(body["fileType"], 0)
            self.assertFalse(body["file"].startswith("data:"))
            raw_pdf = base64.b64decode(body["file"])
            with pymupdf.open(stream=raw_pdf, filetype="pdf") as sub:
                n_pages = len(sub)
            batch_offset = sum(pdf_batches)
            pdf_batches.append(n_pages)
            return httpx.Response(
                200,
                json={
                    "errorCode": 0,
                    "result": {
                        "layoutParsingResults": [
                            {
                                "markdown": {
                                    "text": f"Paddle Page {batch_offset + i + 1}",
                                    "images": {"imgs/chart.png": tiny_png_b64} if (batch_offset + i == 0) else {},
                                }
                            }
                            for i in range(n_pages)
                        ]
                    },
                },
            )

        ocr_router = OcrRouter(self.ocr_store, transport=httpx.MockTransport(paddle_handler))
        app.dependency_overrides[get_ocr_router] = lambda: ocr_router

        eng = self.ocr_store.create(
            OcrEngineCreate(
                name="飞桨 PaddleOCR",
                provider_type="paddle_ocr",
                api_url="https://demo.aistudio-app.com/layout-parsing",
                api_key="paddle-access-777",
                auth_scheme="token",
            )
        ).engines[-1]

        with TestClient(app) as client:
            # Test connectivity ping (fileType: 1 PNG)
            t_resp = client.post(
                "/api/settings/ocr/engines/test",
                json={"engine_id": eng.id},
            )
            self.assertEqual(t_resp.status_code, 200, t_resp.text)
            self.assertTrue(t_resp.json()["ok"])
            self.assertTrue(ping_seen["ok"])

            # Upload 22-page PDF -> splits into 20 + 2 batches
            up = client.post(
                "/api/papers/upload",
                files={"file": ("paddle_22p.pdf", _make_n_page_pdf(22), "application/pdf")},
            )
            paper_id = up.json()["paper_id"]
            rep = client.post(f"/api/papers/{paper_id}/reparse", json={"engine_id": eng.id})
            self.assertEqual(rep.status_code, 200, rep.text)
            data = rep.json()
            self.assertEqual(pdf_batches, [20, 2])
            self.assertEqual(data["parse_engine"], "paddle_ocr")
            self.assertEqual(data["pages"][0]["text"], "Paddle Page 1")
            self.assertEqual(data["pages"][21]["text"], "Paddle Page 22")
            self.assertEqual(data["extracted_figures_count"], 1)

    def test_04_fallback_chain_pymupdf_degradation_and_0600_secret_store(self) -> None:
        with TestClient(app) as client:
            # 1. Create engines via REST API, verify 0o600 permissions, masking & blank-edit secret preservation
            c1 = client.post(
                "/api/settings/ocr/engines",
                json={
                    "name": "Primary GLM",
                    "provider_type": "glm_ocr",
                    "api_url": "https://primary.ocr.mock/layout",
                    "api_key": "sk-primary-secret-1234",
                    "model": "glm-ocr",
                    "auth_scheme": "Bearer",
                },
            )
            self.assertEqual(c1.status_code, 200, c1.text)
            e1_pub = c1.json()["engines"][0]
            self.assertNotIn("api_key", e1_pub)
            self.assertTrue(e1_pub["has_api_key"])
            self.assertEqual(e1_pub["api_key_preview"], "sk-...1234")

            if os.name != "nt":
                mode = stat.S_IMODE((self.fake_data / "ocr_settings.json").stat().st_mode)
                self.assertEqual(mode, 0o600)

            # Blank api_key update must preserve original secret
            u1 = client.put(
                f"/api/settings/ocr/engines/{e1_pub['id']}",
                json={"name": "Primary GLM Renamed", "api_key": ""},
            )
            self.assertEqual(u1.status_code, 200)
            self.assertEqual(self.ocr_store.get(e1_pub["id"]).api_key, "sk-primary-secret-1234")

            c2 = client.post(
                "/api/settings/ocr/engines",
                json={
                    "name": "Backup Paddle",
                    "provider_type": "paddle_ocr",
                    "api_url": "https://backup.ocr.mock/layout-parsing",
                    "api_key": "tok-backup-5678",
                    "auth_scheme": "token",
                },
            )
            e2_id = c2.json()["engines"][1]["id"]

            r_set = client.put(
                "/api/settings/ocr/routing",
                json={
                    "parse_strategy": "pymupdf_default",
                    "primary_engine_id": e1_pub["id"],
                    "fallback_engine_ids": [e2_id],
                    "fallback_to_pymupdf": True,
                },
            )
            self.assertEqual(r_set.status_code, 200)

            # 2. Primary returns 429 -> auto fallback to Backup Paddle with used_ocr_fallback=True
            fail_all = {"flag": False}

            def fallback_handler(request: httpx.Request) -> httpx.Response:
                host = request.url.host
                if host == "primary.ocr.mock":
                    return httpx.Response(429, json={"error": {"message": "Rate limited"}})
                if fail_all["flag"]:
                    return httpx.Response(503, json={"errorMsg": "Backup down"})
                return httpx.Response(
                    200,
                    json={
                        "errorCode": 0,
                        "result": {
                            "layoutParsingResults": [
                                {"markdown": {"text": "Fallback Paddle Page 1"}},
                                {"markdown": {"text": "Fallback Paddle Page 2"}},
                            ]
                        },
                    },
                )

            ocr_router = OcrRouter(self.ocr_store, transport=httpx.MockTransport(fallback_handler))
            app.dependency_overrides[get_ocr_router] = lambda: ocr_router

            up = client.post(
                "/api/papers/upload",
                files={"file": ("fb_test.pdf", _make_n_page_pdf(2), "application/pdf")},
            )
            paper_id = up.json()["paper_id"]

            rep_fb = client.post(f"/api/papers/{paper_id}/reparse", json={})
            self.assertEqual(rep_fb.status_code, 200, rep_fb.text)
            self.assertEqual(rep_fb.json()["parse_engine"], "paddle_ocr")
            self.assertTrue(rep_fb.json()["used_ocr_fallback"])
            self.assertIn("Fallback Paddle Page 1", rep_fb.json()["pages"][0]["text"])

            # 3. Both OCR engines fail -> graceful degradation back to PyMuPDF
            fail_all["flag"] = True
            rep_pymupdf = client.post(f"/api/papers/{paper_id}/reparse", json={})
            self.assertEqual(rep_pymupdf.status_code, 200, rep_pymupdf.text)
            self.assertEqual(rep_pymupdf.json()["parse_engine"], "pymupdf")
            self.assertTrue(rep_pymupdf.json()["used_ocr_fallback"])
            self.assertIn("PyMuPDF", rep_pymupdf.json()["ocr_notice"] or "")

    def test_05_scan_detection_calibrated_sections_and_anti_spoiler_conservation(self) -> None:
        # Mock OCR returning rich Markdown including a Discussion sentinel on pages 4 & 5
        def scan_ocr_handler(request: httpx.Request) -> httpx.Response:
            del request
            return httpx.Response(
                200,
                json={
                    "layout_details": [
                        [{"label": "title", "content": "Abstract"}, {"label": "text", "content": "Scanned paper abstract " * 12}],
                        [{"label": "title", "content": "Methods"}, {"label": "text", "content": "Detailed OCR methods " * 12}],
                        [{"label": "title", "content": "Results"}, {"label": "text", "content": "Figure 1 shows 3.2x gain. " * 12}],
                        [{"label": "text", "content": f"Unheaded Discussion start: {SENTINEL_OCR_DISCUSSION} " * 8}],
                        [{"label": "text", "content": f"Discussion conclusion: {SENTINEL_OCR_DISCUSSION} " * 8}],
                    ]
                },
            )

        ocr_router = OcrRouter(self.ocr_store, transport=httpx.MockTransport(scan_ocr_handler))
        app.dependency_overrides[get_ocr_router] = lambda: ocr_router

        eng = self.ocr_store.create(
            OcrEngineCreate(
                name="GLM Scan Engine",
                provider_type="glm_ocr",
                api_url="https://open.bigmodel.cn/api/paas/v4/layout_parsing",
                api_key="sk-scan-1111",
                model="glm-ocr",
                auth_scheme="Bearer",
            )
        ).engines[-1]

        # Also wire mock LLM router to verify Coach Step 5 sends 0 bytes of OCR Discussion sentinel
        llm_store = ProviderStore(self.fake_data / "providers.json")
        chat_id = llm_store.create(
            ProviderCreate(
                name="MockCoach",
                protocol="openai_compatible",
                base_url="https://coach.mock/v1",
                api_key="sk-coach-9999",
                model="coach-v1",
            )
        ).providers[-1].id
        llm_store.set_routing(RoutingConfig(chat_provider_id=chat_id))
        captured_llm: List[str] = []

        def llm_handler(request: httpx.Request) -> httpx.Response:
            captured_llm.append(request.content.decode("utf-8", errors="replace"))
            sse = 'data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: [DONE]\n\n'
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse.encode("utf-8"))

        app.dependency_overrides[get_provider_store] = lambda: llm_store
        app.dependency_overrides[get_llm_router] = lambda: LLMRouter(
            llm_store, transport=httpx.MockTransport(llm_handler)
        )

        with TestClient(app) as client:
            # 1. Upload sparse scanned 5-page PDF -> needs_ocr MUST be True
            up = client.post(
                "/api/papers/upload?include_discussion=false",
                files={"file": ("scanned_5p.pdf", _make_n_page_pdf(5, sparse=True), "application/pdf")},
            )
            self.assertEqual(up.status_code, 200, up.text)
            paper = up.json()
            paper_id = paper["paper_id"]
            self.assertTrue(paper["needs_ocr"])
            self.assertEqual(paper["parse_engine"], "pymupdf")

            # 2. User manually calibrates Results (p.3) and Discussion (p.4-5)
            cal = client.patch(
                f"/api/papers/{paper_id}/sections?include_discussion=false",
                json={
                    "sections": {
                        "results": {"detected": True, "start_page": 3, "end_page": 3},
                        "discussion_conclusion": {"detected": True, "start_page": 4, "end_page": 5},
                    }
                },
            )
            self.assertEqual(cal.status_code, 200, cal.text)

            # 3. Reparse with OCR while in Steps 1-5 (include_discussion=false)
            rep = client.post(
                f"/api/papers/{paper_id}/reparse?include_discussion=false",
                json={"engine_id": eng.id},
            )
            self.assertEqual(rep.status_code, 200, rep.text)
            # Zero-byte Discussion leakage in /reparse response
            self.assertNotIn(SENTINEL_OCR_DISCUSSION, rep.text)
            rep_data = rep.json()
            self.assertEqual(rep_data["parse_engine"], "glm_ocr")
            # Manually calibrated boundaries MUST be preserved
            self.assertEqual(rep_data["sections"]["discussion_conclusion"]["start_page"], 4)
            self.assertEqual(rep_data["sections"]["discussion_conclusion"]["end_page"], 5)
            self.assertTrue(rep_data["sections"]["discussion_conclusion"]["redacted"])
            self.assertEqual(rep_data["sections"]["results"]["start_page"], 3)
            self.assertEqual(rep_data["sections"]["results"]["end_page"], 3)
            self.assertIn("Figure 1 shows 3.2x gain.", rep_data["sections"]["results"]["text"])

            # 4. GET with include_discussion=false also leaks 0 bytes
            g_locked = client.get(f"/api/papers/{paper_id}?include_discussion=false")
            self.assertEqual(g_locked.status_code, 200)
            self.assertNotIn(SENTINEL_OCR_DISCUSSION, g_locked.text)

            # 5. Coach Step 5 LLM request leaks 0 bytes of OCR Discussion sentinel
            client.patch(f"/api/papers/{paper_id}/session", json={"mode": "coach", "current_step": 5})
            c_resp = client.post(
                f"/api/papers/{paper_id}/session/chat",
                json={"message": "基于 Results 我得出初步结论"},
            )
            self.assertEqual(c_resp.status_code, 200)
            self.assertEqual(len(captured_llm), 1)
            self.assertNotIn(SENTINEL_OCR_DISCUSSION, captured_llm[0])

            # 6. Advancing to Step 6 (include_discussion=true) unlocks the OCR Discussion Markdown
            g_unlocked = client.get(f"/api/papers/{paper_id}?include_discussion=true")
            self.assertEqual(g_unlocked.status_code, 200)
            self.assertIn(SENTINEL_OCR_DISCUSSION, g_unlocked.text)


if __name__ == "__main__":
    unittest.main()
