"""Pydantic schemas for system update checks and safe external browser launching."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class ReleaseAssetInfo(BaseModel):
    name: str
    download_url: str
    size_bytes: int = 0


class UpdateCheckResponse(BaseModel):
    checked: bool
    current_version: str
    latest_version: Optional[str] = None
    latest_tag: Optional[str] = None
    has_update: bool = False
    release_url: str
    release_title: Optional[str] = None
    release_notes: Optional[str] = None
    published_at: Optional[str] = None
    macos_asset: Optional[ReleaseAssetInfo] = None
    windows_asset: Optional[ReleaseAssetInfo] = None
    checked_at: str
    error: Optional[str] = None


class OpenExternalUrlRequest(BaseModel):
    url: str


class OpenExternalUrlResponse(BaseModel):
    opened: bool
    url: str
