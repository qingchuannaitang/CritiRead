"""Offline Milestone 4 unit tests: physical anti-spoiler, Step 5 vision routing, Step 6 unlock & thread_notes, checklists & persistence."""

from __future__ import annotations

import json
import os
import shutil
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
from app.services.llm_router import LLMRouter, get_llm_router  # noqa: E402
from app.services.provider_store import ProviderStore, get_provider_store  # noqa: E402

SENTINEL_DISCUSSION = "SENTINEL_M4_DISCUSSION_NEVER_LEAK_8899"


def _make_6page_paper_pdf() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page()
        p1.insert_text((72, 72), "Integrated Multi-Omic Mapping of Neural Adaptation", fontsize=16)
        p1.insert_text((72, 118), "Abstract", fontsize=13)
        p1.insert_textbox(
            pymupdf.Rect(72, 140, 520, 230),
            "We combine in vitro organoids, murine models, and clinical cohorts to study neural remodeling.",
            fontsize=10,
        )
        p1.insert_text((72, 245), "1. Introduction", fontsize=13)
        p1.insert_textbox(
            pymupdf.Rect(72, 268, 520, 340),
            "Existing bulk studies missed acute cell-state dynamics during early adaptation.",
            fontsize=10,
        )

        p2 = doc.new_page()
        p2.insert_textbox(
            pymupdf.Rect(72, 72, 520, 145),
            "To bridge this knowledge gap, we ask whether transcription factor X directly drives synaptic remodeling within 6 hours.",
            fontsize=10,
        )
        p2.insert_text((72, 165), "2. Methods", fontsize=13)
        p2.insert_textbox(
            pymupdf.Rect(72, 188, 520, 320),
            "C57BL/6 mice (n=20) were randomized with sham controls. Raw sequencing data are deposited in GEO GSE999999. Benjamini-Hochberg FDR was applied.",
            fontsize=10,
        )

        p3 = doc.new_page()
        p3.insert_text((72, 72), "3. Results", fontsize=13)
        p3.insert_textbox(
            pymupdf.Rect(72, 96, 520, 260),
            "Cluster E4 increased 2.6-fold (p < 0.001).\nFigure 1. Dose-response curve showing cluster E4 activation.",
            fontsize=10,
        )

        p4 = doc.new_page()
        p4.insert_textbox(
            pymupdf.Rect(72, 72, 520, 220),
            "Validation cohort reproduced the effect.\nTable 1. Cohort characteristics and statistical summaries.",
            fontsize=10,
        )

        p5 = doc.new_page()
        p5.insert_text((72, 72), "4. Discussion", fontsize=13)
        p5.insert_textbox(
            pymupdf.Rect(72, 96, 520, 260),
            f"Our results imply a universal clinical biomarker. {SENTINEL_DISCUSSION} Figure 9. Conceptual speculative model.",
            fontsize=10,
        )

        p6 = doc.new_page()
        p6.insert_text((72, 72), "Funding", fontsize=12)
        p6.insert_text((72, 92), "Supported by Grant ABC-2026.", fontsize=10)
        p6.insert_text((72, 128), "Competing interests", fontsize=12)
        p6.insert_text((72, 148), "Authors hold patent US-12345 on Assay X.", fontsize=10)
        p6.insert_text((72, 190), "References", fontsize=13)
        p6.insert_text((72, 212), "1. Doe et al. Nature 2024.", fontsize=10)
        return doc.tobytes()


def _parse_sse_events(raw_text: str) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for line in raw_text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    return events


class M4SessionEngineTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")
        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m4_test_"))
        os.environ["CRITIREAD_DATA_DIR"] = str(self.tmpdir)

        self.store = ProviderStore(self.tmpdir / "providers.json")
        self.chat_id = self.store.create(
            ProviderCreate(
                name="ChatModel",
                protocol="openai_compatible",
                base_url="https://chat.mock/v1",
                api_key="sk-chat-11112222",
                model="chat-v1",
                supports_vision=False,
                enabled=True,
            )
        ).providers[-1].id
        self.vision_id = self.store.create(
            ProviderCreate(
                name="VisionModel",
                protocol="openai_compatible",
                base_url="https://vision.mock/v1",
                api_key="sk-vision-33334444",
                model="vision-v1",
                supports_vision=True,
                enabled=True,
            )
        ).providers[-1].id
        self.store.set_routing(
            RoutingConfig(
                chat_provider_id=self.chat_id,
                vision_provider_id=self.vision_id,
                fallback_provider_ids=[],
            )
        )

        self.captured_requests: List[Dict[str, Any]] = []

        def mock_handler(request: httpx.Request) -> httpx.Response:
            body_text = request.content.decode("utf-8", errors="replace")
            self.captured_requests.append(
                {
                    "host": request.url.host,
                    "raw": body_text,
                    "json": json.loads(body_text),
                }
            )
            sse_payload = (
                'data: {"choices":[{"delta":{"content":"### 客观事实核对\\n已核对。\\n\\n### 概念校准与判断挑战\\n请继续。"}}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse_payload.encode("utf-8"),
            )

        self.router = LLMRouter(self.store, transport=httpx.MockTransport(mock_handler))
        app.dependency_overrides[get_provider_store] = lambda: self.store
        app.dependency_overrides[get_llm_router] = lambda: self.router
        self.client = TestClient(app)

        up = self.client.post(
            "/api/papers/upload",
            files={"file": ("m4_test_paper.pdf", _make_6page_paper_pdf(), "application/pdf")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        self.paper_id = up.json()["paper_id"]

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        if self._old_data_dir is None:
            os.environ.pop("CRITIREAD_DATA_DIR", None)
        else:
            os.environ["CRITIREAD_DATA_DIR"] = self._old_data_dir
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_physical_anti_spoiler_coach_steps_1_to_5_and_direct_stage1(self) -> None:
        # Coach steps 1..5 (including Step 4 Round 1 & Round 2)
        for step, rounds in ((1, [1]), (2, [1]), (3, [1]), (4, [1, 2]), (5, [1])):
            for sub_r in rounds:
                patch_r = self.client.patch(
                    f"/api/papers/{self.paper_id}/session",
                    json={"mode": "coach", "current_step": step, "sub_round": sub_r},
                )
                self.assertEqual(patch_r.status_code, 200)

                s_resp = self.client.post(f"/api/papers/{self.paper_id}/session/start")
                self.assertEqual(s_resp.status_code, 200)
                s_events = _parse_sse_events(s_resp.text)
                self.assertEqual(s_events[0]["type"], "meta")
                self.assertTrue(s_events[0]["spoiler_locked"])

                c_resp = self.client.post(
                    f"/api/papers/{self.paper_id}/session/chat",
                    json={"message": f"Step {step} round {sub_r} reader analysis"},
                )
                self.assertEqual(c_resp.status_code, 200)

        # Direct two_stage Stage 1
        self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={"mode": "direct", "direct_style": "two_stage", "direct_stage_unlocked": False},
        )
        d1_resp = self.client.post(
            f"/api/papers/{self.paper_id}/session/start",
            json={"direct_stage": 1},
        )
        self.assertEqual(d1_resp.status_code, 200)
        d1_events = _parse_sse_events(d1_resp.text)
        self.assertTrue(d1_events[0]["spoiler_locked"])

        # Hard physical anti-spoiler assertion: 0 bytes of Discussion sentinel across ALL requests
        self.assertGreaterEqual(len(self.captured_requests), 13)
        for idx, req in enumerate(self.captured_requests):
            self.assertNotIn(
                SENTINEL_DISCUSSION,
                req["raw"],
                f"SPOILER LEAK detected in captured LLM request #{idx}!",
            )

    def test_02_step5_multimodal_vision_routing_and_discussion_page_guard(self) -> None:
        self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={"mode": "coach", "current_step": 5, "sub_round": 1},
        )
        self.captured_requests.clear()

        # Pass Results figure page 3 AND Discussion page 5 (page 5 must be physically filtered out!)
        resp = self.client.post(
            f"/api/papers/{self.paper_id}/session/chat",
            json={
                "message": "请结合 Figure 1 帮我核查效应量是否稳健",
                "attached_figure_pages": [3, 5],
            },
        )
        self.assertEqual(resp.status_code, 200)
        events = _parse_sse_events(resp.text)
        meta = events[0]
        self.assertEqual(meta["type"], "meta")
        self.assertEqual(meta["provider_id"], self.vision_id)
        self.assertEqual(meta["attached_figure_pages"], [3])

        self.assertEqual(len(self.captured_requests), 1)
        req = self.captured_requests[0]
        self.assertEqual(req["host"], "vision.mock")
        self.assertNotIn(SENTINEL_DISCUSSION, req["raw"])

        # Confirm base64 PNG data URI is present in user message content parts
        user_msg = req["json"]["messages"][-1]
        self.assertIsInstance(user_msg["content"], list)
        img_parts = [p for p in user_msg["content"] if p.get("type") == "image_url"]
        self.assertEqual(len(img_parts), 1)
        self.assertTrue(img_parts[0]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_03_step6_unlocks_discussion_and_injects_cross_step_thread_notes(self) -> None:
        # Leave Step 3 gap note & Step 5 independent conclusion
        self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={"mode": "coach", "current_step": 3},
        )
        self.client.post(
            f"/api/papers/{self.paper_id}/session/chat",
            json={"message": "GAP_MISMATCH_ALPHA: 引言讲广谱神经修复但实验仅测单一小鼠品系"},
        )
        self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={"mode": "coach", "current_step": 5},
        )
        self.client.post(
            f"/api/papers/{self.paper_id}/session/chat",
            json={"message": "STEP5_CLAIM_BETA: 仅支持短期小鼠 E4 亚群激活，不支持广谱临床生物标志物"},
        )

        # Advance to Step 6 -> Discussion unlocked!
        self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={"mode": "coach", "current_step": 6},
        )
        self.captured_requests.clear()

        resp = self.client.post(
            f"/api/papers/{self.paper_id}/session/chat",
            json={"message": "作者在讨论第5页过度外推为通用临床标志物"},
        )
        self.assertEqual(resp.status_code, 200)
        events = _parse_sse_events(resp.text)
        self.assertFalse(events[0]["spoiler_locked"])

        req_raw = self.captured_requests[0]["raw"]
        self.assertIn(SENTINEL_DISCUSSION, req_raw)
        self.assertIn("GAP_MISMATCH_ALPHA", req_raw)
        self.assertIn("STEP5_CLAIM_BETA", req_raw)

    def test_04_step4_step7_subrounds_checklist_verdict_persistence_and_reset(self) -> None:
        # Update Step 4 checklist & move to Round 2
        p1 = self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={
                "current_step": 4,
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
                        "locator": "p.2 GEO GSE999999",
                        "note": "公共库已开放",
                    },
                ],
            },
        )
        self.assertEqual(p1.status_code, 200)
        s1 = p1.json()
        self.assertEqual(s1["current_step"], 4)
        self.assertEqual(s1["sub_round"], 2)

        # Update Step 7 checklist + final_verdict
        p2 = self.client.patch(
            f"/api/papers/{self.paper_id}/session",
            json={
                "current_step": 7,
                "sub_round": 2,
                "checklist_updates": [
                    {
                        "id": "s7_funding_coi",
                        "checked": True,
                        "locator": "p.6 Patent US-12345",
                        "note": "存在商业试剂专利关联",
                    }
                ],
                "final_verdict": "中等机制证据（动物+类器官），临床外推可信度偏低。",
            },
        )
        self.assertEqual(p2.status_code, 200)

        # Verify session.json persisted on disk and reloaded via GET
        session_file = self.tmpdir / "papers" / self.paper_id / "session.json"
        self.assertTrue(session_file.is_file())
        got = self.client.get(f"/api/papers/{self.paper_id}/session")
        self.assertEqual(got.status_code, 200)
        g_json = got.json()
        self.assertEqual(g_json["final_verdict"], "中等机制证据（动物+类器官），临床外推可信度偏低。")
        chk_map = {c["id"]: c for c in g_json["checklist"]}
        self.assertTrue(chk_map["s4_power"]["checked"])
        self.assertEqual(chk_map["s4_power"]["locator"], "p.2 Methods 未见")
        self.assertTrue(chk_map["s7_funding_coi"]["checked"])

        # Reset session
        r_resp = self.client.post(f"/api/papers/{self.paper_id}/session/reset")
        self.assertEqual(r_resp.status_code, 200)
        r_json = r_resp.json()
        self.assertEqual(r_json["current_step"], 1)
        self.assertEqual(r_json["messages"], [])
        self.assertEqual(r_json["final_verdict"], "")


if __name__ == "__main__":
    unittest.main()
