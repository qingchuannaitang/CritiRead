"""Baidu PaddleOCR (AI Studio Layout-Parsing & local PaddleX) adapter with auto-pagination."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.schemas.ocr import OcrEngineConfig
from app.services.ocr_adapters.base import (
    ExtractedFigureAsset,
    OcrPageMarkdown,
    OcrParseResult,
    OcrProviderError,
    build_auth_headers,
    build_http_error,
    build_network_error,
    get_pdf_page_count,
    make_http_client,
    make_ocr_ping_png_bytes,
    redact_secret,
    slice_pdf_batches,
)

_PASSTHROUGH_PADDLE_OPTIONS = (
    "useDocOrientationClassify",
    "useDocUnwarping",
    "useTableRecognition",
    "useFormulaRecognition",
    "useChartRecognition",
    "useRegionDetection",
)


def _parse_paddle_batch_results(
    data: Dict[str, Any],
    start_page_1based: int,
    batch_len: int,
) -> Tuple[List[OcrPageMarkdown], List[ExtractedFigureAsset]]:
    result_obj = data.get("result")
    if not isinstance(result_obj, dict):
        result_obj = data
    raw_items = result_obj.get("layoutParsingResults") or []
    if not isinstance(raw_items, list):
        raw_items = []

    pages: List[OcrPageMarkdown] = []
    figures: List[ExtractedFigureAsset] = []

    for offset in range(batch_len):
        pnum = start_page_1based + offset
        item = raw_items[offset] if offset < len(raw_items) else {}
        if not isinstance(item, dict):
            pages.append(OcrPageMarkdown(page_num=pnum, markdown=""))
            continue

        md_obj = item.get("markdown")
        if isinstance(md_obj, dict):
            md_text = str(md_obj.get("text") or "").strip()
            images_dict = md_obj.get("images")
            if isinstance(images_dict, dict):
                for raw_img_path, raw_b64 in images_dict.items():
                    if not isinstance(raw_b64, str) or not raw_b64.strip():
                        continue
                    try:
                        b64_clean = raw_b64.split(",", 1)[-1].strip()
                        img_bytes = base64.b64decode(b64_clean, validate=False)
                        if not img_bytes:
                            continue
                        leaf = Path(str(raw_img_path)).name or f"page{pnum}_fig.png"
                        safe_name = f"p{pnum}_{leaf}"
                        figures.append(
                            ExtractedFigureAsset(
                                filename=safe_name,
                                page_num=pnum,
                                content_bytes=img_bytes,
                            )
                        )
                    except Exception:
                        continue
        elif isinstance(md_obj, str):
            md_text = md_obj.strip()
        else:
            md_text = ""

        pages.append(OcrPageMarkdown(page_num=pnum, markdown=md_text))

    return pages, figures


class PaddleOcrAdapter:
    """Adapter for Baidu PaddleOCR / AI Studio `/layout-parsing` & local PaddleX."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._transport = transport

    def _check_paddle_envelope(
        self, engine: OcrEngineConfig, status_code: int, data: Any
    ) -> Dict[str, Any]:
        if not isinstance(data, dict):
            raise OcrProviderError(
                engine_id=engine.id,
                status_code=status_code,
                message=f"[{engine.name}] PaddleOCR 响应不是合法 JSON 对象",
                retryable=False,
            )
        err_code = data.get("errorCode")
        if err_code not in (0, None):
            err_msg = str(data.get("errorMsg") or f"errorCode={err_code}")
            is_auth = err_code in (401, 403) or "token" in err_msg.lower() or "auth" in err_msg.lower()
            raise OcrProviderError(
                engine_id=engine.id,
                status_code=401 if is_auth else status_code,
                message=redact_secret(
                    f"[{engine.name}] PaddleOCR 接口报错：{err_msg}", engine.api_key
                ),
                retryable=not is_auth and err_code not in (400, 404),
            )
        return data

    async def parse_pdf(
        self,
        engine: OcrEngineConfig,
        pdf_bytes: bytes,
        filename: str = "document.pdf",
        timeout: float = 120.0,
    ) -> OcrParseResult:
        del filename
        total_pages = get_pdf_page_count(pdf_bytes)
        batch_limit = int(engine.extra_options.get("max_pages_per_batch", 20))
        batches = slice_pdf_batches(pdf_bytes, max_pages_per_batch=batch_limit)

        headers = {"Content-Type": "application/json", **build_auth_headers(engine)}
        extra_body = {
            k: engine.extra_options[k]
            for k in _PASSTHROUGH_PADDLE_OPTIONS
            if k in engine.extra_options
        }

        all_pages: List[OcrPageMarkdown] = []
        all_figures: List[ExtractedFigureAsset] = []

        try:
            async with make_http_client(timeout, engine.api_url, self._transport) as client:
                for start_p, end_p, sub_pdf_bytes in batches:
                    batch_len = end_p - start_p + 1
                    pure_b64 = base64.b64encode(sub_pdf_bytes).decode("ascii")
                    payload: Dict[str, Any] = {
                        "file": pure_b64,
                        "fileType": 0,  # 0 = PDF
                        **extra_body,
                    }
                    resp = await client.post(engine.api_url, headers=headers, json=payload)
                    if resp.status_code >= 400:
                        raise build_http_error(engine, resp.status_code, resp.content)

                    checked = self._check_paddle_envelope(engine, resp.status_code, resp.json())
                    b_pages, b_figs = _parse_paddle_batch_results(checked, start_p, batch_len)
                    all_pages.extend(b_pages)
                    all_figures.extend(b_figs)
        except OcrProviderError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise build_network_error(engine, exc) from exc

        all_pages.sort(key=lambda item: item.page_num)
        if len(all_pages) < total_pages:
            seen = {p.page_num for p in all_pages}
            for pnum in range(1, total_pages + 1):
                if pnum not in seen:
                    all_pages.append(OcrPageMarkdown(page_num=pnum, markdown=""))
            all_pages.sort(key=lambda item: item.page_num)

        full_md = "\n\n".join(p.markdown for p in all_pages if p.markdown).strip()
        return OcrParseResult(
            pages=all_pages,
            full_markdown=full_md,
            extracted_figures=all_figures,
            engine_id=engine.id,
            engine_name=engine.name,
            provider_type="paddle_ocr",
        )

    async def test_engine(
        self, engine: OcrEngineConfig, timeout: float = 25.0
    ) -> str:
        png_bytes = make_ocr_ping_png_bytes()
        pure_b64 = base64.b64encode(png_bytes).decode("ascii")
        headers = {"Content-Type": "application/json", **build_auth_headers(engine)}
        payload = {
            "file": pure_b64,
            "fileType": 1,  # 1 = Image ping
        }
        try:
            async with make_http_client(timeout, engine.api_url, self._transport) as client:
                resp = await client.post(engine.api_url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise build_http_error(engine, resp.status_code, resp.content)
                checked = self._check_paddle_envelope(engine, resp.status_code, resp.json())
        except OcrProviderError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise build_network_error(engine, exc) from exc

        b_pages, _ = _parse_paddle_batch_results(checked, 1, 1)
        snippet = b_pages[0].markdown[:80] if b_pages and b_pages[0].markdown else ""
        return f"PaddleOCR 连通成功{f'（识别：{snippet}）' if snippet else ''}"
