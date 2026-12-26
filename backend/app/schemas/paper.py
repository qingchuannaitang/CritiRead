"""Pydantic schemas for CritiRead paper parsing, sections, and anti-spoiler filtering."""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


VALID_SECTION_KEYS = (
    "metadata",
    "abstract",
    "introduction",
    "methods",
    "results",
    "discussion_conclusion",
    "references",
)


class SectionInfo(BaseModel):
    detected: bool = False
    start_page: Optional[int] = Field(default=None, ge=1)
    end_page: Optional[int] = Field(default=None, ge=1)
    text: str = ""


class MetadataSectionInfo(SectionInfo):
    funding_page: Optional[int] = Field(default=None, ge=1)
    competing_interests_page: Optional[int] = Field(default=None, ge=1)
    funding_text: str = ""


class IntroductionSectionInfo(SectionInfo):
    last_paragraph_page: Optional[int] = Field(default=None, ge=1)
    last_paragraph_text: str = ""


class DiscussionSectionInfo(SectionInfo):
    redacted: bool = False


class PaperSections(BaseModel):
    metadata: MetadataSectionInfo = Field(default_factory=MetadataSectionInfo)
    abstract: SectionInfo = Field(default_factory=SectionInfo)
    introduction: IntroductionSectionInfo = Field(default_factory=IntroductionSectionInfo)
    methods: SectionInfo = Field(default_factory=SectionInfo)
    results: SectionInfo = Field(default_factory=SectionInfo)
    discussion_conclusion: DiscussionSectionInfo = Field(default_factory=DiscussionSectionInfo)
    references: SectionInfo = Field(default_factory=SectionInfo)


class PageTextItem(BaseModel):
    page_num: int = Field(..., ge=1)
    text: str = ""
    redacted: bool = False


class PaperSummary(BaseModel):
    paper_id: str
    filename: str
    title: str
    sha256: str
    total_pages: int = Field(..., ge=1)
    figure_pages: List[int] = Field(default_factory=list)
    discussion_start_page: Optional[int] = Field(default=None, ge=1)
    created_at: str
    updated_at: str
    reading_mode: Optional[str] = None
    current_step: int = Field(default=1, ge=1, le=7)
    is_completed: bool = False
    has_session_activity: bool = False
    last_read_at: Optional[str] = None
    # Milestone 6: Pluggable OCR metadata
    parse_engine: str = "pymupdf"
    parse_engine_name: str = "PyMuPDF"
    needs_ocr: bool = False
    ocr_updated_at: Optional[str] = None
    extracted_figures_count: int = 0
    used_ocr_fallback: bool = False
    ocr_notice: Optional[str] = None


class PaperDeleteResponse(BaseModel):
    ok: bool = True
    deleted_paper_id: str


class PaperDetail(PaperSummary):
    sections: PaperSections
    pages: List[PageTextItem]


class SectionRangePatch(BaseModel):
    detected: Optional[bool] = None
    start_page: Optional[int] = Field(default=None, ge=1)
    end_page: Optional[int] = Field(default=None, ge=1)
    last_paragraph_page: Optional[int] = Field(default=None, ge=1)
    funding_page: Optional[int] = Field(default=None, ge=1)
    competing_interests_page: Optional[int] = Field(default=None, ge=1)


class PaperSectionsPatchRequest(BaseModel):
    sections: Dict[str, SectionRangePatch]
