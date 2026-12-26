"""Pydantic schemas for Milestone 4: 7-step critical reading session & dual-mode engine."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

SessionMode = Literal["coach", "direct"]
DirectStyle = Literal["two_stage", "full"]


class ChecklistItem(BaseModel):
    id: str
    step: int = Field(..., ge=1, le=7)
    label: str
    checked: bool = False
    locator: str = ""
    note: str = ""


class ChecklistItemPatch(BaseModel):
    id: str
    checked: Optional[bool] = None
    locator: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=1000)


class SessionMessage(BaseModel):
    id: str
    role: Literal["user", "assistant", "system_note"]
    content: str
    step: int = Field(..., ge=1, le=7)
    sub_round: int = Field(default=1, ge=1, le=2)
    mode: SessionMode = "coach"
    direct_stage: Optional[int] = None
    attached_figure_pages: List[int] = Field(default_factory=list)
    provider_id: Optional[str] = None
    provider_name: Optional[str] = None
    model: Optional[str] = None
    used_fallback: bool = False
    created_at: str


class ThreadNotes(BaseModel):
    step1_design_mix: str = ""
    step2_core_question: str = ""
    step3_gap_and_mismatch: str = ""
    step4_top_flaw: str = ""
    step5_independent_conclusion: str = ""
    step6_author_comparison: str = ""
    step7_devils_advocate: str = ""


class PanoramaDraft(BaseModel):
    capability_review: str = ""
    robust_parts: str = ""
    fragile_parts: str = ""
    conclusion_strength: str = ""


class NextActionHint(BaseModel):
    action: Literal[
        "stay",
        "start_step",
        "advance_round",
        "advance_step",
        "unlock_stage2",
        "write_verdict",
        "completed",
    ]
    label: str
    target_step: Optional[int] = None
    target_sub_round: Optional[int] = None


def default_checklist_items() -> List[ChecklistItem]:
    return [
        # Step 4: 5 hardcore methodology checks
        ChecklistItem(
            id="s4_power",
            step=4,
            label="Power analysis / 样本量事先估算与论证（有/无 + 原文位置）",
        ),
        ChecklistItem(
            id="s4_controls",
            step=4,
            label="对照设置完备度（阴性/回补/酶活失活/体内对照及序列试剂硬伤）",
        ),
        ChecklistItem(
            id="s4_data_open",
            step=4,
            label="原始数据开放度（公共库 GEO/SRA 编号 vs within the paper）",
        ),
        ChecklistItem(
            id="s4_repro_stats",
            step=4,
            label="代码/分析流程可复现性与多重假设检验统计校正",
        ),
        ChecklistItem(
            id="s4_model_fit",
            step=4,
            label="实验模型/检测方法与核心研究问题的适配度",
        ),
        # Step 7: 3 devil's advocate checks
        ChecklistItem(
            id="s7_funding_coi",
            step=7,
            label="Funding 与 Competing interests（含潜在学术路径依赖）",
        ),
        ChecklistItem(
            id="s7_confounders",
            step=7,
            label="真正重要的混杂因素与替代解释（Alternative Explanations）",
        ),
        ChecklistItem(
            id="s7_limitations",
            step=7,
            label="局限性披露位置及作者回避/遗漏的关键局限",
        ),
    ]


class ReadingSession(BaseModel):
    paper_id: str
    mode: SessionMode = "coach"
    direct_style: DirectStyle = "two_stage"
    direct_stage_unlocked: bool = False
    current_step: int = Field(default=1, ge=1, le=7)
    sub_round: int = Field(default=1, ge=1, le=2)
    messages: List[SessionMessage] = Field(default_factory=list)
    checklist: List[ChecklistItem] = Field(default_factory=default_checklist_items)
    thread_notes: ThreadNotes = Field(default_factory=ThreadNotes)
    panorama: PanoramaDraft = Field(default_factory=PanoramaDraft)
    final_verdict: str = ""
    created_at: str
    updated_at: str


class SessionPatchRequest(BaseModel):
    mode: Optional[SessionMode] = None
    direct_style: Optional[DirectStyle] = None
    direct_stage_unlocked: Optional[bool] = None
    current_step: Optional[int] = Field(default=None, ge=1, le=7)
    sub_round: Optional[int] = Field(default=None, ge=1, le=2)
    checklist_updates: Optional[List[ChecklistItemPatch]] = None
    final_verdict: Optional[str] = Field(default=None, max_length=2000)
    panorama: Optional[PanoramaDraft] = None


class SessionStartRequest(BaseModel):
    direct_stage: Optional[Literal[1, 2]] = None


class SessionChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=12000)
    attached_figure_pages: List[int] = Field(default_factory=list, max_length=3)
