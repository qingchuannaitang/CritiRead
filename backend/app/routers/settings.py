"""REST API routes for BYOK LLM provider management, routing, and connectivity tests."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.schemas.provider import (
    ProviderConfig,
    ProviderCreate,
    ProviderTestRequest,
    ProviderTestResult,
    ProviderUpdate,
    RoutingConfig,
    SettingsResponse,
)
from app.services.llm_router import LLMRouter, get_llm_router
from app.services.provider_store import ProviderStore, get_provider_store, mask_api_key

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/providers", response_model=SettingsResponse)
async def get_providers_settings(
    store: ProviderStore = Depends(get_provider_store),
) -> SettingsResponse:
    return store.get_settings_response()


@router.post("/providers", response_model=SettingsResponse)
async def create_provider_endpoint(
    payload: ProviderCreate,
    store: ProviderStore = Depends(get_provider_store),
) -> SettingsResponse:
    return store.create(payload)


@router.put("/providers/{provider_id}", response_model=SettingsResponse)
async def update_provider_endpoint(
    provider_id: str,
    payload: ProviderUpdate,
    store: ProviderStore = Depends(get_provider_store),
) -> SettingsResponse:
    try:
        return store.update(provider_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/providers/{provider_id}", response_model=SettingsResponse)
async def delete_provider_endpoint(
    provider_id: str,
    store: ProviderStore = Depends(get_provider_store),
) -> SettingsResponse:
    try:
        return store.delete(provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/routing", response_model=SettingsResponse)
async def update_routing_endpoint(
    payload: RoutingConfig,
    store: ProviderStore = Depends(get_provider_store),
) -> SettingsResponse:
    try:
        return store.set_routing(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/providers/test", response_model=ProviderTestResult)
async def test_provider_endpoint(
    payload: ProviderTestRequest,
    store: ProviderStore = Depends(get_provider_store),
    llm_router: LLMRouter = Depends(get_llm_router),
) -> ProviderTestResult:
    saved: ProviderConfig | None = None
    if payload.provider_id:
        try:
            saved = store.get(payload.provider_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    if saved is not None and payload.provider is None:
        target = saved
    elif saved is None and payload.provider is not None:
        draft = payload.provider
        target = ProviderConfig(
            id="__draft__",
            name=(draft.name or draft.model).strip(),
            protocol=draft.protocol,
            base_url=draft.base_url,
            api_key=(draft.api_key or "").strip(),
            model=draft.model,
            supports_vision=draft.supports_vision,
            enabled=draft.enabled,
            created_at="",
            updated_at="",
        )
    else:
        assert saved is not None and payload.provider is not None
        draft = payload.provider
        old_mask = mask_api_key(saved.api_key)
        incoming_key = draft.api_key
        if (
            incoming_key is None
            or incoming_key.strip() == ""
            or (old_mask is not None and incoming_key.strip() == old_mask)
        ):
            resolved_key = saved.api_key
        else:
            resolved_key = incoming_key.strip()

        target = ProviderConfig(
            id=saved.id,
            name=(draft.name or saved.name).strip(),
            protocol=draft.protocol,
            base_url=draft.base_url,
            api_key=resolved_key,
            model=draft.model,
            supports_vision=draft.supports_vision,
            enabled=draft.enabled,
            created_at=saved.created_at,
            updated_at=saved.updated_at,
        )

    return await llm_router.test_provider(target)
