"""MinerU Cloud v4 async 4-step pipeline adapter (presigned upload -> poll -> ZIP extract)."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import zipfile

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
    redact_secret,
)

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _format_content_list_item(item: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """Format a single MinerU content_list.json item into Markdown, returning (md_text, ref_img_leaf)."""
    btype = str(item.get("type") or "text").lower()

    if btype in ("text", "title"):
        txt = str(item.get("text") or "").strip()
        if not txt:
            return "", None
        level = item.get("text_level")
        if btype == "title" or (isinstance(level, int) and level >= 1):
            lvl = max(1, min(6, int(level) if isinstance(level, int) else 2))
            if not txt.startswith("#"):
                return f"{'#' * lvl} {txt}", None
        return txt, None

    if btype in ("equation", "interline_equation"):
        eq = str(item.get("text") or item.get("latex") or "").strip()
        if not eq:
            return "", None
        return eq if eq.startswith("$") else f"$$\n{eq}\n$$", None

    if btype == "table":
        captions = item.get("table_caption") or []
        footnotes = item.get("table_footnote") or []
        body = str(item.get("table_body") or item.get("text") or "").strip()
        parts: List[str] = []
        if isinstance(captions, list) and captions:
            parts.append(" ".join(str(c).strip() for c in captions if str(c).strip()))
        if body:
            parts.append(body)
        if isinstance(footnotes, list) and footnotes:
            parts.append(" ".join(str(f).strip() for f in footnotes if str(f).strip()))
        return "\n\n".join(p for p in parts if p), None

    if btype in ("image", "figure"):
        img_path = str(item.get("img_path") or "").strip()
        leaf = Path(img_path).name if img_path else None
        captions = item.get("image_caption") or item.get("img_caption") or []
        cap_str = (
            " ".join(str(c).strip() for c in captions if str(c).strip())
            if isinstance(captions, list)
            else str(captions or "").strip()
        )
        pieces: List[str] = []
        if leaf:
            pieces.append(f"![{cap_str or leaf}](extracted_figures/{leaf})")
        if cap_str:
            pieces.append(cap_str)
        return "\n".join(pieces), leaf

    fallback = str(item.get("text") or item.get("content") or "").strip()
    return fallback, None


def _unpack_mineru_zip(
    zip_bytes: bytes,
    total_pages: int,
) -> Tuple[List[OcrPageMarkdown], str, List[ExtractedFigureAsset]]:
    page_buckets: Dict[int, List[str]] = {p: [] for p in range(1, total_pages + 1)}
    img_page_map: Dict[str, int] = {}
    raw_images: Dict[str, bytes] = {}
    md_files: List[Tuple[str, str]] = []
    content_list_items: Optional[List[Dict[str, Any]]] = None
    middle_json_obj: Optional[Dict[str, Any]] = None

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if info.file_size > 50 * 1024 * 1024:
                continue
            norm_name = info.filename.replace("\\", "/").lstrip("/")
            if ".." in Path(norm_name).parts:
                continue
            leaf = Path(norm_name).name
            suffix = Path(leaf).suffix.lower()

            raw_member = zf.read(info)
            if suffix in _IMAGE_EXTS:
                raw_images[leaf] = raw_member
            elif suffix == ".md":
                md_files.append((leaf, raw_member.decode("utf-8", errors="replace")))
            elif suffix == ".json":
                lower_leaf = leaf.lower()
                if "content_list" in lower_leaf:
                    try:
                        parsed = json.loads(raw_member.decode("utf-8", errors="replace"))
                        if isinstance(parsed, list):
                            content_list_items = [x for x in parsed if isinstance(x, dict)]
                    except Exception:
                        pass
                elif lower_leaf == "middle.json" or lower_leaf.endswith("_middle.json"):
                    try:
                        parsed_mid = json.loads(raw_member.decode("utf-8", errors="replace"))
                        if isinstance(parsed_mid, dict):
                            middle_json_obj = parsed_mid
                    except Exception:
                        pass

    populated_pages = False
    if content_list_items:
        for item in content_list_items:
            p_idx = item.get("page_idx", 0)
            p_num = int(p_idx) + 1 if isinstance(p_idx, int) else 1
            p_num = max(1, min(total_pages, p_num))
            formatted, img_leaf = _format_content_list_item(item)
            if img_leaf:
                img_page_map[img_leaf] = p_num
            if formatted:
                populated_pages = True
                page_buckets[p_num].append(formatted)
    elif middle_json_obj and isinstance(middle_json_obj.get("pdf_info"), list):
        for offset, page_obj in enumerate(middle_json_obj["pdf_info"][:total_pages]):
            if not isinstance(page_obj, dict):
                continue
            p_num = offset + 1
            blocks = page_obj.get("preproc_blocks") or page_obj.get("para_blocks") or []
            for blk in blocks:
                if not isinstance(blk, dict):
                    continue
                lines = blk.get("lines") or []
                spans_txt = " ".join(
                    str(sp.get("content") or "")
                    for ln in lines
                    if isinstance(ln, dict)
                    for sp in (ln.get("spans") or [])
                    if isinstance(sp, dict)
                ).strip()
                if spans_txt:
                    populated_pages = True
                    page_buckets[p_num].append(spans_txt)

    full_md = ""
    if md_files:
        md_files.sort(key=lambda pair: (0 if pair[0].lower() == "full.md" else 1, -len(pair[1])))
        full_md = md_files[0][1].strip()

    if not populated_pages and full_md:
        if total_pages == 1:
            page_buckets[1].append(full_md)
        else:
            paras = [p.strip() for p in re.split(r"\n{2,}", full_md) if p.strip()]
            for idx, para in enumerate(paras):
                p_num = min(total_pages, 1 + (idx * total_pages) // max(1, len(paras)))
                page_buckets[p_num].append(para)

    pages_out = [
        OcrPageMarkdown(
            page_num=p,
            markdown="\n\n".join(chunk for chunk in page_buckets[p] if chunk).strip(),
        )
        for p in range(1, total_pages + 1)
    ]
    if not full_md:
        full_md = "\n\n".join(p.markdown for p in pages_out if p.markdown).strip()

    figures_out = [
        ExtractedFigureAsset(
            filename=leaf_name,
            page_num=img_page_map.get(leaf_name),
            content_bytes=img_bytes,
        )
        for leaf_name, img_bytes in sorted(raw_images.items())
    ]
    return pages_out, full_md, figures_out


class MinerUOcrAdapter:
    """Adapter for MinerU Official Cloud v4 API (`https://mineru.net/api/v4`)."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._transport = transport

    def _check_mineru_envelope(
        self, engine: OcrEngineConfig, status_code: int, payload: Any
    ) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise OcrProviderError(
                engine_id=engine.id,
                status_code=status_code,
                message=f"[{engine.name}] MinerU 返回结构不是 JSON 对象",
                retryable=False,
            )
        code = payload.get("code")
        if code not in (0, 200, None):
            msg = str(payload.get("msg") or payload.get("message") or f"code={code}")
            is_auth = code in (401, 403, -401, -403) or "token" in msg.lower() or "auth" in msg.lower()
            raise OcrProviderError(
                engine_id=engine.id,
                status_code=401 if is_auth else status_code,
                message=redact_secret(f"[{engine.name}] MinerU 接口报错：{msg}", engine.api_key),
                retryable=not is_auth and code not in (400, 404),
            )
        return payload

    async def parse_pdf(
        self,
        engine: OcrEngineConfig,
        pdf_bytes: bytes,
        filename: str = "document.pdf",
        timeout: float = 120.0,
    ) -> OcrParseResult:
        total_pages = get_pdf_page_count(pdf_bytes)
        base_url = engine.api_url.rstrip("/")
        auth_headers = build_auth_headers(engine)
        json_auth_headers = {"Content-Type": "application/json", **auth_headers}

        poll_interval = max(0.005, float(engine.extra_options.get("poll_interval_sec", 2.0)))
        max_wait = max(1.0, float(engine.extra_options.get("max_wait_sec", 180.0)))

        try:
            # Step 1: Request presigned upload URL
            batch_req_url = f"{base_url}/file-urls/batch"
            apply_body = {
                "enable_formula": bool(engine.extra_options.get("enable_formula", True)),
                "enable_table": bool(engine.extra_options.get("enable_table", True)),
                "language": str(engine.extra_options.get("language", "ch")),
                "files": [
                    {
                        "name": Path(filename or "document.pdf").name or "document.pdf",
                        "is_ocr": True,
                    }
                ],
            }
            async with make_http_client(timeout, batch_req_url, self._transport) as client:
                r1 = await client.post(batch_req_url, headers=json_auth_headers, json=apply_body)
                if r1.status_code >= 400:
                    raise build_http_error(engine, r1.status_code, r1.content)
                env1 = self._check_mineru_envelope(engine, r1.status_code, r1.json())
                data1 = env1.get("data") or {}
                batch_id = str(data1.get("batch_id") or "").strip()
                urls = data1.get("file_urls") or data1.get("urls") or []
                if not batch_id or not urls:
                    raise OcrProviderError(
                        engine_id=engine.id,
                        status_code=r1.status_code,
                        message=f"[{engine.name}] MinerU 未返回有效的 batch_id 或上传地址",
                        retryable=False,
                    )
                presigned_url = str(urls[0]).strip()

            # Step 2: PUT raw PDF bytes to presigned URL WITHOUT Authorization header
            async with make_http_client(timeout, presigned_url, self._transport) as put_client:
                r2 = await put_client.put(presigned_url, content=pdf_bytes, headers={})
                if r2.status_code >= 400:
                    raise build_http_error(engine, r2.status_code, r2.content)

            # Step 3: Poll batch extraction status until state == 'done'
            poll_url = f"{base_url}/extract-results/batch/{batch_id}"
            deadline = time.monotonic() + max_wait
            full_zip_url = ""

            async with make_http_client(timeout, poll_url, self._transport) as poll_client:
                while True:
                    r3 = await poll_client.get(poll_url, headers=auth_headers)
                    if r3.status_code >= 400:
                        raise build_http_error(engine, r3.status_code, r3.content)
                    env3 = self._check_mineru_envelope(engine, r3.status_code, r3.json())
                    data3 = env3.get("data") or {}
                    results_list = (
                        data3.get("extract_result")
                        or data3.get("extract_results")
                        or []
                    )
                    if isinstance(results_list, dict):
                        results_list = [results_list]

                    if results_list and isinstance(results_list[0], dict):
                        item0 = results_list[0]
                        state = str(item0.get("state") or "").lower()
                        if state == "done":
                            full_zip_url = str(item0.get("full_zip_url") or "").strip()
                            if not full_zip_url:
                                raise OcrProviderError(
                                    engine_id=engine.id,
                                    status_code=200,
                                    message=f"[{engine.name}] MinerU 状态已完成但缺少 full_zip_url",
                                    retryable=True,
                                )
                            break
                        if state in ("failed", "error"):
                            err_msg = str(item0.get("err_msg") or "解析任务失败")
                            raise OcrProviderError(
                                engine_id=engine.id,
                                status_code=502,
                                message=f"[{engine.name}] MinerU 解析失败：{err_msg}",
                                retryable=True,
                            )

                    if time.monotonic() >= deadline:
                        raise OcrProviderError(
                            engine_id=engine.id,
                            status_code=504,
                            message=f"[{engine.name}] MinerU 轮询等待超时（>{int(max_wait)}s）",
                            retryable=True,
                        )
                    await asyncio.sleep(poll_interval)

            # Step 4: GET full_zip_url WITHOUT Authorization header & unpack
            async with make_http_client(timeout, full_zip_url, self._transport) as zip_client:
                r4 = await zip_client.get(full_zip_url, headers={})
                if r4.status_code >= 400:
                    raise build_http_error(engine, r4.status_code, r4.content)
                zip_bytes = r4.content

            pages, full_md, figures = _unpack_mineru_zip(zip_bytes, total_pages)
        except OcrProviderError:
            raise
        except zipfile.BadZipFile as exc:
            raise OcrProviderError(
                engine_id=engine.id,
                status_code=502,
                message=f"[{engine.name}] MinerU 返回的 ZIP 压缩包损坏：{exc}",
                retryable=True,
            ) from exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise build_network_error(engine, exc) from exc

        return OcrParseResult(
            pages=pages,
            full_markdown=full_md,
            extracted_figures=figures,
            engine_id=engine.id,
            engine_name=engine.name,
            provider_type="mineru",
        )

    async def test_engine(
        self, engine: OcrEngineConfig, timeout: float = 20.0
    ) -> str:
        """Lightweight auth & endpoint check against /file-urls/batch without uploading real files."""
        base_url = engine.api_url.rstrip("/")
        batch_req_url = f"{base_url}/file-urls/batch"
        headers = {"Content-Type": "application/json", **build_auth_headers(engine)}
        probe_body = {
            "enable_formula": True,
            "enable_table": True,
            "files": [{"name": "critiread_auth_ping.pdf", "is_ocr": True}],
        }
        try:
            async with make_http_client(timeout, batch_req_url, self._transport) as client:
                resp = await client.post(batch_req_url, headers=headers, json=probe_body)
                if resp.status_code >= 400:
                    raise build_http_error(engine, resp.status_code, resp.content)
                env = self._check_mineru_envelope(engine, resp.status_code, resp.json())
                batch_id = str((env.get("data") or {}).get("batch_id") or "")
        except OcrProviderError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise build_network_error(engine, exc) from exc

        return f"MinerU v4 鉴权连通成功（batch_id: {batch_id[:16] or 'ok'}）"
