"""Pydantic schemas for BYOK LLM providers, routing configuration, and connectivity tests."""

from __future__ import annotations

import re
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

ProtocolType = Literal["gemini", "anthropic", "openai_compatible"]
HTTP_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def _validate_http_base_url(value: str) -> str:
    cleaned = value.strip().rstrip("/")
    if not cleaned or not HTTP_URL_RE.match(cleaned):
        raise ValueError("base_url 必须以 http:// 或 https:// 开头")
    return cleaned


class ProviderConfig(BaseModel):
    """Internal provider record containing plaintext api_key (never returned directly to clients)."""

    id: str
    name: str
    protocol: ProtocolType
    base_url: str
    api_key: str = ""
    model: str
    supports_vision: bool = False
    enabled: bool = True
    created_at: str
    updated_at: str


class ProviderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    protocol: ProtocolType
    base_url: str = Field(..., min_length=8, max_length=512)
    api_key: str = ""
    model: str = Field(..., min_length=1, max_length=128)
    supports_vision: bool = False
    enabled: bool = True

    @field_validator("name", "model")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("字段不能为空")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        return _validate_http_base_url(value)

    @field_validator("api_key")
    @classmethod
    def _strip_key(cls, value: str) -> str:
        return value.strip()


class ProviderUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    protocol: Optional[ProtocolType] = None
    base_url: Optional[str] = Field(default=None, min_length=8, max_length=512)
    api_key: Optional[str] = None
    clear_api_key: bool = False
    model: Optional[str] = Field(default=None, min_length=1, max_length=128)
    supports_vision: Optional[bool] = None
    enabled: Optional[bool] = None

    @field_validator("name", "model")
    @classmethod
    def _strip_optional_non_empty(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("字段不能为空")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def _check_optional_base_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _validate_http_base_url(value)


class ProviderPublic(BaseModel):
    """Sanitized provider representation returned to the frontend (never exposes plaintext api_key)."""

    id: str
    name: str
    protocol: ProtocolType
    base_url: str
    model: str
    supports_vision: bool
    enabled: bool
    has_api_key: bool
    api_key_preview: Optional[str] = None
    created_at: str
    updated_at: str


class RoutingConfig(BaseModel):
    chat_provider_id: Optional[str] = None
    vision_provider_id: Optional[str] = None
    fallback_provider_ids: List[str] = Field(default_factory=list)


class SettingsResponse(BaseModel):
    providers: List[ProviderPublic]
    routing: RoutingConfig


class ProviderTestDraft(BaseModel):
    name: Optional[str] = Field(default=None, max_length=64)
    protocol: ProtocolType
    base_url: str = Field(..., min_length=8, max_length=512)
    api_key: Optional[str] = None
    model: str = Field(..., min_length=1, max_length=128)
    supports_vision: bool = False
    enabled: bool = True

    @field_validator("model")
    @classmethod
    def _strip_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("模型名不能为空")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def _check_draft_url(cls, value: str) -> str:
        return _validate_http_base_url(value)


class ProviderTestRequest(BaseModel):
    provider_id: Optional[str] = None
    provider: Optional[ProviderTestDraft] = None

    @model_validator(mode="after")
    def _ensure_target(self) -> "ProviderTestRequest":
        if not self.provider_id and self.provider is None:
            raise ValueError("必须提供 provider_id 或 provider 临时配置")
        return self


class ProviderTestResult(BaseModel):
    ok: bool
    latency_ms: Optional[int] = None
    provider_id: Optional[str] = None
    model: str
    reply: str = ""
    error: Optional[str] = None
    status_code: Optional[int] = None
