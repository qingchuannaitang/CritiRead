"""Pydantic schemas for Milestone 6: pluggable high-precision OCR parsing layer."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

OcrProviderType = Literal["glm_ocr", "mineru", "paddle_ocr"]
OcrAuthScheme = Literal["Bearer", "token", "none"]
OcrParseStrategy = Literal["pymupdf_default", "auto_ocr"]


def _validate_http_url(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned.lower().startswith(("http://", "https://")):
        raise ValueError("API URL 必须以 http:// 或 https:// 开头")
    return cleaned.rstrip("/")


class OcrEngineConfig(BaseModel):
    """Internal stored OCR engine record (contains secret api_key; NEVER return directly)."""

    id: str
    name: str
    provider_type: OcrProviderType
    api_url: str
    api_key: str = ""
    model: str = ""
    auth_scheme: OcrAuthScheme = "Bearer"
    enabled: bool = True
    extra_options: Dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class OcrEnginePublic(BaseModel):
    """Masked OCR engine representation safe to expose to the frontend."""

    id: str
    name: str
    provider_type: OcrProviderType
    api_url: str
    model: str = ""
    auth_scheme: OcrAuthScheme = "Bearer"
    enabled: bool = True
    extra_options: Dict[str, Any] = Field(default_factory=dict)
    has_api_key: bool = False
    api_key_preview: Optional[str] = None
    created_at: str
    updated_at: str


class OcrEngineCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    provider_type: OcrProviderType
    api_url: str = Field(..., min_length=8, max_length=1024)
    api_key: str = Field(default="", max_length=4096)
    model: str = Field(default="", max_length=200)
    auth_scheme: OcrAuthScheme = "Bearer"
    enabled: bool = True
    extra_options: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("api_url")
    @classmethod
    def check_url(cls, val: str) -> str:
        return _validate_http_url(val)


class OcrEngineUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    provider_type: Optional[OcrProviderType] = None
    api_url: Optional[str] = Field(default=None, min_length=8, max_length=1024)
    api_key: Optional[str] = Field(default=None, max_length=4096)
    clear_api_key: bool = False
    model: Optional[str] = Field(default=None, max_length=200)
    auth_scheme: Optional[OcrAuthScheme] = None
    enabled: Optional[bool] = None
    extra_options: Optional[Dict[str, Any]] = None

    @field_validator("api_url")
    @classmethod
    def check_url(cls, val: Optional[str]) -> Optional[str]:
        if val is None:
            return None
        return _validate_http_url(val)


class OcrRoutingConfig(BaseModel):
    parse_strategy: OcrParseStrategy = "pymupdf_default"
    primary_engine_id: Optional[str] = None
    fallback_engine_ids: List[str] = Field(default_factory=list)
    fallback_to_pymupdf: bool = True


class OcrSettingsResponse(BaseModel):
    engines: List[OcrEnginePublic] = Field(default_factory=list)
    routing: OcrRoutingConfig = Field(default_factory=OcrRoutingConfig)


class OcrEngineTestDraft(BaseModel):
    name: Optional[str] = None
    provider_type: OcrProviderType
    api_url: str
    api_key: Optional[str] = None
    model: str = ""
    auth_scheme: OcrAuthScheme = "Bearer"
    enabled: bool = True
    extra_options: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("api_url")
    @classmethod
    def check_url(cls, val: str) -> str:
        return _validate_http_url(val)


class OcrEngineTestRequest(BaseModel):
    engine_id: Optional[str] = None
    engine: Optional[OcrEngineTestDraft] = None


class OcrEngineTestResult(BaseModel):
    ok: bool
    latency_ms: Optional[int] = None
    engine_id: Optional[str] = None
    provider_type: Optional[OcrProviderType] = None
    detail: str = ""
    error: Optional[str] = None
    status_code: Optional[int] = None


class PaperReparseRequest(BaseModel):
    engine_id: Optional[str] = Field(
        default=None,
        max_length=80,
        description="指定 OCR 引擎 ID；传 'pymupdf' 可切回本地 PyMuPDF；留空则按当前 OCR 路由链执行",
    )
