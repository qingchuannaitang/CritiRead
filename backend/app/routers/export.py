"""REST API routes for dual-mode artifact storage settings, Finder integration, and Markdown export."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Body, Depends, HTTPException

from app.schemas.export import (
    ExportMarkdownRequest,
    ExportMarkdownResponse,
    ExportSaveRequest,
    ExportSaveResponse,
    ExportSettingsResponse,
    ExportSettingsUpdate,
    OpenFolderRequest,
    OpenFolderResponse,
    PickFolderRequest,
    PickFolderResponse,
)
from app.services.llm_router import LLMProviderError, LLMRouter, get_llm_router
from app.services.markdown_exporter import (
    generate_markdown_note,
    get_export_settings,
    open_in_file_manager,
    pick_folder_native,
    save_markdown_to_local_dir,
    update_export_settings_v2,
)

router = APIRouter(tags=["export"])


@router.get("/api/settings/export", response_model=ExportSettingsResponse)
async def get_export_settings_endpoint() -> ExportSettingsResponse:
    return get_export_settings()


@router.put("/api/settings/export", response_model=ExportSettingsResponse)
async def put_export_settings_endpoint(
    payload: ExportSettingsUpdate,
) -> ExportSettingsResponse:
    try:
        return update_export_settings_v2(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/settings/export/pick-folder", response_model=PickFolderResponse)
async def pick_export_folder_endpoint(
    payload: PickFolderRequest | None = Body(default=None),
) -> PickFolderResponse:
    prompt = payload.prompt if payload else None
    return await asyncio.to_thread(pick_folder_native, prompt)


@router.post("/api/settings/export/open-folder", response_model=OpenFolderResponse)
async def open_export_folder_endpoint(
    payload: OpenFolderRequest | None = Body(default=None),
) -> OpenFolderResponse:
    target = payload.path if payload else None
    try:
        return await asyncio.to_thread(open_in_file_manager, target)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"打开访达失败：{exc}") from exc


@router.post(
    "/api/papers/{paper_id}/export-markdown",
    response_model=ExportMarkdownResponse,
)
async def export_paper_markdown_endpoint(
    paper_id: str,
    payload: ExportMarkdownRequest,
    llm_router: LLMRouter = Depends(get_llm_router),
) -> ExportMarkdownResponse:
    try:
        return await generate_markdown_note(
            paper_id,
            style=payload.style,
            llm_router=llm_router,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMProviderError as exc:
        status = 400 if exc.provider_id is None else 502
        raise HTTPException(status_code=status, detail=exc.message) from exc


@router.post(
    "/api/papers/{paper_id}/export-markdown/save",
    response_model=ExportSaveResponse,
)
async def save_paper_markdown_endpoint(
    paper_id: str,
    payload: ExportSaveRequest,
) -> ExportSaveResponse:
    try:
        return save_markdown_to_local_dir(paper_id, payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"本地写入失败: {exc}") from exc
