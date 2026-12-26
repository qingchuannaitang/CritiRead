"""Unified multi-engine OCR router with automatic fallback chain and connectivity tests."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx

from app.schemas.ocr import OcrEngineConfig, OcrEngineTestResult
from app.services.ocr_adapters import (
    GlmOcrAdapter,
    MinerUOcrAdapter,
    OcrParseResult,
    OcrProviderError,
    PaddleOcrAdapter,
)
from app.services.ocr_store import OcrStore, get_ocr_store


class OcrRouter:
    """Dispatches PDF layout-parsing across GLM-OCR, MinerU v4, and PaddleOCR with auto-fallback."""

    def __init__(
        self,
        store: OcrStore,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.store = store
        self._glm = GlmOcrAdapter(transport=transport)
        self._mineru = MinerUOcrAdapter(transport=transport)
        self._paddle = PaddleOcrAdapter(transport=transport)

    def _get_adapter(self, engine: OcrEngineConfig):
        if engine.provider_type == "glm_ocr":
            return self._glm
        if engine.provider_type == "mineru":
            return self._mineru
        if engine.provider_type == "paddle_ocr":
            return self._paddle
        raise ValueError(f"不支持的 OCR 引擎类型: {engine.provider_type}")

    def resolve_chain(
        self, preferred_engine_id: Optional[str] = None
    ) -> List[OcrEngineConfig]:
        engines = self.store.list_internal()
        routing = self.store.get_routing()
        by_id = {e.id: e for e in engines}

        ordered: List[OcrEngineConfig] = []
        seen: set[str] = set()

        def _push(eid: Optional[str], allow_disabled_explicit: bool = False) -> None:
            if not eid or eid in seen:
                return
            eng = by_id.get(eid)
            if eng is None:
                return
            if not eng.enabled and not allow_disabled_explicit:
                return
            seen.add(eid)
            ordered.append(eng)

        if preferred_engine_id:
            if preferred_engine_id not in by_id:
                raise OcrProviderError(
                    engine_id=None,
                    status_code=404,
                    message=f"未找到指定的 OCR 引擎：{preferred_engine_id}",
                    retryable=False,
                )
            _push(preferred_engine_id, allow_disabled_explicit=True)

        _push(routing.primary_engine_id)
        for fid in routing.fallback_engine_ids:
            _push(fid)

        if not ordered:
            for e in engines:
                if e.enabled:
                    _push(e.id)
                    break

        if not ordered:
            raise OcrProviderError(
                engine_id=None,
                status_code=400,
                message="尚未配置或启用任何高精度 OCR 引擎，请先在「设置 -> 文档解析 (OCR)」中添加。",
                retryable=False,
            )
        return ordered

    async def parse_pdf(
        self,
        pdf_bytes: bytes,
        *,
        filename: str = "document.pdf",
        preferred_engine_id: Optional[str] = None,
        timeout: float = 120.0,
    ) -> OcrParseResult:
        chain = self.resolve_chain(preferred_engine_id=preferred_engine_id)
        attempts: List[Dict[str, Any]] = []
        last_error: Optional[OcrProviderError] = None

        for idx, engine in enumerate(chain):
            adapter = self._get_adapter(engine)
            try:
                result = await adapter.parse_pdf(
                    engine,
                    pdf_bytes,
                    filename=filename,
                    timeout=timeout,
                )
                result.used_fallback = idx > 0
                result.attempts = list(attempts)
                return result
            except OcrProviderError as exc:
                attempts.append(
                    {
                        "engine_id": engine.id,
                        "engine_name": engine.name,
                        "status_code": exc.status_code,
                        "error": exc.message,
                    }
                )
                last_error = exc
                if not exc.retryable:
                    raise

        summary = "；".join(f"{a['engine_name']}: {a['error']}" for a in attempts)
        raise OcrProviderError(
            engine_id=last_error.engine_id if last_error else None,
            status_code=last_error.status_code if last_error else 502,
            message=f"所有候选 OCR 引擎均调用失败（{summary}）",
            retryable=False,
        )

    async def test_engine(self, engine: OcrEngineConfig) -> OcrEngineTestResult:
        adapter = self._get_adapter(engine)
        started = time.perf_counter()
        try:
            detail = await adapter.test_engine(engine, timeout=25.0)
            latency_ms = max(0, int((time.perf_counter() - started) * 1000))
            return OcrEngineTestResult(
                ok=True,
                latency_ms=latency_ms,
                engine_id=engine.id if engine.id != "__draft__" else None,
                provider_type=engine.provider_type,
                detail=detail,
                error=None,
                status_code=200,
            )
        except OcrProviderError as exc:
            latency_ms = max(0, int((time.perf_counter() - started) * 1000))
            return OcrEngineTestResult(
                ok=False,
                latency_ms=latency_ms,
                engine_id=engine.id if engine.id != "__draft__" else None,
                provider_type=engine.provider_type,
                detail="",
                error=exc.message,
                status_code=exc.status_code,
            )


def get_ocr_router() -> OcrRouter:
    return OcrRouter(get_ocr_store())
