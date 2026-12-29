"""PyMuPDF-based academic PDF parser, anti-spoiler filter, and page renderer."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import statistics
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf

from app.schemas.paper import (
    PaperDetail,
    PaperSectionsPatchRequest,
    PaperSummary,
    VALID_SECTION_KEYS,
)
from app.services.db import (
    delete_paper_records,
    get_paper_record,
    get_papers_root as _db_get_papers_root,
    list_paper_summaries,
    upsert_paper_record,
)

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "papers"


def get_papers_root() -> Path:
    return _db_get_papers_root()
PAPER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")

NUM_PREFIX = (
    r"(?:第?[一二三四五六七八九十百]+\s*[章节部分、.．]\s*|"
    r"(?:\d+(?:\.\d+)*|[IVXLC]+|[A-Z])\s*[\.\)、．]\s*|\d+\s+)?"
)

SECTION_HEADING_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "abstract",
        re.compile(
            rf"^{NUM_PREFIX}(?:abstract|summary|摘\s*要|内容提要|提\s*要)\s*[:：—\-]?$",
            re.IGNORECASE,
        ),
    ),
    (
        "introduction",
        re.compile(
            rf"^{NUM_PREFIX}(?:introduction|background(?:\s+and\s+motivation)?|"
            r"引\s*言|前\s*言|绪\s*论|背\s*景(?:与目的)?)\s*[:：]?$",
            re.IGNORECASE,
        ),
    ),
    (
        "methods",
        re.compile(
            rf"^{NUM_PREFIX}(?:materials?\s+and\s+methods?|methods?\s+and\s+materials?|"
            r"methodology|experimental\s+(?:section|procedures?|design|setup)|"
            r"patients?\s+and\s+methods?|study\s+design|online\s+methods?|"
            r"star\s*\+?\s*methods?|methods?|"
            r"材料与方法|资料与方法|研究方法|实验方法|对象与方法|方法与材料|方法学|方\s*法)\s*[:：]?$",
            re.IGNORECASE,
        ),
    ),
    (
        "results",
        re.compile(
            rf"^{NUM_PREFIX}(?:results?|findings?|experimental\s+results?|"
            r"empirical\s+results?|研究结果|实验结果|结\s*果)\s*[:：]?$",
            re.IGNORECASE,
        ),
    ),
    (
        "discussion_conclusion",
        re.compile(
            rf"^{NUM_PREFIX}(?:discussion(?:\s+and\s+conclusions?)?|general\s+discussion|"
            r"conclusions?(?:\s+and\s+(?:discussion|future\s+work))?|"
            r"concluding\s+remarks?|summary\s+and\s+conclusions?|limitations?|"
            r"讨\s*论(?:与结论)?|结\s*论(?:与讨论|与展望)?|总结与展望|小结与展望|"
            r"局限性(?:与展望)?|研究局限(?:性)?|未来展望|展\s*望|结\s*语|小\s*结)\s*[:：]?$",
            re.IGNORECASE,
        ),
    ),
    (
        "references",
        re.compile(
            rf"^{NUM_PREFIX}(?:references?|bibliography|literature\s+cited|works\s+cited|"
            r"参考文献|引用文献)\s*[:：]?$",
            re.IGNORECASE,
        ),
    ),
    (
        "_tail",
        re.compile(
            rf"^{NUM_PREFIX}(?:acknowledg(?:e)?ments?|funding|funding\s+information|"
            r"competing\s+(?:financial\s+)?interests?|conflicts?\s+of\s+interest|"
            r"declaration\s+of\s+(?:competing\s+)?interests?|author\s+contributions?|"
            r"data\s+availability|code\s+availability|ethics\s+declarations?|"
            r"supplementary\s+(?:information|materials?)|"
            r"致\s*谢|基金资助|资助信息|资金支持|利益冲突(?:声明)?|作者贡献(?:声明)?|"
            r"伦理声明|数据可用性(?:声明)?|补充材料|附\s*录)\s*[:：]?$",
            re.IGNORECASE,
        ),
    ),
)

INLINE_ABSTRACT_RE = re.compile(
    r"^(?:(?:abstract|summary)\s*[:：—\-]\s*(.+)|摘\s*要(?:\s*[:：—\-]\s*|\s+)(.{8,}))$",
    re.IGNORECASE,
)
DISCUSSION_LINE_RE = re.compile(
    rf"^\s*{NUM_PREFIX}(?:discussion(?:\s+and\s+conclusions?)?|general\s+discussion|"
    r"conclusions?(?:\s+and\s+(?:discussion|future\s+work))?|concluding\s+remarks?|"
    r"summary\s+and\s+conclusions?|limitations?|"
    r"讨\s*论(?:与结论)?|结\s*论(?:与讨论|与展望)?|总结与展望|小结与展望|"
    r"局限性(?:与展望)?|研究局限(?:性)?|未来展望|展\s*望|结\s*语|小\s*结)\s*[:：]?\s*$",
    re.IGNORECASE,
)
FIGURE_REF_RE = re.compile(
    r"(?:\b(?:Fig\.?|Figures?|Tables?)\s*(?:\d+|[IVX]+|S\d+|[A-Z]\d*)\b|"
    r"(?:附图|附表|图|表)\s*(?:S?\d+|[一二三四五六七八九十]+)(?=\s|[:：.．、，,）)—\-]|$))",
    re.IGNORECASE,
)
FUNDING_RE = re.compile(
    r"(?:\b(?:funding|funded\s+by|supported\s+by|grant\s+(?:no\.?|number)|acknowledg(?:e)?ments?)\b|"
    r"基金资助|资助项目|国家自然科学基金|重点研发计划|经费支持|资金支持|致\s*谢)",
    re.IGNORECASE,
)
COMPETING_RE = re.compile(
    r"(?:\b(?:competing\s+(?:financial\s+)?interests?|conflicts?\s+of\s+interest|"
    r"declaration\s+of\s+(?:competing\s+)?interests?|no\s+competing\s+interests?)\b|"
    r"利益冲突|无利益冲突|竞争性利益)",
    re.IGNORECASE,
)
NOISE_TITLE_RE = re.compile(
    r"^(?:doi\s*:|https?://|vol\.|volume\b|issue\b|article\b|research\s+article\b|"
    r"original\s+article\b|nature\b|science\b|cell\b|published\b|received\b|accepted\b|\d+|"
    r"综述|论著|研究论文|临床研究|基础研究|专家共识|指南|关键词|摘\s*要|收稿.*)$",
    re.IGNORECASE,
)


@dataclass
class LineInfo:
    page_num: int
    y0: float
    y1: float
    text: str
    max_size: float
    is_bold: bool
    page_height: float


@dataclass
class SectionAnchor:
    key: str
    page_num: int
    y0: float
    line_index: int
    heading_text: str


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


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}-{path.name}"
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def validate_paper_id(paper_id: str) -> str:
    if not PAPER_ID_RE.fullmatch(paper_id):
        raise ValueError("非法的 paper_id 格式")
    return paper_id


def get_paper_dir(paper_id: str) -> Path:
    validate_paper_id(paper_id)
    papers_root = get_papers_root()
    raw_dir = papers_root / paper_id
    if raw_dir.is_symlink():
        raise ValueError("拒绝访问符号链接目录")
    paper_dir = raw_dir.resolve()
    if paper_dir == papers_root or not paper_dir.is_relative_to(papers_root):
        raise ValueError("非法的论文目录路径")
    return paper_dir


def _extract_page_lines(doc: pymupdf.Document) -> Tuple[List[LineInfo], List[Dict[str, Any]], float]:
    all_lines: List[LineInfo] = []
    pages_raw: List[Dict[str, Any]] = []
    font_sizes: List[float] = []

    for idx, page in enumerate(doc):
        page_num = idx + 1
        page_height = float(page.rect.height or 792.0)
        page_text = (page.get_text("text") or "").strip()
        pages_raw.append({"page_num": page_num, "text": page_text, "redacted": False})

        text_dict = page.get_text("dict")
        page_lines: List[LineInfo] = []
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                raw_text = "".join(str(s.get("text", "")) for s in spans).strip()
                clean = re.sub(r"\s+", " ", raw_text).strip()
                if not clean:
                    continue
                max_size = max(float(s.get("size", 10.0)) for s in spans)
                is_bold = any(
                    bool(int(s.get("flags", 0)) & 16)
                    or "bold" in str(s.get("font", "")).lower()
                    for s in spans
                )
                bbox = line.get("bbox", (0.0, 0.0, 0.0, 0.0))
                page_lines.append(
                    LineInfo(
                        page_num=page_num,
                        y0=float(bbox[1]),
                        y1=float(bbox[3]),
                        text=clean,
                        max_size=max_size,
                        is_bold=is_bold,
                        page_height=page_height,
                    )
                )
                if len(clean) >= 25:
                    font_sizes.append(round(max_size, 1))

        page_lines.sort(key=lambda ln: (round(ln.y0, 1),))
        all_lines.extend(page_lines)

    body_size = statistics.median(font_sizes) if font_sizes else 10.0
    return all_lines, pages_raw, body_size


def _extract_title(doc: pymupdf.Document, lines: List[LineInfo], filename: str) -> str:
    page1_upper = [
        ln
        for ln in lines
        if ln.page_num == 1
        and ln.y0 < ln.page_height * 0.55
        and len(ln.text) >= 6
        and not NOISE_TITLE_RE.match(ln.text)
        and not any(pat.match(ln.text) for _, pat in SECTION_HEADING_PATTERNS)
    ]
    if page1_upper:
        max_size = max(ln.max_size for ln in page1_upper)
        title_lines = [ln for ln in page1_upper if ln.max_size >= max_size - 0.6]
        # Keep the first contiguous cluster of largest-font lines
        selected: List[str] = []
        last_y1: Optional[float] = None
        for ln in title_lines:
            if last_y1 is not None and (ln.y0 - last_y1) > max(ln.max_size * 2.2, 24.0):
                break
            selected.append(ln.text)
            last_y1 = ln.y1
            if len(selected) >= 4:
                break
        candidate = re.sub(r"\s+", " ", " ".join(selected)).strip()
        if len(candidate) >= 6:
            return candidate[:300]

    meta_title = str((doc.metadata or {}).get("title") or "").strip()
    if (
        meta_title
        and len(meta_title) >= 4
        and not meta_title.lower().startswith("microsoft word")
        and not meta_title.lower().endswith(".pdf")
        and meta_title.lower() != "untitled"
    ):
        return meta_title[:300]

    return Path(filename).stem


def _match_heading(line: LineInfo, body_size: float) -> Optional[str]:
    text = line.text.strip()
    if not text or len(text) > 90:
        return None
    # Skip header/footer running text near extreme top/bottom edges
    if line.page_height > 0 and (
        line.y0 < line.page_height * 0.035 or line.y0 > line.page_height * 0.955
    ):
        return None
    if INLINE_ABSTRACT_RE.match(text) and line.page_num <= 2:
        return "abstract"

    # Regular heading lines should not look like normal sentences ending in a period
    if text.endswith((".", "。")) and not re.match(r"^\d+\.$", text):
        return None

    layout_ok = (
        line.is_bold
        or line.max_size >= body_size * 0.98
        or text.isupper()
        or len(text) <= 45
    )
    if not layout_ok:
        return None

    for key, pattern in SECTION_HEADING_PATTERNS:
        if pattern.match(text):
            return key
    return None


def _extract_last_intro_paragraph(
    doc: pymupdf.Document,
    start_page: int,
    start_y0: float,
    end_page: int,
    end_y0: Optional[float],
) -> Tuple[Optional[int], str]:
    candidates: List[Tuple[int, float, str]] = []
    for pnum in range(start_page, end_page + 1):
        page = doc[pnum - 1]
        h = float(page.rect.height or 792.0)
        blocks = page.get_text("blocks")
        for b in sorted(blocks, key=lambda x: (round(float(x[1]), 1), round(float(x[0]), 1))):
            if len(b) < 5:
                continue
            y0, y1, raw_txt = float(b[1]), float(b[3]), str(b[4] or "")
            if y0 < h * 0.05 or y1 > h * 0.95:
                continue
            if pnum == start_page and y0 < start_y0 - 2.0:
                continue
            if pnum == end_page and end_y0 is not None and y0 >= end_y0 - 2.0:
                continue
            clean = re.sub(r"\s+", " ", raw_txt).strip()
            if not clean:
                continue
            if SECTION_HEADING_PATTERNS[1][1].match(clean):
                continue
            if re.match(r"^(?:Fig\.?|Figure|Table)\s*\d+", clean, re.IGNORECASE):
                continue
            candidates.append((pnum, y0, clean))

    substantive = [c for c in candidates if len(c[2]) >= 35]
    chosen = substantive[-1] if substantive else (candidates[-1] if candidates else None)
    if chosen:
        return chosen[0], chosen[2][:1200]
    return end_page, ""


def _scan_funding_and_competing(
    lines: List[LineInfo],
    disc_range: Optional[Tuple[int, int]],
) -> Tuple[Optional[int], Optional[int], str]:
    funding_page: Optional[int] = None
    competing_page: Optional[int] = None
    snippets: List[str] = []

    for idx, ln in enumerate(lines):
        # Avoid capturing casual sentences inside Discussion body unless it's a clear heading/tail
        is_explicit_decl = bool(
            re.match(
                rf"^{NUM_PREFIX}(?:funding|acknowledg(?:e)?ments?|competing\s+(?:financial\s+)?interests?|"
                r"conflicts?\s+of\s+interest|declaration\s+of\s+(?:competing\s+)?interests?)\b",
                ln.text,
                re.IGNORECASE,
            )
        )
        if disc_range and disc_range[0] <= ln.page_num <= disc_range[1] and not is_explicit_decl:
            continue

        if funding_page is None and FUNDING_RE.search(ln.text):
            funding_page = ln.page_num
            chunk = " ".join(l.text for l in lines[idx : idx + 3] if l.page_num == ln.page_num)
            snippets.append(chunk[:300])

        if competing_page is None and COMPETING_RE.search(ln.text):
            competing_page = ln.page_num
            chunk = " ".join(l.text for l in lines[idx : idx + 3] if l.page_num == ln.page_num)
            if chunk[:300] not in snippets:
                snippets.append(chunk[:300])

    return funding_page, competing_page, "\n".join(snippets)[:600]


def _normalize_heading_text(raw_line: str) -> str:
    """Strip Markdown heading markers (#, **) before checking academic section regexes."""
    s = (raw_line or "").strip()
    s = re.sub(r"^#{1,6}\s+", "", s).strip()
    if (s.startswith("**") and s.endswith("**") and len(s) > 4) or (
        s.startswith("__") and s.endswith("__") and len(s) > 4
    ):
        s = s[2:-2].strip()
    return s


def evaluate_needs_ocr(pages_raw: List[Dict[str, Any]]) -> bool:
    """Detect scanned or sparse-text PDFs (avg effective chars < 120 or >=50% blank pages)."""
    if not pages_raw:
        return True
    counts = [len(re.sub(r"\s+", "", str(p.get("text") or ""))) for p in pages_raw]
    avg_chars = sum(counts) / max(1, len(counts))
    sparse_ratio = sum(1 for c in counts if c < 40) / max(1, len(counts))
    return avg_chars < 120 or (len(counts) >= 2 and sparse_ratio >= 0.5)


def _extract_pymupdf_structure(
    pdf_bytes: bytes, filename: str
) -> Tuple[str, int, List[int], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        total_pages = len(doc)
        if total_pages < 1:
            raise ValueError("PDF 文档不包含任何页面")

        lines, pages_raw, body_size = _extract_page_lines(doc)
        title = _extract_title(doc, lines, filename)

        raw_anchors: List[SectionAnchor] = []
        seen_primary: set[str] = set()
        for idx, ln in enumerate(lines):
            key = _match_heading(ln, body_size)
            if not key:
                continue
            if key == "discussion_conclusion":
                if "discussion_conclusion" in seen_primary:
                    continue
                seen_primary.add(key)
                raw_anchors.append(SectionAnchor(key, ln.page_num, ln.y0, idx, ln.text))
            elif key == "_tail":
                raw_anchors.append(SectionAnchor(key, ln.page_num, ln.y0, idx, ln.text))
            else:
                if key in seen_primary:
                    continue
                seen_primary.add(key)
                raw_anchors.append(SectionAnchor(key, ln.page_num, ln.y0, idx, ln.text))

        sections: Dict[str, Dict[str, Any]] = {
            "metadata": {
                "detected": True,
                "start_page": 1,
                "end_page": 1,
                "text": "",
                "funding_page": None,
                "competing_interests_page": None,
                "funding_text": "",
            },
            "abstract": {"detected": False, "start_page": None, "end_page": None, "text": ""},
            "introduction": {
                "detected": False,
                "start_page": None,
                "end_page": None,
                "text": "",
                "last_paragraph_page": None,
                "last_paragraph_text": "",
            },
            "methods": {"detected": False, "start_page": None, "end_page": None, "text": ""},
            "results": {"detected": False, "start_page": None, "end_page": None, "text": ""},
            "discussion_conclusion": {
                "detected": False,
                "start_page": None,
                "end_page": None,
                "text": "",
                "redacted": False,
            },
            "references": {"detected": False, "start_page": None, "end_page": None, "text": ""},
        }

        first_p1_anchor = next((a for a in raw_anchors if a.page_num == 1), None)
        if first_p1_anchor is not None:
            meta_lines = [ln.text for ln in lines[: first_p1_anchor.line_index] if ln.page_num == 1]
            sections["metadata"]["text"] = "\n".join(meta_lines).strip()[:1500]
        else:
            sections["metadata"]["text"] = pages_raw[0]["text"][:1500]

        for a_idx, anchor in enumerate(raw_anchors):
            if anchor.key == "_tail":
                continue

            next_anchor: Optional[SectionAnchor] = None
            for cand in raw_anchors[a_idx + 1 :]:
                next_anchor = cand
                break

            start_idx = anchor.line_index
            end_idx = next_anchor.line_index if next_anchor is not None else len(lines)
            slice_lines = lines[start_idx:end_idx]

            start_page = anchor.page_num
            if slice_lines:
                end_page = max(ln.page_num for ln in slice_lines)
            elif next_anchor is not None:
                end_page = max(start_page, next_anchor.page_num - 1)
            else:
                end_page = total_pages

            body_texts: List[str] = []
            for j, ln in enumerate(slice_lines):
                if j == 0:
                    inline_m = INLINE_ABSTRACT_RE.match(ln.text) if anchor.key == "abstract" else None
                    if inline_m:
                        body_texts.append((inline_m.group(1) or inline_m.group(2) or "").strip())
                    continue
                body_texts.append(ln.text)

            sec_text = "\n".join(body_texts).strip()
            sections[anchor.key]["detected"] = True
            sections[anchor.key]["start_page"] = start_page
            sections[anchor.key]["end_page"] = end_page
            sections[anchor.key]["text"] = sec_text

            if anchor.key == "introduction":
                end_y0 = (
                    next_anchor.y0
                    if (next_anchor is not None and next_anchor.page_num == end_page)
                    else None
                )
                last_p, last_txt = _extract_last_intro_paragraph(
                    doc, start_page, anchor.y0, end_page, end_y0
                )
                sections["introduction"]["last_paragraph_page"] = last_p
                sections["introduction"]["last_paragraph_text"] = last_txt

        disc_sec = sections["discussion_conclusion"]
        disc_range = (
            (int(disc_sec["start_page"]), int(disc_sec["end_page"] or total_pages))
            if disc_sec["detected"] and disc_sec["start_page"]
            else None
        )
        funding_page, competing_page, funding_text = _scan_funding_and_competing(lines, disc_range)
        sections["metadata"]["funding_page"] = funding_page
        sections["metadata"]["competing_interests_page"] = competing_page
        sections["metadata"]["funding_text"] = funding_text

        figure_pages = sorted(
            {p["page_num"] for p in pages_raw if FIGURE_REF_RE.search(p["text"])}
        )

    return title, total_pages, figure_pages, sections, pages_raw


def parse_pdf_bytes(pdf_bytes: bytes, filename: str) -> Dict[str, Any]:
    if not pdf_bytes or not pdf_bytes.lstrip()[:5].startswith(b"%PDF-"):
        raise ValueError("上传文件不是有效的 PDF 文档")

    sha256_hex = hashlib.sha256(pdf_bytes).hexdigest()
    paper_id = uuid.uuid4().hex[:12]
    now = _now_iso()

    title, total_pages, figure_pages, sections, pages_raw = _extract_pymupdf_structure(
        pdf_bytes, filename
    )
    needs_ocr = evaluate_needs_ocr(pages_raw)

    parsed_record: Dict[str, Any] = {
        "paper_id": paper_id,
        "filename": Path(filename).name or "document.pdf",
        "title": title,
        "sha256": sha256_hex,
        "total_pages": total_pages,
        "figure_pages": figure_pages,
        "discussion_start_page": sections["discussion_conclusion"]["start_page"],
        "created_at": now,
        "updated_at": now,
        "parse_engine": "pymupdf",
        "parse_engine_name": "PyMuPDF",
        "needs_ocr": needs_ocr,
        "ocr_updated_at": None,
        "extracted_figures_count": 0,
        "calibrated_sections": [],
        "sections": sections,
        "pages": pages_raw,
    }

    paper_dir = get_paper_dir(paper_id)
    paper_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_bytes(paper_dir / "original.pdf", pdf_bytes)
    upsert_paper_record(parsed_record)
    _atomic_write_text(
        paper_dir / "parsed.json",
        json.dumps(parsed_record, ensure_ascii=False, indent=2) + "\n",
    )
    return parsed_record


def load_paper_raw(paper_id: str) -> Dict[str, Any]:
    validate_paper_id(paper_id)
    record = get_paper_record(paper_id)
    if record is None:
        raise FileNotFoundError(f"未找到论文记录: {paper_id}")
    return record


def list_papers() -> List[PaperSummary]:
    return list_paper_summaries()


def delete_paper(paper_id: str) -> None:
    """Safely delete a paper from SQLite (cascading its session) and remove its local directory."""
    paper_dir = get_paper_dir(paper_id)
    papers_root = get_papers_root()
    existed_in_db = delete_paper_records(paper_id)
    existed_on_disk = paper_dir.exists()

    if not existed_in_db and not existed_on_disk:
        raise FileNotFoundError(f"未找到论文记录: {paper_id}")

    if existed_on_disk:
        if paper_dir.is_symlink() or paper_dir == papers_root or not paper_dir.is_relative_to(papers_root):
            raise ValueError("拒绝删除越界目录")
        shutil.rmtree(paper_dir)


def _strip_discussion_from_page_text(page_text: str, is_shared_start_page: bool) -> str:
    """Physically strip discussion text from a page.
    On a shared start page (where a prior section ends before Discussion), preserve only lines strictly
    before the Discussion/Conclusion heading; otherwise wipe the entire page text.
    """
    if not is_shared_start_page:
        return ""
    kept: List[str] = []
    found_heading = False
    for raw_line in page_text.splitlines():
        normalized = _normalize_heading_text(raw_line)
        if DISCUSSION_LINE_RE.match(normalized):
            found_heading = True
            break
        kept.append(raw_line)
    if not found_heading:
        return ""
    return "\n".join(kept).strip()


def sanitize_paper_detail(raw_data: Dict[str, Any], include_discussion: bool) -> PaperDetail:
    data = copy.deepcopy(raw_data)
    disc = data["sections"]["discussion_conclusion"]

    if not include_discussion:
        disc["text"] = ""
        disc["redacted"] = True

        if disc.get("detected") and disc.get("start_page"):
            d_start = int(disc["start_page"])
            d_end = int(disc.get("end_page") or data["total_pages"])

            # Check if another non-discussion section ends on d_start
            shared_start = any(
                key not in ("discussion_conclusion", "metadata")
                and sec.get("detected")
                and sec.get("end_page") == d_start
                and (sec.get("start_page") or d_start) <= d_start
                for key, sec in data["sections"].items()
            )

            for page in data.get("pages", []):
                pnum = int(page["page_num"])
                if d_start <= pnum <= d_end:
                    page["text"] = _strip_discussion_from_page_text(
                        page.get("text", ""),
                        is_shared_start_page=(pnum == d_start and shared_start),
                    )
                    page["redacted"] = True

            # Ensure no overlapping non-discussion section leaks redacted discussion pages
            sanitized_pages = data.get("pages", [])
            for key, sec in data["sections"].items():
                if key in ("discussion_conclusion", "metadata") or not sec.get("detected"):
                    continue
                s_start = sec.get("start_page")
                s_end = sec.get("end_page")
                if s_start is None or s_end is None:
                    continue
                if not (int(s_end) < d_start or int(s_start) > d_end):
                    sec["text"] = _aggregate_pages_text(
                        sanitized_pages, int(s_start), int(s_end)
                    )
    else:
        disc["redacted"] = False

    return PaperDetail.model_validate(data)


def _aggregate_pages_text(pages: List[Dict[str, Any]], start_page: int, end_page: int) -> str:
    chunks = [
        p.get("text", "").strip()
        for p in pages
        if start_page <= int(p["page_num"]) <= end_page and p.get("text", "").strip()
    ]
    return "\n\n".join(chunks)


def apply_sections_patch(paper_id: str, patch_req: PaperSectionsPatchRequest) -> Dict[str, Any]:
    raw_data = load_paper_raw(paper_id)
    total_pages = int(raw_data["total_pages"])
    sections = raw_data["sections"]
    pages = raw_data.get("pages", [])

    for key, patch in patch_req.sections.items():
        if key not in VALID_SECTION_KEYS:
            raise ValueError(f"不支持的章节标识: {key}")

        sec = sections[key]

        # Validate bounds on all explicitly supplied page numbers
        for field_name in (
            "start_page",
            "end_page",
            "last_paragraph_page",
            "funding_page",
            "competing_interests_page",
        ):
            val = getattr(patch, field_name)
            if val is not None and not (1 <= val <= total_pages):
                raise ValueError(
                    f"章节 {key}.{field_name}={val} 超出总页数范围 (1..{total_pages})"
                )

        if patch.detected is False:
            sec["detected"] = False
            sec["start_page"] = None
            sec["end_page"] = None
            sec["text"] = ""
            if key == "introduction":
                sec["last_paragraph_page"] = None
                sec["last_paragraph_text"] = ""
            continue

        new_start = patch.start_page if patch.start_page is not None else sec.get("start_page")
        new_end = patch.end_page if patch.end_page is not None else sec.get("end_page")

        if patch.start_page is not None or patch.end_page is not None:
            if new_start is None and new_end is not None:
                new_start = new_end
            if new_end is None and new_start is not None:
                new_end = new_start
            if new_start is not None and new_end is not None:
                if new_start > new_end:
                    raise ValueError(
                        f"章节 {key} 起始页 ({new_start}) 不能大于结束页 ({new_end})"
                    )
                sec["detected"] = True
                sec["start_page"] = new_start
                sec["end_page"] = new_end
                sec["text"] = _aggregate_pages_text(pages, new_start, new_end)

        if patch.detected is True:
            sec["detected"] = True

        if key == "introduction":
            if patch.last_paragraph_page is not None:
                sec["last_paragraph_page"] = patch.last_paragraph_page
            elif patch.end_page is not None or patch.start_page is not None:
                sec["last_paragraph_page"] = sec.get("end_page")

        if key == "metadata":
            if patch.funding_page is not None:
                sec["funding_page"] = patch.funding_page
            if patch.competing_interests_page is not None:
                sec["competing_interests_page"] = patch.competing_interests_page

    disc = sections["discussion_conclusion"]
    raw_data["discussion_start_page"] = disc.get("start_page") if disc.get("detected") else None
    existing_cal = set(raw_data.get("calibrated_sections") or [])
    existing_cal.update(patch_req.sections.keys())
    raw_data["calibrated_sections"] = sorted(existing_cal)
    raw_data["updated_at"] = _now_iso()

    upsert_paper_record(raw_data)
    paper_dir = get_paper_dir(paper_id)
    if paper_dir.is_dir():
        _atomic_write_text(
            paper_dir / "parsed.json",
            json.dumps(raw_data, ensure_ascii=False, indent=2) + "\n",
        )
    return raw_data


def detect_sections_from_markdown_pages(
    pages_raw: List[Dict[str, Any]], total_pages: int
) -> Tuple[Dict[str, Dict[str, Any]], List[int]]:
    """Detect academic sections & figure pages from OCR-produced per-page Markdown."""
    flat_lines: List[Tuple[int, str]] = []
    for p in pages_raw:
        pnum = int(p["page_num"])
        for raw_ln in str(p.get("text") or "").splitlines():
            clean = raw_ln.strip()
            if clean:
                flat_lines.append((pnum, clean))

    anchors: List[Tuple[str, int, int, str]] = []  # (key, page_num, line_idx, raw_line)
    seen_primary: set[str] = set()
    for idx, (pnum, raw_ln) in enumerate(flat_lines):
        cand = _normalize_heading_text(raw_ln)
        if not cand or len(cand) > 95:
            continue
        if INLINE_ABSTRACT_RE.match(cand) and pnum <= 2:
            key: Optional[str] = "abstract"
        else:
            key = None
            if not (cand.endswith((".", "。")) and not re.match(r"^\d+\.$", cand)):
                for sec_key, pattern in SECTION_HEADING_PATTERNS:
                    if pattern.match(cand):
                        key = sec_key
                        break
        if not key:
            continue
        if key == "_tail":
            anchors.append((key, pnum, idx, raw_ln))
        elif key not in seen_primary:
            seen_primary.add(key)
            anchors.append((key, pnum, idx, raw_ln))

    sections: Dict[str, Dict[str, Any]] = {
        "metadata": {
            "detected": True,
            "start_page": 1,
            "end_page": 1,
            "text": "",
            "funding_page": None,
            "competing_interests_page": None,
            "funding_text": "",
        },
        "abstract": {"detected": False, "start_page": None, "end_page": None, "text": ""},
        "introduction": {
            "detected": False,
            "start_page": None,
            "end_page": None,
            "text": "",
            "last_paragraph_page": None,
            "last_paragraph_text": "",
        },
        "methods": {"detected": False, "start_page": None, "end_page": None, "text": ""},
        "results": {"detected": False, "start_page": None, "end_page": None, "text": ""},
        "discussion_conclusion": {
            "detected": False,
            "start_page": None,
            "end_page": None,
            "text": "",
            "redacted": False,
        },
        "references": {"detected": False, "start_page": None, "end_page": None, "text": ""},
    }

    first_p1 = next((a for a in anchors if a[1] == 1), None)
    if first_p1 is not None:
        sections["metadata"]["text"] = "\n".join(
            ln for pnum, ln in flat_lines[: first_p1[2]] if pnum == 1
        ).strip()[:1500]
    elif pages_raw:
        sections["metadata"]["text"] = str(pages_raw[0].get("text") or "")[:1500]

    for a_idx, (key, start_p, line_idx, raw_ln) in enumerate(anchors):
        if key == "_tail":
            continue
        next_a = anchors[a_idx + 1] if (a_idx + 1) < len(anchors) else None
        end_idx = next_a[2] if next_a is not None else len(flat_lines)
        slice_items = flat_lines[line_idx:end_idx]

        end_p = max(p for p, _ in slice_items) if slice_items else total_pages
        body_lines: List[str] = []
        for j, (_, ln) in enumerate(slice_items):
            if j == 0:
                norm0 = _normalize_heading_text(ln)
                inline_m = INLINE_ABSTRACT_RE.match(norm0) if key == "abstract" else None
                if inline_m:
                    body_lines.append((inline_m.group(1) or inline_m.group(2) or "").strip())
                continue
            body_lines.append(ln)

        sec_text = "\n".join(body_lines).strip()
        sections[key]["detected"] = True
        sections[key]["start_page"] = start_p
        sections[key]["end_page"] = end_p
        sections[key]["text"] = sec_text

        if key == "introduction":
            intro_paras = [p.strip() for p in re.split(r"\n{2,}", sec_text) if len(p.strip()) >= 30]
            sections["introduction"]["last_paragraph_page"] = end_p
            sections["introduction"]["last_paragraph_text"] = (
                intro_paras[-1][:1200] if intro_paras else sec_text[-1200:]
            )

    # Funding & competing interests scan
    disc_sec = sections["discussion_conclusion"]
    disc_range = (
        (int(disc_sec["start_page"]), int(disc_sec["end_page"] or total_pages))
        if disc_sec["detected"] and disc_sec["start_page"]
        else None
    )
    funding_page: Optional[int] = None
    competing_page: Optional[int] = None
    snippets: List[str] = []
    for idx, (pnum, ln) in enumerate(flat_lines):
        norm = _normalize_heading_text(ln)
        is_decl = bool(
            re.match(
                rf"^{NUM_PREFIX}(?:funding|acknowledg(?:e)?ments?|competing\s+(?:financial\s+)?interests?|"
                r"conflicts?\s+of\s+interest|declaration\s+of\s+(?:competing\s+)?interests?)\b",
                norm,
                re.IGNORECASE,
            )
        )
        if disc_range and disc_range[0] <= pnum <= disc_range[1] and not is_decl:
            continue
        if funding_page is None and FUNDING_RE.search(norm):
            funding_page = pnum
            chunk = " ".join(l for p, l in flat_lines[idx : idx + 3] if p == pnum)[:300]
            snippets.append(chunk)
        if competing_page is None and COMPETING_RE.search(norm):
            competing_page = pnum
            chunk = " ".join(l for p, l in flat_lines[idx : idx + 3] if p == pnum)[:300]
            if chunk not in snippets:
                snippets.append(chunk)

    sections["metadata"]["funding_page"] = funding_page
    sections["metadata"]["competing_interests_page"] = competing_page
    sections["metadata"]["funding_text"] = "\n".join(snippets)[:600]

    figure_pages = sorted(
        {int(p["page_num"]) for p in pages_raw if FIGURE_REF_RE.search(str(p.get("text") or ""))}
    )
    return sections, figure_pages


def _merge_calibrated_sections(
    old_sections: Dict[str, Dict[str, Any]],
    auto_sections: Dict[str, Dict[str, Any]],
    calibrated_keys: set[str],
    pages_new: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Preserve user-calibrated section page boundaries while refreshing section text from new pages."""
    merged = copy.deepcopy(auto_sections)
    for key in calibrated_keys:
        if key not in old_sections or key not in merged:
            continue
        old_sec = copy.deepcopy(old_sections[key])
        if not old_sec.get("detected"):
            old_sec["start_page"] = None
            old_sec["end_page"] = None
            old_sec["text"] = ""
            if key == "introduction":
                old_sec["last_paragraph_page"] = None
                old_sec["last_paragraph_text"] = ""
            merged[key] = old_sec
            continue

        s_start = old_sec.get("start_page")
        s_end = old_sec.get("end_page")
        if s_start is not None and s_end is not None:
            old_sec["text"] = _aggregate_pages_text(pages_new, int(s_start), int(s_end))
        if key == "introduction":
            lp = old_sec.get("last_paragraph_page") or s_end
            if lp is not None:
                p_txt = _aggregate_pages_text(pages_new, int(lp), int(lp))
                paras = [p.strip() for p in re.split(r"\n{2,}", p_txt) if p.strip()]
                old_sec["last_paragraph_text"] = paras[-1][:1200] if paras else p_txt[-1200:]
        merged[key] = old_sec
    return merged


def _save_extracted_figures(paper_id: str, figures: List[Any]) -> int:
    paper_dir = get_paper_dir(paper_id)
    fig_dir = paper_dir / "extracted_figures"
    if fig_dir.exists() and not fig_dir.is_symlink():
        shutil.rmtree(fig_dir, ignore_errors=True)
    if not figures:
        return 0
    fig_dir.mkdir(parents=True, exist_ok=True)
    saved_count = 0
    for fig in figures:
        leaf = Path(str(getattr(fig, "filename", "") or "")).name
        if not leaf or leaf in (".", ".."):
            leaf = f"figure_{saved_count + 1}.png"
        safe_leaf = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", leaf)
        target = (fig_dir / safe_leaf).resolve()
        if not target.is_relative_to(fig_dir.resolve()):
            continue
        _atomic_write_bytes(target, getattr(fig, "content_bytes", b""))
        saved_count += 1
    return saved_count


async def reparse_paper(
    paper_id: str,
    *,
    engine_id: Optional[str],
    ocr_router: Any,
    ocr_store: Any,
) -> Dict[str, Any]:
    """Re-parse an existing paper via an OCR engine chain or local PyMuPDF while conserving calibrated boundaries."""
    from app.services.ocr_adapters.base import OcrProviderError

    raw_data = load_paper_raw(paper_id)
    pdf_path, filename = get_original_pdf_path(paper_id)
    pdf_bytes = pdf_path.read_bytes()
    total_pages = int(raw_data["total_pages"])
    calibrated_keys = set(raw_data.get("calibrated_sections") or [])
    old_sections = raw_data.get("sections") or {}
    now = _now_iso()

    used_ocr_fallback = False
    ocr_notice: Optional[str] = None

    if engine_id == "pymupdf":
        _, _, figure_pages, auto_sections, pages_new = _extract_pymupdf_structure(
            pdf_bytes, filename
        )
        merged_sections = _merge_calibrated_sections(
            old_sections, auto_sections, calibrated_keys, pages_new
        )
        raw_data["pages"] = pages_new
        raw_data["sections"] = merged_sections
        raw_data["figure_pages"] = figure_pages
        raw_data["discussion_start_page"] = (
            merged_sections["discussion_conclusion"].get("start_page")
            if merged_sections["discussion_conclusion"].get("detected")
            else None
        )
        raw_data["parse_engine"] = "pymupdf"
        raw_data["parse_engine_name"] = "PyMuPDF"
        raw_data["needs_ocr"] = evaluate_needs_ocr(pages_new)
        raw_data["ocr_updated_at"] = now
        raw_data["updated_at"] = now
    else:
        routing = ocr_store.get_routing()
        try:
            ocr_result = await ocr_router.parse_pdf(
                pdf_bytes,
                filename=filename,
                preferred_engine_id=engine_id,
            )
            pages_new = [
                {"page_num": p.page_num, "text": p.markdown, "redacted": False}
                for p in ocr_result.pages
            ]
            auto_sections, figure_pages = detect_sections_from_markdown_pages(
                pages_new, total_pages
            )
            merged_sections = _merge_calibrated_sections(
                old_sections, auto_sections, calibrated_keys, pages_new
            )
            extracted_count = _save_extracted_figures(
                paper_id, ocr_result.extracted_figures
            )
            if ocr_result.extracted_figures:
                fig_pages_from_ocr = {
                    int(f.page_num)
                    for f in ocr_result.extracted_figures
                    if isinstance(f.page_num, int) and 1 <= f.page_num <= total_pages
                }
                figure_pages = sorted(set(figure_pages) | fig_pages_from_ocr)

            raw_data["pages"] = pages_new
            raw_data["sections"] = merged_sections
            raw_data["figure_pages"] = figure_pages
            raw_data["discussion_start_page"] = (
                merged_sections["discussion_conclusion"].get("start_page")
                if merged_sections["discussion_conclusion"].get("detected")
                else None
            )
            raw_data["parse_engine"] = ocr_result.provider_type
            raw_data["parse_engine_name"] = ocr_result.engine_name
            raw_data["needs_ocr"] = evaluate_needs_ocr(pages_new)
            raw_data["ocr_updated_at"] = now
            raw_data["extracted_figures_count"] = extracted_count
            raw_data["updated_at"] = now
            used_ocr_fallback = ocr_result.used_fallback
            if ocr_result.used_fallback:
                ocr_notice = f"主 OCR 引擎异常，已自动回退至备用引擎：{ocr_result.engine_name}"
        except OcrProviderError as exc:
            if not routing.fallback_to_pymupdf:
                raise
            # Graceful fallback to local PyMuPDF baseline
            _, _, figure_pages, auto_sections, pages_new = _extract_pymupdf_structure(
                pdf_bytes, filename
            )
            merged_sections = _merge_calibrated_sections(
                old_sections, auto_sections, calibrated_keys, pages_new
            )
            raw_data["pages"] = pages_new
            raw_data["sections"] = merged_sections
            raw_data["figure_pages"] = figure_pages
            raw_data["discussion_start_page"] = (
                merged_sections["discussion_conclusion"].get("start_page")
                if merged_sections["discussion_conclusion"].get("detected")
                else None
            )
            raw_data["parse_engine"] = "pymupdf"
            raw_data["parse_engine_name"] = "PyMuPDF"
            raw_data["needs_ocr"] = evaluate_needs_ocr(pages_new)
            raw_data["updated_at"] = now
            used_ocr_fallback = True
            ocr_notice = f"高精度 OCR 不可用，已自动回退本地 PyMuPDF（{exc.message}）"

    upsert_paper_record(raw_data)
    paper_dir = get_paper_dir(paper_id)
    if paper_dir.is_dir():
        _atomic_write_text(
            paper_dir / "parsed.json",
            json.dumps(raw_data, ensure_ascii=False, indent=2) + "\n",
        )

    response_data = copy.deepcopy(raw_data)
    response_data["used_ocr_fallback"] = used_ocr_fallback
    response_data["ocr_notice"] = ocr_notice
    return response_data


def get_original_pdf_path(paper_id: str) -> Tuple[Path, str]:
    raw_data = load_paper_raw(paper_id)
    pdf_path = get_paper_dir(paper_id) / "original.pdf"
    if not pdf_path.is_file():
        raise FileNotFoundError(f"原始 PDF 文件不存在: {paper_id}")
    return pdf_path, str(raw_data.get("filename") or f"{paper_id}.pdf")


def render_page_png(paper_id: str, page_num: int) -> Path:
    raw_data = load_paper_raw(paper_id)
    total_pages = int(raw_data["total_pages"])
    if not (1 <= page_num <= total_pages):
        raise ValueError(f"页码 {page_num} 超出范围 (1..{total_pages})")

    paper_dir = get_paper_dir(paper_id)
    sha_prefix = str(raw_data.get("sha256", ""))[:12] or "nocache"
    cache_path = paper_dir / "pages_cache" / f"page_{page_num}_2x_{sha_prefix}.png"
    if cache_path.is_file() and cache_path.stat().st_size > 0:
        return cache_path

    pdf_path = paper_dir / "original.pdf"
    if not pdf_path.is_file():
        raise FileNotFoundError(f"原始 PDF 文件不存在: {paper_id}")

    with pymupdf.open(str(pdf_path)) as doc:
        page = doc[page_num - 1]
        # 2.0x scale on standard 72 DPI PDF -> 144 DPI crisp PNG
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
        png_bytes = pix.tobytes("png")

    _atomic_write_bytes(cache_path, png_bytes)
    return cache_path
