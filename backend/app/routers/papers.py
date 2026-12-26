"""REST API routes for PDF upload, section parsing, calibration, and rendering."""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import List

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from app.schemas.ocr import PaperReparseRequest
from app.schemas.paper import (
    PaperDeleteResponse,
    PaperDetail,
    PaperSectionsPatchRequest,
    PaperSummary,
)
from app.services.ocr_adapters.base import OcrProviderError
from app.services.ocr_router import OcrRouter, get_ocr_router
from app.services.ocr_store import OcrStore, get_ocr_store
from app.services.pdf_parser import (
    apply_sections_patch,
    delete_paper,
    get_original_pdf_path,
    list_papers,
    load_paper_raw,
    parse_pdf_bytes,
    render_page_png,
    reparse_paper,
    sanitize_paper_detail,
)

router = APIRouter(prefix="/api/papers", tags=["papers"])


@router.post("/upload", response_model=PaperDetail)
async def upload_paper(
    file: UploadFile = File(...),
    include_discussion: bool = Query(
        default=True,
        description="设为 false 时物理抹除 discussion_conclusion 讨论正文",
    ),
    ocr_store: OcrStore = Depends(get_ocr_store),
    ocr_router: OcrRouter = Depends(get_ocr_router),
) -> PaperDetail:
    filename = file.filename or "uploaded.pdf"
    if not filename.lower().endswith(".pdf") and file.content_type not in (
        "application/pdf",
        "application/octet-stream",
        None,
    ):
        raise HTTPException(status_code=400, detail="仅支持上传 PDF 格式文献")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="上传文件为空")

    try:
        parsed = parse_pdf_bytes(pdf_bytes, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF 解析失败: {exc}") from exc

    # Auto-OCR strategy on upload (falls back gracefully to PyMuPDF if enabled)
    if ocr_store.get_routing().parse_strategy == "auto_ocr":
        try:
            parsed = await reparse_paper(
                parsed["paper_id"],
                engine_id=None,
                ocr_router=ocr_router,
                ocr_store=ocr_store,
            )
        except OcrProviderError as exc:
            try:
                delete_paper(parsed["paper_id"])
            except Exception:
                pass
            raise HTTPException(status_code=502, detail=exc.message) from exc

    return sanitize_paper_detail(parsed, include_discussion=include_discussion)


@router.post("/{paper_id}/reparse", response_model=PaperDetail)
async def reparse_paper_endpoint(
    paper_id: str,
    payload: PaperReparseRequest | None = Body(default=None),
    include_discussion: bool = Query(
        default=True,
        description="设为 false 时响应体物理抹除 discussion_conclusion 内容",
    ),
    ocr_store: OcrStore = Depends(get_ocr_store),
    ocr_router: OcrRouter = Depends(get_ocr_router),
) -> PaperDetail:
    engine_id = payload.engine_id if payload else None
    try:
        updated = await reparse_paper(
            paper_id,
            engine_id=engine_id,
            ocr_router=ocr_router,
            ocr_store=ocr_store,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OcrProviderError as exc:
        status = exc.status_code if exc.status_code in (400, 401, 403, 404) else 502
        raise HTTPException(status_code=status, detail=exc.message) from exc

    return sanitize_paper_detail(updated, include_discussion=include_discussion)


@router.get("", response_model=List[PaperSummary])
async def get_papers_list() -> List[PaperSummary]:
    return list_papers()


@router.get("/{paper_id}", response_model=PaperDetail)
async def get_paper_detail(
    paper_id: str,
    include_discussion: bool = Query(
        default=True,
        description="设为 false 时后端物理剔除 discussion_conclusion 文本及对应讨论页文本",
    ),
) -> PaperDetail:
    try:
        raw = load_paper_raw(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return sanitize_paper_detail(raw, include_discussion=include_discussion)


@router.patch("/{paper_id}/sections", response_model=PaperDetail)
async def patch_paper_sections(
    paper_id: str,
    payload: PaperSectionsPatchRequest,
    include_discussion: bool = Query(
        default=True,
        description="返回结果是否包含讨论正文",
    ),
) -> PaperDetail:
    try:
        updated = apply_sections_patch(paper_id, payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return sanitize_paper_detail(updated, include_discussion=include_discussion)


def _build_safe_inline_content_disposition(filename: str, fallback_stem: str) -> str:
    """Build strictly ASCII Content-Disposition with RFC 5987 UTF-8 filename*."""
    stem = Path(filename).stem
    ascii_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or fallback_stem
    ascii_name = f"{ascii_stem[:80]}.pdf"
    utf8_quoted = urllib.parse.quote(filename, safe="")
    return f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_quoted}"


@router.get("/{paper_id}/file")
async def get_paper_file(paper_id: str) -> FileResponse:
    try:
        pdf_path, filename = get_original_pdf_path(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": _build_safe_inline_content_disposition(filename, paper_id),
        },
    )


@router.delete("/{paper_id}", response_model=PaperDeleteResponse)
async def delete_paper_endpoint(paper_id: str) -> PaperDeleteResponse:
    try:
        delete_paper(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PaperDeleteResponse(ok=True, deleted_paper_id=paper_id)


@router.get("/{paper_id}/page/{page_num}/image")
async def get_paper_page_image(paper_id: str, page_num: int) -> FileResponse:
    try:
        png_path = render_page_png(paper_id, page_num)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"页面渲染失败: {exc}") from exc

    return FileResponse(
        path=str(png_path),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )
