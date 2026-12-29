"""Deterministic 7-step critical reading state machine, anti-spoiler context builder, and SSE engine."""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from app.prompts.base import GLOBAL_COACH_DISCIPLINE, build_direct_system_prompt
from app.prompts.steps import get_step_spec
from app.schemas.paper import PaperDetail
from app.schemas.session import (
    NextActionHint,
    PanoramaDraft,
    ReadingSession,
    SessionChatRequest,
    SessionMessage,
    SessionPatchRequest,
    default_checklist_items,
)
from app.services.db import get_session_record, upsert_session_record
from app.services.llm_router import ChatMessage, LLMProviderError, LLMRouter
from app.services.pdf_parser import (
    FIGURE_REF_RE,
    get_paper_dir,
    load_paper_raw,
    render_page_png,
    sanitize_paper_detail,
)

_SESSION_LOCK = threading.Lock()
MAX_SECTION_CHARS = 8500
MAX_FALLBACK_CHARS = 14000


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}-{path.name}"
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _clip(text: str, limit: int = MAX_SECTION_CHARS) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit] + "\n...[已截断以控制上下文长度]"


def get_session_path(paper_id: str) -> Path:
    return get_paper_dir(paper_id) / "session.json"


def _ensure_paper_exists(paper_id: str) -> Dict[str, Any]:
    return load_paper_raw(paper_id)


def load_or_create_session(paper_id: str) -> ReadingSession:
    _ensure_paper_exists(paper_id)
    with _SESSION_LOCK:
        existing = get_session_record(paper_id)
        if existing is not None:
            return existing
        now = _now_iso()
        session = ReadingSession(
            paper_id=paper_id,
            checklist=default_checklist_items(),
            created_at=now,
            updated_at=now,
        )
        upsert_session_record(session)
        paper_dir = get_paper_dir(paper_id)
        if paper_dir.is_dir():
            _atomic_write_text(
                paper_dir / "session.json",
                session.model_dump_json(indent=2) + "\n",
            )
        return session


def save_session(session: ReadingSession) -> ReadingSession:
    session.updated_at = _now_iso()
    with _SESSION_LOCK:
        upsert_session_record(session)
        paper_dir = get_paper_dir(session.paper_id)
        if paper_dir.is_dir():
            _atomic_write_text(
                paper_dir / "session.json",
                session.model_dump_json(indent=2) + "\n",
            )
    return session


def reset_session(paper_id: str) -> ReadingSession:
    _ensure_paper_exists(paper_id)
    now = _now_iso()
    fresh = ReadingSession(
        paper_id=paper_id,
        checklist=default_checklist_items(),
        created_at=now,
        updated_at=now,
    )
    return save_session(fresh)


def apply_session_patch(paper_id: str, patch: SessionPatchRequest) -> ReadingSession:
    session = load_or_create_session(paper_id)

    if patch.mode is not None:
        session.mode = patch.mode
    if patch.direct_style is not None:
        session.direct_style = patch.direct_style
    if patch.direct_stage_unlocked is not None:
        session.direct_stage_unlocked = patch.direct_stage_unlocked

    if patch.current_step is not None:
        if patch.current_step != session.current_step and patch.sub_round is None:
            session.sub_round = 1
        session.current_step = patch.current_step

    if patch.sub_round is not None:
        spec = get_step_spec(session.current_step)
        session.sub_round = min(patch.sub_round, spec.max_sub_rounds)

    if patch.checklist_updates:
        by_id = {item.id: item for item in session.checklist}
        for upd in patch.checklist_updates:
            target = by_id.get(upd.id)
            if target is None:
                continue
            if upd.checked is not None:
                target.checked = upd.checked
            if upd.locator is not None:
                target.locator = upd.locator.strip()
            if upd.note is not None:
                target.note = upd.note.strip()

    if patch.final_verdict is not None:
        session.final_verdict = patch.final_verdict.strip()

    if patch.panorama is not None:
        session.panorama = patch.panorama

    return save_session(session)


def is_session_spoiler_locked(
    session: ReadingSession,
    direct_stage: Optional[int] = None,
) -> bool:
    """Hard deterministic physical anti-spoiler gate."""
    if session.mode == "coach":
        return session.current_step <= 5
    # Direct mode
    if session.direct_style == "two_stage":
        if direct_stage == 1:
            return True
        if direct_stage == 2:
            return False
        return not session.direct_stage_unlocked
    return False


def _is_page_in_discussion(paper: PaperDetail, page_num: int) -> bool:
    disc = paper.sections.discussion_conclusion
    if not disc.detected or disc.start_page is None:
        return False
    end_p = disc.end_page or paper.total_pages
    return disc.start_page <= page_num <= end_p


def _extract_figure_caption_lines(paper: PaperDetail, spoiler_locked: bool) -> str:
    lines: List[str] = []
    for p in paper.pages:
        if spoiler_locked and (p.redacted or _is_page_in_discussion(paper, p.page_num)):
            continue
        for raw_ln in p.text.splitlines():
            clean = raw_ln.strip()
            if clean and FIGURE_REF_RE.search(clean):
                lines.append(f"[p.{p.page_num}] {clean[:220]}")
                if len(lines) >= 24:
                    break
        if len(lines) >= 24:
            break
    return "\n".join(lines)


def _fallback_pages_text(
    paper: PaperDetail,
    *,
    spoiler_locked: bool,
    start_page: int = 1,
    end_page: Optional[int] = None,
    limit: int = MAX_FALLBACK_CHARS,
) -> str:
    chunks: List[str] = []
    hi = end_page or paper.total_pages
    for p in paper.pages:
        if p.page_num < start_page or p.page_num > hi:
            continue
        if spoiler_locked and (p.redacted or _is_page_in_discussion(paper, p.page_num)):
            continue
        txt = p.text.strip()
        if txt:
            chunks.append(f"--- Page {p.page_num} ---\n{txt}")
    return _clip("\n\n".join(chunks), limit)


def _format_thread_notes(session: ReadingSession, max_step: int) -> str:
    tn = session.thread_notes
    rows: List[str] = []
    if max_step >= 1 and tn.step1_design_mix:
        rows.append(f"- Step 1 实验设计组合：{tn.step1_design_mix}")
    if max_step >= 2 and tn.step2_core_question:
        rows.append(f"- Step 2 核心研究问题：{tn.step2_core_question}")
    if max_step >= 3 and tn.step3_gap_and_mismatch:
        rows.append(f"- Step 3 知识空白与实验范围落差：{tn.step3_gap_and_mismatch}")
    if max_step >= 4 and tn.step4_top_flaw:
        rows.append(f"- Step 4 最大方法学缺陷：{tn.step4_top_flaw}")
    if max_step >= 5 and tn.step5_independent_conclusion:
        rows.append(f"- Step 5 读者独立结论（未看 Discussion 前锁定）：{tn.step5_independent_conclusion}")
    if max_step >= 6 and tn.step6_author_comparison:
        rows.append(f"- Step 6 对照作者结论要点：{tn.step6_author_comparison}")
    if max_step >= 7 and tn.step7_devils_advocate:
        rows.append(f"- Step 7 唱反调与替代解释：{tn.step7_devils_advocate}")
    if not rows:
        return "（尚无前序步骤用户笔记）"
    return "\n".join(rows)


def _format_checklist_for_step(session: ReadingSession, step: int) -> str:
    items = [c for c in session.checklist if c.step == step]
    if not items:
        return ""
    lines: List[str] = []
    for item in items:
        mark = "已核查" if item.checked else "未核查"
        loc = f" | 位置: {item.locator}" if item.locator else ""
        note = f" | 备注: {item.note}" if item.note else ""
        lines.append(f"- [{mark}] {item.label}{loc}{note}")
    return "\n".join(lines)


def build_paper_context_block(
    paper: PaperDetail,
    session: ReadingSession,
    *,
    spoiler_locked: bool,
    direct_stage: Optional[int] = None,
) -> str:
    """Assemble strictly step-targeted, anti-spoiler-enforced paper evidence slices."""
    if spoiler_locked:
        assert paper.sections.discussion_conclusion.redacted is True
        assert paper.sections.discussion_conclusion.text == ""

    sec = paper.sections
    parts: List[str] = [
        f"## 论文基础信息\n- 标题：{paper.title}\n- 文件名：{paper.filename}\n- 总页数：{paper.total_pages}\n- 扫描到的图表页：{paper.figure_pages or '无'}",
    ]

    if session.mode == "direct":
        if spoiler_locked:
            # Direct two_stage Stage 1 (strictly no discussion)
            if sec.metadata.text:
                parts.append(f"## Metadata (p.1)\n{_clip(sec.metadata.text, 1500)}")
            if sec.abstract.detected and sec.abstract.text:
                parts.append(f"## Abstract (p.{sec.abstract.start_page})\n{_clip(sec.abstract.text, 2500)}")
            if sec.introduction.detected and sec.introduction.text:
                parts.append(
                    f"## Introduction (p.{sec.introduction.start_page}–{sec.introduction.end_page}, 末段 p.{sec.introduction.last_paragraph_page})\n"
                    f"{_clip(sec.introduction.text, 5000)}"
                )
            if sec.methods.detected and sec.methods.text:
                parts.append(f"## Methods (p.{sec.methods.start_page}–{sec.methods.end_page})\n{_clip(sec.methods.text, 6000)}")
            if sec.results.detected and sec.results.text:
                parts.append(f"## Results (p.{sec.results.start_page}–{sec.results.end_page})\n{_clip(sec.results.text, 6500)}")
            if len(parts) <= 2:
                parts.append(f"## 非讨论区正文兜底\n{_fallback_pages_text(paper, spoiler_locked=True)}")
        else:
            # Direct two_stage Stage 2 or full
            if sec.abstract.detected and sec.abstract.text:
                parts.append(f"## Abstract (p.{sec.abstract.start_page})\n{_clip(sec.abstract.text, 2500)}")
            if direct_stage != 2:
                if sec.introduction.detected and sec.introduction.text:
                    parts.append(
                        f"## Introduction (p.{sec.introduction.start_page}–{sec.introduction.end_page})\n{_clip(sec.introduction.text, 4500)}"
                    )
                if sec.methods.detected and sec.methods.text:
                    parts.append(f"## Methods (p.{sec.methods.start_page}–{sec.methods.end_page})\n{_clip(sec.methods.text, 5000)}")
                if sec.results.detected and sec.results.text:
                    parts.append(f"## Results (p.{sec.results.start_page}–{sec.results.end_page})\n{_clip(sec.results.text, 5000)}")
            if sec.discussion_conclusion.detected and sec.discussion_conclusion.text:
                parts.append(
                    f"## Discussion & Conclusion (p.{sec.discussion_conclusion.start_page}–{sec.discussion_conclusion.end_page})\n"
                    f"{_clip(sec.discussion_conclusion.text, 7500)}"
                )
            else:
                parts.append(f"## 全文后半部兜底\n{_fallback_pages_text(paper, spoiler_locked=False)}")
            if sec.metadata.funding_text or sec.metadata.funding_page:
                parts.append(
                    f"## Funding & Competing Interests (funding_page={sec.metadata.funding_page}, competing_interests_page={sec.metadata.competing_interests_page})\n"
                    f"{_clip(sec.metadata.funding_text or sec.metadata.text, 1500)}"
                )
            if sec.references.detected and sec.references.text:
                parts.append(f"## References 概览 (p.{sec.references.start_page}–{sec.references.end_page})\n{_clip(sec.references.text, 1200)}")
        return "\n\n".join(parts)

    # Coach mode: step-targeted context slices
    step = session.current_step
    if step == 1:
        if sec.metadata.text:
            parts.append(f"## Metadata (p.1)\n{_clip(sec.metadata.text, 1800)}")
        if sec.abstract.detected and sec.abstract.text:
            parts.append(f"## Abstract (p.{sec.abstract.start_page}–{sec.abstract.end_page})\n{_clip(sec.abstract.text, 3500)}")
        else:
            parts.append(f"## 首页非讨论区兜底\n{_fallback_pages_text(paper, spoiler_locked=True, start_page=1, end_page=min(2, paper.total_pages), limit=4500)}")
        figs = _extract_figure_caption_lines(paper, spoiler_locked=True)
        if figs:
            parts.append(f"## 图表索引与题注摘录\n{figs}")

    elif step == 2:
        if sec.abstract.detected and sec.abstract.text:
            parts.append(f"## Abstract 简摘\n{_clip(sec.abstract.text, 1600)}")
        if sec.introduction.detected and sec.introduction.text:
            parts.append(
                f"## Introduction (p.{sec.introduction.start_page}–{sec.introduction.end_page})\n"
                f"{_clip(sec.introduction.text, 6000)}"
            )
            if sec.introduction.last_paragraph_text:
                parts.append(
                    f"## 引言末段定位 (p.{sec.introduction.last_paragraph_page})\n"
                    f"{sec.introduction.last_paragraph_text}"
                )
        else:
            parts.append(f"## 前半部分非讨论区兜底\n{_fallback_pages_text(paper, spoiler_locked=True, start_page=1, end_page=min(3, paper.total_pages), limit=6500)}")

    elif step == 3:
        if sec.introduction.detected and sec.introduction.text:
            parts.append(
                f"## Introduction (p.{sec.introduction.start_page}–{sec.introduction.end_page})\n"
                f"{_clip(sec.introduction.text, 6500)}"
            )
        else:
            parts.append(f"## 前半部分非讨论区兜底\n{_fallback_pages_text(paper, spoiler_locked=True, start_page=1, end_page=min(3, paper.total_pages), limit=6500)}")
        scope_hints: List[str] = []
        if sec.methods.detected:
            scope_hints.append(f"- Methods: p.{sec.methods.start_page}–{sec.methods.end_page} | 摘录: {_clip(sec.methods.text, 900)}")
        if sec.results.detected:
            scope_hints.append(f"- Results: p.{sec.results.start_page}–{sec.results.end_page} | 摘录: {_clip(sec.results.text, 900)}")
        if scope_hints:
            parts.append("## 实验范围概览（供识别引言空白与实验边界落差）\n" + "\n".join(scope_hints))

    elif step == 4:
        if sec.metadata.text:
            parts.append(f"## Metadata (p.1)\n{_clip(sec.metadata.text, 1200)}")
        if sec.methods.detected and sec.methods.text:
            parts.append(f"## Methods (p.{sec.methods.start_page}–{sec.methods.end_page})\n{_clip(sec.methods.text, 8500)}")
        else:
            parts.append(f"## 非讨论区方法兜底\n{_fallback_pages_text(paper, spoiler_locked=True, limit=8500)}")
        chk = _format_checklist_for_step(session, 4)
        if chk:
            parts.append(f"## 用户当前 Step 4 核查清单状态\n{chk}")

    elif step == 5:
        if sec.results.detected and sec.results.text:
            parts.append(f"## Results (p.{sec.results.start_page}–{sec.results.end_page})\n{_clip(sec.results.text, 8500)}")
        else:
            parts.append(f"## 非讨论区结果兜底\n{_fallback_pages_text(paper, spoiler_locked=True, limit=8500)}")
        figs = _extract_figure_caption_lines(paper, spoiler_locked=True)
        if figs:
            parts.append(f"## 图表题注摘录\n{figs}")

    elif step == 6:
        if sec.abstract.detected and sec.abstract.text:
            parts.append(f"## Abstract (供对比标题/摘要 vs 讨论正文措辞落差)\n{_clip(sec.abstract.text, 2500)}")
        if sec.discussion_conclusion.detected and sec.discussion_conclusion.text:
            parts.append(
                f"## Discussion & Conclusion (已解锁, p.{sec.discussion_conclusion.start_page}–{sec.discussion_conclusion.end_page})\n"
                f"{_clip(sec.discussion_conclusion.text, 8500)}"
            )
        else:
            parts.append(f"## 后半部分正文兜底\n{_fallback_pages_text(paper, spoiler_locked=False, start_page=max(1, paper.total_pages // 2), limit=8500)}")
        if sec.results.detected and sec.results.text:
            parts.append(f"## Results 关键摘录\n{_clip(sec.results.text, 2200)}")
        if sec.references.detected and sec.references.text:
            parts.append(f"## References 概览 (p.{sec.references.start_page}–{sec.references.end_page})\n{_clip(sec.references.text, 1000)}")

    elif step == 7:
        parts.append(
            f"## Funding & Competing Interests 位置\n"
            f"- funding_page: {sec.metadata.funding_page}, competing_interests_page: {sec.metadata.competing_interests_page}\n"
            f"{_clip(sec.metadata.funding_text or sec.metadata.text, 1800)}"
        )
        if sec.metadata.funding_page is None and sec.metadata.competing_interests_page is None:
            ref_start = (
                sec.references.start_page
                if sec.references.detected and sec.references.start_page
                else paper.total_pages
            )
            tail_start = max(1, ref_start - 1)
            tail_end = min(paper.total_pages, ref_start)
            tail_text = _fallback_pages_text(
                paper,
                spoiler_locked=False,
                start_page=tail_start,
                end_page=tail_end,
                limit=2200,
            )
            if tail_text:
                parts.append(f"## 后部资助/利益声明兜底摘录 (p.{tail_start}–{tail_end})\n{tail_text}")
        if sec.discussion_conclusion.detected and sec.discussion_conclusion.text:
            parts.append(
                f"## Discussion & Conclusion (p.{sec.discussion_conclusion.start_page}–{sec.discussion_conclusion.end_page})\n"
                f"{_clip(sec.discussion_conclusion.text, 6500)}"
            )
        if sec.methods.detected and sec.methods.text:
            parts.append(f"## Methods 摘录\n{_clip(sec.methods.text, 1800)}")
        if sec.results.detected and sec.results.text:
            parts.append(f"## Results 摘录\n{_clip(sec.results.text, 1800)}")
        if sec.references.detected and sec.references.text:
            parts.append(f"## References 概览\n{_clip(sec.references.text, 1000)}")
        chk = _format_checklist_for_step(session, 7)
        if chk:
            parts.append(f"## 用户当前 Step 7 唱反调核查清单\n{chk}")
        if session.final_verdict:
            parts.append(f"## 用户已填写的一句话最终裁决\n{session.final_verdict}")

    # Cross-step memory thread_notes (bounded to <= step)
    parts.append(f"## 跨步骤读者主线记忆 (thread_notes)\n{_format_thread_notes(session, step)}")
    return "\n\n".join(parts)


def _update_thread_notes_from_user_msg(session: ReadingSession, text: str) -> None:
    clean = re.sub(r"\s+", " ", text).strip()[:2000]
    if not clean or session.mode != "coach":
        return
    step = session.current_step
    tn = session.thread_notes
    if step == 1:
        tn.step1_design_mix = clean
    elif step == 2:
        tn.step2_core_question = clean
    elif step == 3:
        tn.step3_gap_and_mismatch = clean
    elif step == 4:
        if session.sub_round == 2 or not tn.step4_top_flaw:
            tn.step4_top_flaw = clean
    elif step == 5:
        tn.step5_independent_conclusion = clean
    elif step == 6:
        tn.step6_author_comparison = clean
    elif step == 7:
        if session.sub_round == 1:
            tn.step7_devils_advocate = clean


def _try_extract_panorama(session: ReadingSession, assistant_text: str) -> None:
    if session.current_step != 7 or session.sub_round != 2:
        return
    # Normalize glued headings before regex matching
    norm = re.sub(r"([^\n#`])(#{2,4}\s+)", r"\1\n\n\2", assistant_text or "")
    rev = re.search(r"###\s*本次精读能力复盘\s*\n(.*?)(?=\n###|\Z)", norm, re.DOTALL)
    if rev:
        session.panorama.capability_review = rev.group(1).strip()[:1600]
    # Capture ALL consecutive markdown table rows after 稳健 | 不稳健 | 结论强度
    tbl = re.search(
        r"\|[^\n]*稳健[^\n]*\|[^\n]*不稳健[^\n]*\|[^\n]*结论强度[^\n]*\|\s*\n\|[-:\s|]+\|\s*\n((?:\|[^\n]+\|\s*(?:\n|$))+)",
        norm,
    )
    if tbl:
        robust_items: List[str] = []
        fragile_items: List[str] = []
        strength_items: List[str] = []
        for raw_row in tbl.group(1).splitlines():
            row = raw_row.strip()
            if not (row.startswith("|") and row.endswith("|")):
                continue
            cols = [c.strip() for c in row.strip("|").split("|")]
            if len(cols) >= 3:
                if cols[0]:
                    robust_items.append(cols[0])
                if cols[1]:
                    fragile_items.append(cols[1])
                if cols[2]:
                    strength_items.append(cols[2])
        if robust_items:
            session.panorama.robust_parts = "；".join(robust_items)[:1600]
        if fragile_items:
            session.panorama.fragile_parts = "；".join(fragile_items)[:1600]
        if strength_items:
            session.panorama.conclusion_strength = "；".join(strength_items)[:1600]


def compute_next_action_hint(
    session: ReadingSession,
    *,
    is_opening: bool,
    direct_stage: Optional[int] = None,
) -> NextActionHint:
    if session.mode == "direct":
        if session.direct_style == "two_stage" and (direct_stage == 1 or not session.direct_stage_unlocked):
            return NextActionHint(
                action="unlock_stage2",
                label="解锁第二阶段：对照作者 Discussion",
                target_step=6,
                target_sub_round=1,
            )
        return NextActionHint(action="completed", label="AI 拆解已完成，可继续针对细节追问")

    step = session.current_step
    spec = get_step_spec(step)
    if is_opening:
        if step == 7 and session.sub_round == 2:
            return NextActionHint(
                action="write_verdict",
                label="写下你的一句话最终裁决（证据等级 + 可信度）",
                target_step=7,
                target_sub_round=2,
            )
        return NextActionHint(action="stay", label="请先写下你的判断并发送")

    if session.sub_round < spec.max_sub_rounds:
        next_r = session.sub_round + 1
        label = (
            "进入第二轮：最大缺陷排序挑战"
            if step == 4
            else "进入第二轮：三栏全景底稿与终局裁决"
        )
        return NextActionHint(
            action="advance_round",
            label=label,
            target_step=step,
            target_sub_round=next_r,
        )

    if step < 7:
        nxt_step = step + 1
        nxt_spec = get_step_spec(nxt_step)
        label = (
            f"完成独立结论，进入 Step 6 解锁 Discussion"
            if step == 5
            else f"进入 Step {nxt_step}：{nxt_spec.title}"
        )
        return NextActionHint(
            action="advance_step",
            label=label,
            target_step=nxt_step,
            target_sub_round=1,
        )

    if not session.final_verdict:
        return NextActionHint(
            action="write_verdict",
            label="在上方保存你的一句话最终裁决",
            target_step=7,
            target_sub_round=2,
        )
    return NextActionHint(action="completed", label="已完成全部 7 步批判性精读")


def _build_llm_messages_for_session(
    paper: PaperDetail,
    session: ReadingSession,
    *,
    is_opening: bool,
    spoiler_locked: bool,
    direct_stage: Optional[int] = None,
    user_message_override: Optional[str] = None,
) -> List[ChatMessage]:
    paper_context = build_paper_context_block(
        paper,
        session,
        spoiler_locked=spoiler_locked,
        direct_stage=direct_stage,
    )

    if session.mode == "direct":
        stage_num = direct_stage or (2 if session.direct_stage_unlocked else 1)
        sys_prompt = build_direct_system_prompt(session.direct_style, stage_num)
        system_content = f"{sys_prompt}\n\n{paper_context}"
        llm_msgs: List[ChatMessage] = [{"role": "system", "content": system_content}]

        # Filter history strictly to prevent any discussion leakage when spoiler_locked
        for m in session.messages:
            if m.mode != "direct":
                continue
            if spoiler_locked and (m.step >= 6 or m.direct_stage == 2):
                continue
            if m.role in ("user", "assistant"):
                llm_msgs.append({"role": m.role, "content": m.content})

        if is_opening:
            if session.direct_style == "two_stage" and stage_num == 1:
                prompt_trigger = "请生成两阶段防剧透模式的第一阶段（Step 1–5）批判性证据拆解报告。"
            elif session.direct_style == "two_stage" and stage_num == 2:
                prompt_trigger = "Discussion 已解锁，请结合第一阶段独立证据拆解，生成第二阶段（Step 6–7）作者结论对照与三栏全景底稿。"
            else:
                prompt_trigger = "请一次性生成完整的 Nature 七步批判性精读拆解报告与三栏全景底稿。"
            llm_msgs.append({"role": "user", "content": prompt_trigger})
        elif user_message_override is not None:
            llm_msgs.append({"role": "user", "content": user_message_override})
        return llm_msgs

    # Coach mode
    spec = get_step_spec(session.current_step)
    step_instruction = (
        spec.build_opening(session.sub_round)
        if is_opening
        else spec.build_reply(session.sub_round)
    )
    system_content = (
        f"{GLOBAL_COACH_DISCIPLINE}\n\n"
        f"{step_instruction}\n\n"
        f"{paper_context}"
    )
    llm_msgs = [{"role": "system", "content": system_content}]

    # Include current-step history (never include step >= 6 messages while spoiler_locked)
    for m in session.messages:
        if m.mode != "coach":
            continue
        if spoiler_locked and m.step >= 6:
            continue
        if m.step != session.current_step:
            continue
        if m.role in ("user", "assistant"):
            llm_msgs.append({"role": m.role, "content": m.content})

    if is_opening:
        llm_msgs.append(
            {
                "role": "user",
                "content": f"请开始 Step {session.current_step}（{spec.title}，Round {session.sub_round}）的精读引导提问。",
            }
        )
    elif user_message_override is not None:
        llm_msgs.append({"role": "user", "content": user_message_override})

    return llm_msgs


def _resolve_safe_vision_images(
    paper: PaperDetail,
    requested_pages: List[int],
    *,
    spoiler_locked: bool,
) -> Tuple[List[int], List[bytes]]:
    if not requested_pages:
        return [], []
    safe_pages: List[int] = []
    images: List[bytes] = []
    for pnum in requested_pages[:3]:
        if not (1 <= pnum <= paper.total_pages):
            continue
        if spoiler_locked and _is_page_in_discussion(paper, pnum):
            # Hard physical guard: never send Discussion page PNGs during Steps 1-5
            continue
        if pnum in safe_pages:
            continue
        png_path = render_page_png(paper.paper_id, pnum)
        images.append(png_path.read_bytes())
        safe_pages.append(pnum)
    return safe_pages, images


def _sse_line(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def stream_session_start(
    paper_id: str,
    llm_router: LLMRouter,
    *,
    direct_stage: Optional[int] = None,
) -> AsyncIterator[str]:
    session = load_or_create_session(paper_id)
    raw_paper = load_paper_raw(paper_id)

    if session.mode == "direct" and session.direct_style == "two_stage":
        if direct_stage == 2:
            session.direct_stage_unlocked = True
            session.current_step = max(session.current_step, 6)
            save_session(session)
        elif direct_stage == 1:
            session.direct_stage_unlocked = False
            session.current_step = min(session.current_step, 5)
            save_session(session)

    spoiler_locked = is_session_spoiler_locked(session, direct_stage=direct_stage)
    paper = sanitize_paper_detail(raw_paper, include_discussion=not spoiler_locked)

    llm_msgs = _build_llm_messages_for_session(
        paper,
        session,
        is_opening=True,
        spoiler_locked=spoiler_locked,
        direct_stage=direct_stage,
    )

    chunks: List[str] = []
    meta_info: Dict[str, Any] = {}
    try:
        async for ev in llm_router.stream(
            llm_msgs,
            role="chat",
            max_tokens=2048 if session.mode == "direct" else 1200,
            temperature=0.3,
        ):
            etype = ev.get("type")
            if etype == "meta":
                meta_info = ev
                yield _sse_line(
                    {
                        "type": "meta",
                        "provider_id": ev.get("provider_id"),
                        "provider_name": ev.get("provider_name"),
                        "model": ev.get("model"),
                        "used_fallback": bool(ev.get("used_fallback", False)),
                        "step": session.current_step,
                        "sub_round": session.sub_round,
                        "spoiler_locked": spoiler_locked,
                    }
                )
            elif etype == "delta":
                text_piece = str(ev.get("text", ""))
                if text_piece:
                    chunks.append(text_piece)
                    yield _sse_line({"type": "delta", "text": text_piece})
            elif etype == "error":
                yield _sse_line(
                    {
                        "type": "error",
                        "code": "PROVIDER_ERROR",
                        "message": str(ev.get("message", "流式生成中断")),
                    }
                )
                return
    except LLMProviderError as exc:
        code = "NO_PROVIDER" if exc.provider_id is None else "PROVIDER_ERROR"
        yield _sse_line({"type": "error", "code": code, "message": exc.message})
        return

    full_text = "".join(chunks).strip()
    msg_step = (
        (6 if direct_stage == 2 else 5)
        if (session.mode == "direct" and session.direct_style == "two_stage")
        else session.current_step
    )
    assistant_msg = SessionMessage(
        id=uuid.uuid4().hex[:12],
        role="assistant",
        content=full_text,
        step=msg_step,
        sub_round=session.sub_round,
        mode=session.mode,
        direct_stage=direct_stage if session.mode == "direct" else None,
        provider_id=meta_info.get("provider_id"),
        provider_name=meta_info.get("provider_name"),
        model=meta_info.get("model"),
        used_fallback=bool(meta_info.get("used_fallback", False)),
        created_at=_now_iso(),
    )
    session.messages.append(assistant_msg)
    _try_extract_panorama(session, full_text)
    saved_session = save_session(session)
    hint = compute_next_action_hint(
        saved_session, is_opening=True, direct_stage=direct_stage
    )
    yield _sse_line(
        {
            "type": "done",
            "message": assistant_msg.model_dump(),
            "next_hint": hint.model_dump(),
            "session": saved_session.model_dump(),
        }
    )


async def stream_session_chat(
    paper_id: str,
    payload: SessionChatRequest,
    llm_router: LLMRouter,
) -> AsyncIterator[str]:
    session = load_or_create_session(paper_id)
    raw_paper = load_paper_raw(paper_id)
    spoiler_locked = is_session_spoiler_locked(session)
    paper = sanitize_paper_detail(raw_paper, include_discussion=not spoiler_locked)

    safe_fig_pages, image_bytes_list = _resolve_safe_vision_images(
        paper,
        payload.attached_figure_pages,
        spoiler_locked=spoiler_locked,
    )

    # Build messages BEFORE appending new user message (we pass user_message_override to avoid duplication)
    user_text = payload.message.strip()
    if safe_fig_pages:
        fig_note = f"\n\n[已附带论文图表页原图：p.{', p.'.join(str(p) for p in safe_fig_pages)}]"
        llm_user_text = f"{user_text}{fig_note}"
    else:
        llm_user_text = user_text

    llm_msgs = _build_llm_messages_for_session(
        paper,
        session,
        is_opening=False,
        spoiler_locked=spoiler_locked,
        user_message_override=llm_user_text,
    )

    # Persist user message + update cross-step thread_notes immediately
    user_msg = SessionMessage(
        id=uuid.uuid4().hex[:12],
        role="user",
        content=user_text,
        step=session.current_step,
        sub_round=session.sub_round,
        mode=session.mode,
        direct_stage=(2 if session.direct_stage_unlocked else 1) if session.mode == "direct" else None,
        attached_figure_pages=safe_fig_pages,
        created_at=_now_iso(),
    )
    session.messages.append(user_msg)
    _update_thread_notes_from_user_msg(session, user_text)
    save_session(session)

    chunks: List[str] = []
    meta_info: Dict[str, Any] = {}
    role = "vision" if image_bytes_list else "chat"
    try:
        async for ev in llm_router.stream(
            llm_msgs,
            images=image_bytes_list or None,
            role=role,
            max_tokens=1500,
            temperature=0.3,
        ):
            etype = ev.get("type")
            if etype == "meta":
                meta_info = ev
                yield _sse_line(
                    {
                        "type": "meta",
                        "provider_id": ev.get("provider_id"),
                        "provider_name": ev.get("provider_name"),
                        "model": ev.get("model"),
                        "used_fallback": bool(ev.get("used_fallback", False)),
                        "step": session.current_step,
                        "sub_round": session.sub_round,
                        "spoiler_locked": spoiler_locked,
                        "attached_figure_pages": safe_fig_pages,
                    }
                )
            elif etype == "delta":
                text_piece = str(ev.get("text", ""))
                if text_piece:
                    chunks.append(text_piece)
                    yield _sse_line({"type": "delta", "text": text_piece})
            elif etype == "error":
                yield _sse_line(
                    {
                        "type": "error",
                        "code": "PROVIDER_ERROR",
                        "message": str(ev.get("message", "流式生成中断")),
                    }
                )
                return
    except LLMProviderError as exc:
        code = "NO_PROVIDER" if exc.provider_id is None else "PROVIDER_ERROR"
        yield _sse_line({"type": "error", "code": code, "message": exc.message})
        return

    full_text = "".join(chunks).strip()
    assistant_msg = SessionMessage(
        id=uuid.uuid4().hex[:12],
        role="assistant",
        content=full_text,
        step=session.current_step,
        sub_round=session.sub_round,
        mode=session.mode,
        direct_stage=(2 if session.direct_stage_unlocked else 1) if session.mode == "direct" else None,
        attached_figure_pages=safe_fig_pages,
        provider_id=meta_info.get("provider_id"),
        provider_name=meta_info.get("provider_name"),
        model=meta_info.get("model"),
        used_fallback=bool(meta_info.get("used_fallback", False)),
        created_at=_now_iso(),
    )
    session.messages.append(assistant_msg)
    _try_extract_panorama(session, full_text)
    saved_session = save_session(session)
    hint = compute_next_action_hint(saved_session, is_opening=False)
    yield _sse_line(
        {
            "type": "done",
            "message": assistant_msg.model_dump(),
            "next_hint": hint.model_dump(),
            "session": saved_session.model_dump(),
        }
    )
