"""Shared dataclasses, error helpers, PDF batch slicer, and HTTP client builders for OCR adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any, Dict, List, Optional, Tuple
import urllib.parse

import httpx
import pymupdf

from app.schemas.ocr import OcrEngineConfig, OcrProviderType


class OcrProviderError(Exception):
    def __init__(
        self,
        *,
        engine_id: Optional[str],
        status_code: Optional[int],
        message: str,
        retryable: bool,
    ) -> None:
        super().__init__(message)
        self.engine_id = engine_id
        self.status_code = status_code
        self.message = message
        self.retryable = retryable


@dataclass
class ExtractedFigureAsset:
    filename: str
    page_num: Optional[int]
    content_bytes: bytes


@dataclass
class OcrPageMarkdown:
    page_num: int
    markdown: str


@dataclass
class OcrParseResult:
    pages: List[OcrPageMarkdown]
    full_markdown: str
    extracted_figures: List[ExtractedFigureAsset]
    engine_id: str
    engine_name: str
    provider_type: OcrProviderType
    used_fallback: bool = False
    attempts: List[Dict[str, Any]] = field(default_factory=list)


def redact_secret(text: str, secret: str) -> str:
    cleaned = (secret or "").strip()
    if not cleaned:
        return text
    return text.replace(cleaned, "***")


def build_auth_headers(engine: OcrEngineConfig) -> Dict[str, str]:
    scheme = engine.auth_scheme
    key = (engine.api_key or "").strip()
    if scheme == "none" or not key:
        return {}
    if scheme == "token":
        return {"Authorization": f"token {key}"}
    return {"Authorization": f"Bearer {key}"}


def make_http_client(
    timeout: float,
    url: str,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> httpx.AsyncClient:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    is_loopback = host in ("localhost", "127.0.0.1", "::1")
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout),
        trust_env=not is_loopback,
        follow_redirects=True,
        transport=transport,
    )


def extract_error_detail(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return ""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])[:300]
            if isinstance(err, str) and err:
                return err[:300]
            for k in ("msg", "errorMsg", "message", "detail"):
                if parsed.get(k):
                    return str(parsed[k])[:300]
    except Exception:
        pass
    return text[:300]


def build_http_error(
    engine: OcrEngineConfig, status_code: int, raw_body: bytes
) -> OcrProviderError:
    detail = extract_error_detail(raw_body)
    retryable = status_code == 429 or 500 <= status_code <= 599

    if status_code in (401, 403):
        prefix = f"[{engine.name}] 鉴权失败（HTTP {status_code}）：API Key / Token 无效或无权限"
    elif status_code == 404:
        prefix = f"[{engine.name}] 接口地址或模型名无效（HTTP 404）"
    elif status_code == 429:
        prefix = f"[{engine.name}] 请求频率受限或额度不足（HTTP 429）"
    elif 500 <= status_code <= 599:
        prefix = f"[{engine.name}] OCR 服务端异常（HTTP {status_code}）"
    else:
        prefix = f"[{engine.name}] OCR 请求失败（HTTP {status_code}）"

    msg = f"{prefix}：{detail}" if detail else prefix
    return OcrProviderError(
        engine_id=engine.id,
        status_code=status_code,
        message=redact_secret(msg, engine.api_key),
        retryable=retryable,
    )


def build_network_error(engine: OcrEngineConfig, exc: Exception) -> OcrProviderError:
    if isinstance(exc, httpx.TimeoutException):
        prefix = f"[{engine.name}] OCR 请求超时"
    else:
        prefix = f"[{engine.name}] 无法连接到 OCR 服务地址"
    detail = str(exc).strip()[:280]
    msg = f"{prefix}：{detail}" if detail else prefix
    return OcrProviderError(
        engine_id=engine.id,
        status_code=None,
        message=redact_secret(msg, engine.api_key),
        retryable=True,
    )


def get_pdf_page_count(pdf_bytes: bytes) -> int:
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        return len(doc)


def slice_pdf_batches(
    pdf_bytes: bytes, max_pages_per_batch: int = 20
) -> List[Tuple[int, int, bytes]]:
    """Split a PDF into 1-based (start_page, end_page, sub_pdf_bytes) batches."""
    batch_limit = max(1, min(100, int(max_pages_per_batch or 20)))
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as src:
        total = len(src)
        if total <= 0:
            raise ValueError("PDF 文档不包含任何页面")
        if total <= batch_limit:
            return [(1, total, pdf_bytes)]

        batches: List[Tuple[int, int, bytes]] = []
        for start_idx in range(0, total, batch_limit):
            end_idx = min(total - 1, start_idx + batch_limit - 1)
            with pymupdf.open() as sub:
                sub.insert_pdf(src, from_page=start_idx, to_page=end_idx)
                sub_bytes = sub.tobytes()
            batches.append((start_idx + 1, end_idx + 1, sub_bytes))
        return batches


def make_ocr_ping_png_bytes() -> bytes:
    """Render a minimal 1-page PNG image containing 'CritiRead OCR Ping' via PyMuPDF."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=320, height=110)
        page.insert_text((22, 62), "CritiRead OCR Ping", fontsize=18)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
        return pix.tobytes("png")
