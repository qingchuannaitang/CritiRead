"""REST API routes for pluggable OCR engine management, routing strategy, and connectivity tests."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.schemas.ocr import (
    OcrEngineConfig,
    OcrEngineCreate,
    OcrEngineTestRequest,
    OcrEngineTestResult,
    OcrEngineUpdate,
    OcrRoutingConfig,
    OcrSettingsResponse,
)
from app.services.ocr_router import OcrRouter, get_ocr_router
from app.services.ocr_store import OcrStore, get_ocr_store
from app.services.provider_store import mask_api_key

router = APIRouter(prefix="/api/settings/ocr", tags=["ocr"])


@router.get("", response_model=OcrSettingsResponse)
async def get_ocr_settings(
    store: OcrStore = Depends(get_ocr_store),
) -> OcrSettingsResponse:
    return store.get_settings_response()


@router.post("/engines", response_model=OcrSettingsResponse)
async def create_ocr_engine(
    payload: OcrEngineCreate,
    store: OcrStore = Depends(get_ocr_store),
) -> OcrSettingsResponse:
    return store.create(payload)


@router.put("/engines/{engine_id}", response_model=OcrSettingsResponse)
async def update_ocr_engine(
    engine_id: str,
    payload: OcrEngineUpdate,
    store: OcrStore = Depends(get_ocr_store),
) -> OcrSettingsResponse:
    try:
        return store.update(engine_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/engines/{engine_id}", response_model=OcrSettingsResponse)
async def delete_ocr_engine(
    engine_id: str,
    store: OcrStore = Depends(get_ocr_store),
) -> OcrSettingsResponse:
    try:
        return store.delete(engine_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/routing", response_model=OcrSettingsResponse)
async def update_ocr_routing(
    payload: OcrRoutingConfig,
    store: OcrStore = Depends(get_ocr_store),
) -> OcrSettingsResponse:
    try:
        return store.set_routing(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/engines/test", response_model=OcrEngineTestResult)
async def test_ocr_engine_endpoint(
    payload: OcrEngineTestRequest,
    store: OcrStore = Depends(get_ocr_store),
    ocr_router: OcrRouter = Depends(get_ocr_router),
) -> OcrEngineTestResult:
    saved: OcrEngineConfig | None = None
    if payload.engine_id:
        try:
            saved = store.get(payload.engine_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    if saved is not None and payload.engine is None:
        target = saved
    elif saved is None and payload.engine is not None:
        draft = payload.engine
        target = OcrEngineConfig(
            id="__draft__",
            name=(draft.name or draft.provider_type).strip(),
            provider_type=draft.provider_type,
            api_url=draft.api_url,
            api_key=(draft.api_key or "").strip(),
            model=draft.model.strip(),
            auth_scheme=draft.auth_scheme,
            enabled=draft.enabled,
            extra_options=dict(draft.extra_options or {}),
            created_at="",
            updated_at="",
        )
    elif saved is not None and payload.engine is not None:
        draft = payload.engine
        old_mask = mask_api_key(saved.api_key)
        incoming = draft.api_key
        if (
            incoming is None
            or incoming.strip() == ""
            or (old_mask is not None and incoming.strip() == old_mask)
        ):
            resolved_key = saved.api_key
        else:
            resolved_key = incoming.strip()

        target = OcrEngineConfig(
            id=saved.id,
            name=(draft.name or saved.name).strip(),
            provider_type=draft.provider_type,
            api_url=draft.api_url,
            api_key=resolved_key,
            model=draft.model.strip(),
            auth_scheme=draft.auth_scheme,
            enabled=draft.enabled,
            extra_options=dict(draft.extra_options or {}),
            created_at=saved.created_at,
            updated_at=saved.updated_at,
        )
    else:
        raise HTTPException(status_code=400, detail="请提供 engine_id 或临时引擎配置")

    return await ocr_router.test_engine(target)
