"""Zhipu GLM-OCR (MaaS /paas/v4/layout_parsing & self-hosted) adapter with auto-pagination."""

from __future__ import annotations

import base64
import re
from typing import Any, Dict, List, Optional

import httpx

from app.schemas.ocr import OcrEngineConfig
from app.services.ocr_adapters.base import (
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


def _extract_block_text(block: Dict[str, Any]) -> str:
    val = block.get("content")
    if val is None:
        val = block.get("md")
    if val is None:
        val = block.get("text")
    text = str(val or "").strip()
    if not text:
        return ""
    label = str(block.get("label") or block.get("type") or "").lower()
    if label in ("title", "section_header", "header") and not text.startswith("#"):
        return f"## {text}"
    if label in ("formula", "equation") and not text.startswith("$"):
        return f"$$\n{text}\n$$"
    return text


def _parse_glm_batch_pages(
    data: Dict[str, Any],
    batch_len: int,
) -> List[str]:
    """Extract `batch_len` 0-indexed page markdown strings from GLM-OCR layout_parsing response."""
    per_page: Dict[int, List[str]] = {i: [] for i in range(batch_len)}
    populated_from_layout = False

    layout_details = data.get("layout_details")
    if isinstance(layout_details, list) and layout_details:
        # Format A: nested list[list[dict]] where outer index == 0-based page in batch
        if all(isinstance(item, list) for item in layout_details):
            for offset, page_blocks in enumerate(layout_details[:batch_len]):
                pieces = [
                    _extract_block_text(blk)
                    for blk in page_blocks
                    if isinstance(blk, dict)
                ]
                joined = "\n\n".join(p for p in pieces if p)
                if joined:
                    populated_from_layout = True
                per_page[offset].append(joined)
        # Format B: list[dict] (either page dicts or flat block dicts with page_id / page_idx)
        elif all(isinstance(item, dict) for item in layout_details):
            raw_indices: List[int] = []
            for item in layout_details:
                for key in ("page_id", "page_no", "page_num", "page_idx", "page_index"):
                    if isinstance(item.get(key), int):
                        raw_indices.append(int(item[key]))
                        break
            is_one_based = bool(raw_indices) and min(raw_indices) >= 1 and 0 not in raw_indices

            for idx_pos, item in enumerate(layout_details):
                if isinstance(item.get("blocks"), list):
                    p_raw = item.get("page_id", item.get("page_idx", idx_pos))
                    p_idx = (int(p_raw) - 1) if is_one_based else int(p_raw)
                    p_idx = max(0, min(batch_len - 1, p_idx))
                    pieces = [
                        _extract_block_text(b)
                        for b in item["blocks"]
                        if isinstance(b, dict)
                    ]
                    joined = "\n\n".join(p for p in pieces if p)
                    if joined:
                        populated_from_layout = True
                        per_page[p_idx].append(joined)
                else:
                    p_raw = None
                    for key in ("page_id", "page_no", "page_num", "page_idx", "page_index"):
                        if isinstance(item.get(key), int):
                            p_raw = int(item[key])
                            break
                    if p_raw is None:
                        p_idx = min(batch_len - 1, idx_pos)
                    else:
                        p_idx = (p_raw - 1) if is_one_based else p_raw
                        p_idx = max(0, min(batch_len - 1, p_idx))
                    txt = _extract_block_text(item)
                    if txt:
                        populated_from_layout = True
                        per_page[p_idx].append(txt)

    if populated_from_layout:
        return ["\n\n".join(p for p in per_page[i] if p).strip() for i in range(batch_len)]

    # Fallback to md_results (list[str] or combined str)
    md_results = data.get("md_results")
    if isinstance(md_results, list):
        out: List[str] = []
        for i in range(batch_len):
            val = md_results[i] if i < len(md_results) else ""
            out.append(str(val or "").strip())
        return out

    if isinstance(md_results, str) and md_results.strip():
        combined = md_results.strip()
        if batch_len == 1:
            return [combined]
        splits = re.split(r"(?:\f|\n<!--\s*page(?:\s+\d+)?\s*-->\n)", combined)
        if len(splits) == batch_len:
            return [s.strip() for s in splits]
        paras = [p.strip() for p in re.split(r"\n{2,}", combined) if p.strip()]
        if not paras:
            return [combined] + [""] * (batch_len - 1)
        bucket_out = ["" for _ in range(batch_len)]
        for idx, para in enumerate(paras):
            target = min(batch_len - 1, (idx * batch_len) // max(1, len(paras)))
            bucket_out[target] = (
                f"{bucket_out[target]}\n\n{para}".strip() if bucket_out[target] else para
            )
        return bucket_out

    return ["" for _ in range(batch_len)]


class GlmOcrAdapter:
    """Adapter for Zhipu GLM-OCR `/api/paas/v4/layout_parsing`."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._transport = transport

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

        model_name = (engine.model or "glm-ocr").strip()
        headers = {"Content-Type": "application/json", **build_auth_headers(engine)}
        merged_pages: List[OcrPageMarkdown] = []

        try:
            async with make_http_client(timeout, engine.api_url, self._transport) as client:
                for start_p, end_p, sub_pdf_bytes in batches:
                    batch_len = end_p - start_p + 1
                    b64_pdf = base64.b64encode(sub_pdf_bytes).decode("ascii")
                    payload = {
                        "model": model_name,
                        "file": f"data:application/pdf;base64,{b64_pdf}",
                        "start_page_id": 1,
                        "end_page_id": batch_len,
                    }
                    resp = await client.post(engine.api_url, headers=headers, json=payload)
                    if resp.status_code >= 400:
                        raise build_http_error(engine, resp.status_code, resp.content)

                    try:
                        data = resp.json()
                    except Exception as exc:
                        raise OcrProviderError(
                            engine_id=engine.id,
                            status_code=resp.status_code,
                            message=f"[{engine.name}] 返回的不是合法 JSON：{exc}",
                            retryable=False,
                        ) from exc

                    if not isinstance(data, dict):
                        raise OcrProviderError(
                            engine_id=engine.id,
                            status_code=resp.status_code,
                            message=f"[{engine.name}] 响应结构异常",
                            retryable=False,
                        )

                    batch_texts = _parse_glm_batch_pages(data, batch_len)
                    for offset, page_md in enumerate(batch_texts):
                        merged_pages.append(
                            OcrPageMarkdown(
                                page_num=start_p + offset,
                                markdown=page_md,
                            )
                        )
        except OcrProviderError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise build_network_error(engine, exc) from exc

        merged_pages.sort(key=lambda item: item.page_num)
        if len(merged_pages) < total_pages:
            existing_nums = {p.page_num for p in merged_pages}
            for pnum in range(1, total_pages + 1):
                if pnum not in existing_nums:
                    merged_pages.append(OcrPageMarkdown(page_num=pnum, markdown=""))
            merged_pages.sort(key=lambda item: item.page_num)

        full_md = "\n\n".join(p.markdown for p in merged_pages if p.markdown).strip()
        return OcrParseResult(
            pages=merged_pages,
            full_markdown=full_md,
            extracted_figures=[],
            engine_id=engine.id,
            engine_name=engine.name,
            provider_type="glm_ocr",
        )

    async def test_engine(
        self, engine: OcrEngineConfig, timeout: float = 25.0
    ) -> str:
        png_bytes = make_ocr_ping_png_bytes()
        b64_png = base64.b64encode(png_bytes).decode("ascii")
        headers = {"Content-Type": "application/json", **build_auth_headers(engine)}
        payload = {
            "model": (engine.model or "glm-ocr").strip(),
            "file": f"data:image/png;base64,{b64_png}",
        }
        try:
            async with make_http_client(timeout, engine.api_url, self._transport) as client:
                resp = await client.post(engine.api_url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise build_http_error(engine, resp.status_code, resp.content)
                data = resp.json()
        except OcrProviderError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise build_network_error(engine, exc) from exc
        except Exception as exc:
            raise OcrProviderError(
                engine_id=engine.id,
                status_code=200,
                message=redact_secret(f"[{engine.name}] 响应解析异常：{exc}", engine.api_key),
                retryable=False,
            ) from exc

        snippet = ""
        if isinstance(data, dict):
            pages = _parse_glm_batch_pages(data, 1)
            snippet = pages[0][:80] if pages and pages[0] else ""
        return f"GLM-OCR 连通成功{f'（识别：{snippet}）' if snippet else ''}"
