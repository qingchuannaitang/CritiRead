"""System routes for GitHub Release update checking and safe external URL opening."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.system import (
    OpenExternalUrlRequest,
    OpenExternalUrlResponse,
    UpdateCheckResponse,
)
from app.services.update_checker import (
    UpdateChecker,
    get_update_checker,
    open_external_url_native,
)

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/update-check", response_model=UpdateCheckResponse)
async def check_update_endpoint(
    force: bool = Query(default=False, description="设为 true 强制跳过缓存即时检查"),
    checker: UpdateChecker = Depends(get_update_checker),
) -> UpdateCheckResponse:
    return await checker.check_for_update(force=force)


@router.post("/open-url", response_model=OpenExternalUrlResponse)
async def open_external_url_endpoint(
    payload: OpenExternalUrlRequest,
) -> OpenExternalUrlResponse:
    try:
        return await asyncio.to_thread(open_external_url_native, payload.url)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"无法打开系统浏览器：{exc}") from exc
