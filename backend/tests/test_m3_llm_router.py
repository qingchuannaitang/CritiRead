"""Offline Milestone 3 unit tests: 3 protocols, vision, SSE, fallback, CRUD/masking, CORS PUT."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

import httpx
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.schemas.provider import ProviderCreate, RoutingConfig  # noqa: E402
from app.services.llm_router import (  # noqa: E402
    LLMProviderError,
    LLMRouter,
    ThinkTagFilter,
    get_llm_router,
)
from app.services.provider_store import ProviderStore, get_provider_store  # noqa: E402

REAL_PROVIDERS_FILE = BACKEND_ROOT / "data" / "providers.json"
REAL_PROVIDERS_EXISTED_AT_IMPORT = REAL_PROVIDERS_FILE.exists()

# Minimal valid 1x1 PNG header bytes for vision tests
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
)
TINY_PNG_B64 = base64.b64encode(TINY_PNG).decode("ascii")


class M3LLMRouterAndSettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m3_test_"))
        self.store = ProviderStore(self.tmpdir / "providers.json")

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _add_provider(self, **kwargs: Any) -> str:
        defaults = {
            "name": "Test Provider",
            "protocol": "openai_compatible",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-secret-1234567890abcd",
            "model": "test-model",
            "supports_vision": True,
            "enabled": True,
        }
        defaults.update(kwargs)
        resp = self.store.create(ProviderCreate(**defaults))
        return resp.providers[-1].id

    # 1. Gemini non-stream: path, x-goog-api-key header, systemInstruction, inline_data, skip thought
    def test_01_gemini_non_stream_multimodal_and_thought_skip(self) -> None:
        captured: Dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["path"] = request.url.path
            captured["query"] = str(request.url.query)
            captured["api_key_header"] = request.headers.get("x-goog-api-key")
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "hidden chain of thought", "thought": True},
                                    {"text": "Final Gemini Answer"},
                                ]
                            }
                        }
                    ]
                },
            )

        self._add_provider(
            name="Gemini",
            protocol="gemini",
            base_url="https://generativelanguage.googleapis.com",
            api_key="AIzaSyTestGeminiKey9988",
            model="gemini-2.5-flash",
            supports_vision=True,
        )
        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))
        result = asyncio.run(
            router.complete(
                [
                    {"role": "system", "content": "Be critical."},
                    {"role": "user", "content": "Inspect figure 1"},
                ],
                images=[TINY_PNG],
            )
        )

        self.assertEqual(captured["path"], "/v1beta/models/gemini-2.5-flash:generateContent")
        self.assertEqual(captured["api_key_header"], "AIzaSyTestGeminiKey9988")
        self.assertNotIn("AIzaSyTestGeminiKey9988", captured["query"])
        self.assertEqual(
            captured["body"]["systemInstruction"], {"parts": [{"text": "Be critical."}]}
        )
        user_parts = captured["body"]["contents"][0]["parts"]
        self.assertEqual(
            user_parts[1],
            {"inline_data": {"mime_type": "image/png", "data": TINY_PNG_B64}},
        )
        self.assertEqual(result.text, "Final Gemini Answer")
        self.assertEqual(result.reasoning, "hidden chain of thought")
        self.assertFalse(result.used_fallback)

    # 2. Gemini SSE stream
    def test_02_gemini_stream_sse(self) -> None:
        captured: Dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["path"] = request.url.path
            captured["query"] = request.url.query.decode("utf-8")
            sse_body = (
                'data: {"candidates":[{"content":{"parts":[{"text":"hidden","thought":true},{"text":"Hello "}]}}]}\n\n'
                'data: {"candidates":[{"content":{"parts":[{"text":"Gemini!"}]}}]}\n\n'
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse_body.encode("utf-8"),
            )

        self._add_provider(
            name="Gemini",
            protocol="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key="AIzaSyStreamKey1234",
            model="gemini-2.5-flash",
        )
        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))

        async def collect() -> List[Dict[str, Any]]:
            return [
                ev
                async for ev in router.stream([{"role": "user", "content": "Hi"}])
            ]

        events = asyncio.run(collect())
        self.assertIn(":streamGenerateContent", captured["path"])
        self.assertIn("alt=sse", captured["query"])
        self.assertEqual(events[0]["type"], "meta")
        self.assertFalse(events[0]["used_fallback"])
        deltas = "".join(e["text"] for e in events if e["type"] == "delta")
        self.assertEqual(deltas, "Hello Gemini!")
        self.assertEqual(events[-1]["type"], "done")

    # 3. Anthropic non-stream
    def test_03_anthropic_non_stream_multimodal(self) -> None:
        captured: Dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["path"] = request.url.path
            captured["x_api_key"] = request.headers.get("x-api-key")
            captured["version"] = request.headers.get("anthropic-version")
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "content": [
                        {"type": "thinking", "thinking": "checking controls"},
                        {"type": "text", "text": "Claude verdict"},
                    ]
                },
            )

        self._add_provider(
            name="Claude",
            protocol="anthropic",
            base_url="https://api.anthropic.com",
            api_key="sk-ant-test-99990000",
            model="claude-sonnet-4-5",
            supports_vision=True,
        )
        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))
        result = asyncio.run(
            router.complete(
                [
                    {"role": "system", "content": "Act as reviewer."},
                    {"role": "user", "content": "Check table"},
                ],
                images=[TINY_PNG],
            )
        )

        self.assertEqual(captured["path"], "/v1/messages")
        self.assertEqual(captured["x_api_key"], "sk-ant-test-99990000")
        self.assertEqual(captured["version"], "2023-06-01")
        self.assertEqual(captured["body"]["system"], "Act as reviewer.")
        blocks = captured["body"]["messages"][0]["content"]
        self.assertEqual(
            blocks[1],
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": TINY_PNG_B64,
                },
            },
        )
        self.assertEqual(result.text, "Claude verdict")
        self.assertEqual(result.reasoning, "checking controls")

    # 4. Anthropic SSE stream
    def test_04_anthropic_stream_sse(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            sse_body = (
                'event: message_start\n'
                'data: {"type":"message_start","message":{"id":"msg_1"}}\n\n'
                'event: content_block_delta\n'
                'data: {"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"secret"}}\n\n'
                'event: content_block_delta\n'
                'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Part 1 "}}\n\n'
                'event: content_block_delta\n'
                'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Part 2"}}\n\n'
                'event: message_stop\n'
                'data: {"type":"message_stop"}\n\n'
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse_body.encode("utf-8"),
            )

        self._add_provider(
            name="Claude",
            protocol="anthropic",
            base_url="https://api.anthropic.com",
            api_key="sk-ant-stream-1234",
            model="claude-sonnet-4-5",
        )
        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))

        async def collect() -> List[Dict[str, Any]]:
            return [ev async for ev in router.stream([{"role": "user", "content": "Go"}])]

        events = asyncio.run(collect())
        self.assertEqual(events[0]["type"], "meta")
        self.assertEqual(
            "".join(e["text"] for e in events if e["type"] == "delta"),
            "Part 1 Part 2",
        )
        self.assertEqual(events[-1]["type"], "done")

    # 5. OpenAI-compatible non-stream: Bearer, image_url data URI, reasoning_content & inline <think>
    def test_05_openai_non_stream_reasoning_and_vision(self) -> None:
        captured: Dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["auth"] = request.headers.get("authorization")
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "reasoning_content": "step-by-step deepseek chain",
                                "content": "<think>internal scratch</think>Clean main answer",
                                "extra_unknown_field": {"nested": True},
                            }
                        }
                    ]
                },
            )

        self._add_provider(
            name="DeepSeek",
            protocol="openai_compatible",
            base_url="https://api.deepseek.com/v1",
            api_key="sk-ds-1234567890",
            model="deepseek-reasoner",
            supports_vision=True,
        )
        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))
        result = asyncio.run(
            router.complete([{"role": "user", "content": "Analyze"}], images=[TINY_PNG])
        )

        self.assertEqual(captured["auth"], "Bearer sk-ds-1234567890")
        content_parts = captured["body"]["messages"][0]["content"]
        self.assertEqual(
            content_parts[1],
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{TINY_PNG_B64}"},
            },
        )
        self.assertEqual(result.text, "Clean main answer")
        self.assertEqual(result.reasoning, "step-by-step deepseek chain")

    # 6. OpenAI SSE stream + ThinkTagFilter across split chunks
    def test_06_openai_stream_and_think_tag_filter(self) -> None:
        # Direct unit check on ThinkTagFilter split boundary
        tf = ThinkTagFilter()
        out = tf.feed("<thi") + tf.feed("nk>x</think>ok") + tf.flush()
        self.assertEqual(out, "ok")

        def handler(request: httpx.Request) -> httpx.Response:
            sse_body = (
                'data: {"choices":[{"delta":{"reasoning_content":"ignored thought"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"<thi"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"nk>secret</thi"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"nk>Hello "}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"World"}}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse_body.encode("utf-8"),
            )

        self._add_provider(
            name="DeepSeek",
            protocol="openai_compatible",
            base_url="https://api.deepseek.com/v1",
            api_key="sk-ds-stream",
            model="deepseek-reasoner",
        )
        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))

        async def collect() -> List[Dict[str, Any]]:
            return [ev async for ev in router.stream([{"role": "user", "content": "Hi"}])]

        events = asyncio.run(collect())
        self.assertEqual(events[0]["type"], "meta")
        self.assertEqual(
            "".join(e["text"] for e in events if e["type"] == "delta"),
            "Hello World",
        )
        self.assertEqual(events[-1]["type"], "done")

    # 7. Fallback on 429, 500, ConnectTimeout; NO fallback on 401
    def test_07_fallback_rules_retryable_vs_non_retryable(self) -> None:
        primary_id = self._add_provider(
            name="Primary",
            protocol="openai_compatible",
            base_url="https://primary.test/v1",
            api_key="sk-primary-11111111",
            model="m-primary",
        )
        fallback_id = self._add_provider(
            name="Fallback",
            protocol="openai_compatible",
            base_url="https://fallback.test/v1",
            api_key="sk-fallback-22222222",
            model="m-fallback",
        )
        self.store.set_routing(
            RoutingConfig(chat_provider_id=primary_id, fallback_provider_ids=[fallback_id])
        )

        # Case A: 429 -> fallback succeeds
        def handler_429(request: httpx.Request) -> httpx.Response:
            if "primary.test" in str(request.url):
                return httpx.Response(429, json={"error": {"message": "rate limited"}})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "from fallback 429"}}]}
            )

        res_429 = asyncio.run(
            LLMRouter(self.store, transport=httpx.MockTransport(handler_429)).complete(
                [{"role": "user", "content": "hi"}]
            )
        )
        self.assertTrue(res_429.used_fallback)
        self.assertEqual(res_429.provider_id, fallback_id)
        self.assertEqual(res_429.attempts[0]["status_code"], 429)

        # Case B: 500 -> fallback succeeds
        def handler_500(request: httpx.Request) -> httpx.Response:
            if "primary.test" in str(request.url):
                return httpx.Response(500, json={"error": {"message": "internal error"}})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "from fallback 500"}}]}
            )

        res_500 = asyncio.run(
            LLMRouter(self.store, transport=httpx.MockTransport(handler_500)).complete(
                [{"role": "user", "content": "hi"}]
            )
        )
        self.assertTrue(res_500.used_fallback)
        self.assertEqual(res_500.attempts[0]["status_code"], 500)

        # Case C: ConnectTimeout -> fallback succeeds
        def handler_timeout(request: httpx.Request) -> httpx.Response:
            if "primary.test" in str(request.url):
                raise httpx.ConnectTimeout("timed out connecting")
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "from fallback timeout"}}]}
            )

        res_to = asyncio.run(
            LLMRouter(self.store, transport=httpx.MockTransport(handler_timeout)).complete(
                [{"role": "user", "content": "hi"}]
            )
        )
        self.assertTrue(res_to.used_fallback)
        self.assertEqual(res_to.text, "from fallback timeout")

        # Case D: 401 -> MUST NOT trigger fallback
        fallback_calls = 0

        def handler_401(request: httpx.Request) -> httpx.Response:
            nonlocal fallback_calls
            if "primary.test" in str(request.url):
                return httpx.Response(401, json={"error": {"message": "invalid api key"}})
            fallback_calls += 1
            return httpx.Response(200, json={"choices": [{"message": {"content": "never"}}]})

        with self.assertRaises(LLMProviderError) as ctx:
            asyncio.run(
                LLMRouter(self.store, transport=httpx.MockTransport(handler_401)).complete(
                    [{"role": "user", "content": "hi"}]
                )
            )
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(fallback_calls, 0)

    # 8. Streaming fallback on 503
    def test_08_stream_fallback_on_503(self) -> None:
        p1 = self._add_provider(
            name="Primary",
            base_url="https://p1.test/v1",
            model="m1",
        )
        p2 = self._add_provider(
            name="Backup",
            base_url="https://p2.test/v1",
            model="m2",
        )
        self.store.set_routing(RoutingConfig(chat_provider_id=p1, fallback_provider_ids=[p2]))

        def handler(request: httpx.Request) -> httpx.Response:
            if "p1.test" in str(request.url):
                return httpx.Response(503, json={"error": {"message": "overloaded"}})
            sse = (
                'data: {"choices":[{"delta":{"content":"backup stream ok"}}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse.encode("utf-8"),
            )

        router = LLMRouter(self.store, transport=httpx.MockTransport(handler))

        async def collect() -> List[Dict[str, Any]]:
            return [ev async for ev in router.stream([{"role": "user", "content": "stream"}])]

        events = asyncio.run(collect())
        self.assertEqual(events[0]["type"], "meta")
        self.assertTrue(events[0]["used_fallback"])
        self.assertEqual(events[0]["provider_id"], p2)
        self.assertEqual(events[1]["text"], "backup stream ok")
        self.assertEqual(events[-1]["type"], "done")

    # 9. Vision routing skips non-vision providers
    def test_09_vision_routing_skips_non_vision_providers(self) -> None:
        text_only_id = self._add_provider(
            name="TextOnly",
            base_url="https://textonly.test/v1",
            model="text-m",
            supports_vision=False,
        )
        vis_primary_id = self._add_provider(
            name="VisPrimary",
            base_url="https://vis1.test/v1",
            model="vis-m1",
            supports_vision=True,
        )
        vis_backup_id = self._add_provider(
            name="VisBackup",
            base_url="https://vis2.test/v1",
            model="vis-m2",
            supports_vision=True,
        )
        self.store.set_routing(
            RoutingConfig(
                chat_provider_id=text_only_id,
                vision_provider_id=vis_primary_id,
                fallback_provider_ids=[text_only_id, vis_backup_id],
            )
        )

        called_hosts: List[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            called_hosts.append(request.url.host)
            if request.url.host == "vis1.test":
                return httpx.Response(503, json={"error": {"message": "busy"}})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "vision backup ok"}}]}
            )

        res = asyncio.run(
            LLMRouter(self.store, transport=httpx.MockTransport(handler)).complete(
                [{"role": "user", "content": "describe chart"}],
                images=[TINY_PNG],
            )
        )
        self.assertEqual(called_hosts, ["vis1.test", "vis2.test"])
        self.assertEqual(res.provider_id, vis_backup_id)
        self.assertTrue(res.used_fallback)

    # 10. API CRUD, key masking, key preservation, clear_api_key, 0o600 permissions, DELETE cleanup
    def test_10_settings_api_crud_masking_and_permissions(self) -> None:
        app.dependency_overrides[get_provider_store] = lambda: self.store
        client = TestClient(app)

        secret_key = "sk-test-1234567890a1b2"
        post_resp = client.post(
            "/api/settings/providers",
            json={
                "name": "MyOpenAI",
                "protocol": "openai_compatible",
                "base_url": "https://api.openai.com/v1/",
                "api_key": secret_key,
                "model": "gpt-4o-mini",
                "supports_vision": True,
                "enabled": True,
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertNotIn(secret_key, post_resp.text)
        data = post_resp.json()
        p = data["providers"][0]
        pid = p["id"]
        self.assertNotIn("api_key", p)
        self.assertTrue(p["has_api_key"])
        self.assertEqual(p["api_key_preview"], "sk-...a1b2")
        self.assertEqual(p["base_url"], "https://api.openai.com/v1")

        # File permissions 0o600 on Unix (gracefully skipped on Windows)
        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(self.store.path).st_mode)
            self.assertEqual(mode, 0o600)

        # Update name with blank api_key -> original secret preserved
        put_blank = client.put(
            f"/api/settings/providers/{pid}",
            json={"name": "RenamedOpenAI", "api_key": ""},
        )
        self.assertEqual(put_blank.status_code, 200)
        self.assertEqual(self.store.get(pid).api_key, secret_key)
        self.assertEqual(self.store.get(pid).name, "RenamedOpenAI")

        # Update with masked preview string -> original secret preserved
        put_mask = client.put(
            f"/api/settings/providers/{pid}",
            json={"api_key": "sk-...a1b2"},
        )
        self.assertEqual(put_mask.status_code, 200)
        self.assertEqual(self.store.get(pid).api_key, secret_key)

        # Update with new secret -> replaced
        new_secret = "sk-newkey-abcdef9999"
        put_new = client.put(
            f"/api/settings/providers/{pid}",
            json={"api_key": new_secret},
        )
        self.assertEqual(put_new.status_code, 200)
        self.assertNotIn(new_secret, put_new.text)
        self.assertEqual(self.store.get(pid).api_key, new_secret)
        self.assertEqual(put_new.json()["providers"][0]["api_key_preview"], "sk-...9999")

        # clear_api_key -> emptied
        put_clear = client.put(
            f"/api/settings/providers/{pid}",
            json={"clear_api_key": True},
        )
        self.assertEqual(put_clear.status_code, 200)
        self.assertEqual(self.store.get(pid).api_key, "")
        self.assertFalse(put_clear.json()["providers"][0]["has_api_key"])

        # DELETE removes provider & clears routing references
        del_resp = client.delete(f"/api/settings/providers/{pid}")
        self.assertEqual(del_resp.status_code, 200)
        del_data = del_resp.json()
        self.assertEqual(del_data["providers"], [])
        self.assertIsNone(del_data["routing"]["chat_provider_id"])
        self.assertIsNone(del_data["routing"]["vision_provider_id"])

    # 11. PUT /routing with unknown ID -> 400
    def test_11_routing_unknown_id_returns_400(self) -> None:
        app.dependency_overrides[get_provider_store] = lambda: self.store
        client = TestClient(app)

        resp = client.put(
            "/api/settings/routing",
            json={
                "chat_provider_id": "nonexistent_id",
                "vision_provider_id": None,
                "fallback_provider_ids": [],
            },
        )
        self.assertEqual(resp.status_code, 400)

    # 12. POST /providers/test: draft-only, merged saved+draft, and 401 redaction
    def test_12_test_provider_endpoint_modes_and_401(self) -> None:
        received_auth: List[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            auth = request.headers.get("authorization", "")
            received_auth.append(auth)
            if "bad-secret" in auth:
                return httpx.Response(
                    401,
                    json={"error": {"message": "Rejected key sk-bad-secret-00001111"}},
                )
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "pong"}}]},
            )

        app.dependency_overrides[get_provider_store] = lambda: self.store
        app.dependency_overrides[get_llm_router] = lambda: LLMRouter(
            self.store, transport=httpx.MockTransport(handler)
        )
        client = TestClient(app)

        # A: Draft-only (must NOT persist to store)
        draft_resp = client.post(
            "/api/settings/providers/test",
            json={
                "provider": {
                    "protocol": "openai_compatible",
                    "base_url": "https://draft.test/v1",
                    "api_key": "sk-draft-good-123456",
                    "model": "gpt-4o-mini",
                }
            },
        )
        self.assertEqual(draft_resp.status_code, 200)
        d_json = draft_resp.json()
        self.assertTrue(d_json["ok"])
        self.assertGreaterEqual(d_json["latency_ms"], 0)
        self.assertEqual(d_json["reply"], "pong")
        self.assertEqual(self.store.list_public(), [])

        # B: Saved provider_id + draft with blank api_key -> uses saved secret
        saved_secret = "sk-saved-secret-77778888"
        pid = self._add_provider(
            name="Saved",
            base_url="https://saved.test/v1",
            api_key=saved_secret,
            model="old-model",
        )
        merged_resp = client.post(
            "/api/settings/providers/test",
            json={
                "provider_id": pid,
                "provider": {
                    "protocol": "openai_compatible",
                    "base_url": "https://saved.test/v1",
                    "api_key": "",
                    "model": "new-model-candidate",
                },
            },
        )
        self.assertEqual(merged_resp.status_code, 200)
        self.assertTrue(merged_resp.json()["ok"])
        self.assertEqual(received_auth[-1], f"Bearer {saved_secret}")

        # C: 401 error message readable and redacts secret
        bad_secret = "sk-bad-secret-00001111"
        err_resp = client.post(
            "/api/settings/providers/test",
            json={
                "provider": {
                    "protocol": "openai_compatible",
                    "base_url": "https://authfail.test/v1",
                    "api_key": bad_secret,
                    "model": "gpt-4o-mini",
                }
            },
        )
        self.assertEqual(err_resp.status_code, 200)
        e_json = err_resp.json()
        self.assertFalse(e_json["ok"])
        self.assertEqual(e_json["status_code"], 401)
        self.assertIn("鉴权失败", e_json["error"])
        self.assertNotIn(bad_secret, err_resp.text)

    # 13. CORS preflight OPTIONS allows PUT
    def test_13_cors_options_allows_put(self) -> None:
        client = TestClient(app)
        resp = client.options(
            "/api/settings/routing",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertIn(resp.status_code, (200, 204))
        self.assertEqual(
            resp.headers.get("access-control-allow-origin"),
            "http://localhost:3000",
        )
        self.assertIn(
            "PUT",
            (resp.headers.get("access-control-allow-methods") or "").upper(),
        )

    # 14. Real backend/data/providers.json untouched
    def test_14_real_providers_file_untouched(self) -> None:
        self.assertEqual(REAL_PROVIDERS_FILE.exists(), REAL_PROVIDERS_EXISTED_AT_IMPORT)


if __name__ == "__main__":
    unittest.main()
