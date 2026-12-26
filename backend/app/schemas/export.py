"""Pydantic schemas for Milestone 5 / 5.5: dual-mode artifact storage, Markdown export & Finder integration."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

ExportStyle = Literal["template", "ai_polish"]
StorageMode = Literal["standalone", "obsidian"]


class ExportSettingsResponse(BaseModel):
    storage_mode: StorageMode = "standalone"
    standalone_dir: str = ""
    default_standalone_dir: str = ""
    standalone_subdirs: List[str] = Field(
        default_factory=lambda: ["notes", "cards", "figures"]
    )
    obsidian_vault_dir: str = ""
    obsidian_subfolder: str = "CritiRead"
    is_valid_obsidian_vault: bool = False
    effective_notes_dir: str = ""
    # Legacy-compatible mirrors
    export_dir: str = ""
    is_valid: bool = False
    updated_at: str = ""


class ExportSettingsUpdate(BaseModel):
    storage_mode: Optional[StorageMode] = None
    standalone_dir: Optional[str] = Field(default=None, max_length=1024)
    reset_standalone_dir: bool = False
    obsidian_vault_dir: Optional[str] = Field(default=None, max_length=1024)
    obsidian_subfolder: Optional[str] = Field(default=None, max_length=255)
    # Legacy v1 field kept for smooth backward compatibility
    export_dir: Optional[str] = Field(default=None, max_length=1024)


class PickFolderRequest(BaseModel):
    prompt: Optional[str] = Field(default=None, max_length=120)


class PickFolderResponse(BaseModel):
    supported: bool
    cancelled: bool = False
    path: Optional[str] = None
    is_valid_obsidian_vault: bool = False
    message: Optional[str] = None


class OpenFolderRequest(BaseModel):
    path: Optional[str] = Field(default=None, max_length=1024)


class OpenFolderResponse(BaseModel):
    ok: bool = True
    opened_path: str
    revealed_file: bool = False


class ExportMarkdownRequest(BaseModel):
    style: ExportStyle = "template"


class ExportMarkdownResponse(BaseModel):
    paper_id: str
    style: ExportStyle
    suggested_filename: str
    markdown: str
    provider_id: Optional[str] = None
    provider_name: Optional[str] = None
    model: Optional[str] = None
    used_fallback: bool = False
    generated_at: str


class ExportSaveRequest(BaseModel):
    markdown: str = Field(..., min_length=1, max_length=500000)
    export_dir: Optional[str] = Field(default=None, max_length=1024)
    filename: Optional[str] = Field(default=None, max_length=255)


class ExportSaveResponse(BaseModel):
    ok: bool = True
    saved_path: str
    filename: str
    export_dir: str
    storage_mode: StorageMode = "standalone"
