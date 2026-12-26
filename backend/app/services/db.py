"""SQLite local persistence layer with seamless legacy M2/M4 JSON auto-migration."""

from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.schemas.paper import PaperSummary
from app.schemas.session import ReadingSession

_DB_LOCK = threading.RLock()
_INITIALIZED_DBS: set[Path] = set()
_PAPER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def get_data_root() -> Path:
    env_dir = os.environ.get("CRITIREAD_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path(__file__).resolve().parents[2] / "data").resolve()


def get_papers_root() -> Path:
    return (get_data_root() / "papers").resolve()


def get_db_path() -> Path:
    return (get_data_root() / "critiread.db").resolve()


def reset_db_init_cache() -> None:
    """Clear in-process initialization tracking (used in tests simulating process restart)."""
    with _DB_LOCK:
        _INITIALIZED_DBS.clear()


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS papers (
            paper_id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            title TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            total_pages INTEGER NOT NULL,
            figure_pages_json TEXT NOT NULL DEFAULT '[]',
            discussion_start_page INTEGER,
            sections_json TEXT NOT NULL,
            pages_json TEXT NOT NULL,
            parse_engine TEXT NOT NULL DEFAULT 'pymupdf',
            parse_engine_name TEXT NOT NULL DEFAULT 'PyMuPDF',
            needs_ocr INTEGER NOT NULL DEFAULT 0,
            ocr_updated_at TEXT,
            extracted_figures_count INTEGER NOT NULL DEFAULT 0,
            calibrated_sections_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_papers_updated_at
            ON papers(updated_at DESC);

        CREATE TABLE IF NOT EXISTS sessions (
            paper_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL DEFAULT 'coach',
            direct_style TEXT NOT NULL DEFAULT 'two_stage',
            direct_stage_unlocked INTEGER NOT NULL DEFAULT 0,
            current_step INTEGER NOT NULL DEFAULT 1,
            sub_round INTEGER NOT NULL DEFAULT 1,
            messages_json TEXT NOT NULL DEFAULT '[]',
            checklist_json TEXT NOT NULL DEFAULT '[]',
            thread_notes_json TEXT NOT NULL DEFAULT '{}',
            panorama_json TEXT NOT NULL DEFAULT '{}',
            final_verdict TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (paper_id) REFERENCES papers(paper_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_sessions_updated_at
            ON sessions(updated_at DESC);
        """
    )

    # Idempotent column migration for existing M5 critiread.db files
    existing_cols = {
        row["name"] for row in conn.execute("PRAGMA table_info(papers)").fetchall()
    }
    m6_columns = (
        ("parse_engine", "TEXT NOT NULL DEFAULT 'pymupdf'"),
        ("parse_engine_name", "TEXT NOT NULL DEFAULT 'PyMuPDF'"),
        ("needs_ocr", "INTEGER NOT NULL DEFAULT 0"),
        ("ocr_updated_at", "TEXT"),
        ("extracted_figures_count", "INTEGER NOT NULL DEFAULT 0"),
        ("calibrated_sections_json", "TEXT NOT NULL DEFAULT '[]'"),
    )
    for col_name, col_def in m6_columns:
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE papers ADD COLUMN {col_name} {col_def}")


def _insert_paper_if_missing(conn: sqlite3.Connection, record: Dict[str, Any]) -> bool:
    paper_id = str(record.get("paper_id") or "").strip()
    if not _PAPER_ID_RE.fullmatch(paper_id):
        return False
    exists = conn.execute(
        "SELECT 1 FROM papers WHERE paper_id = ?", (paper_id,)
    ).fetchone()
    if exists is not None:
        return False

    conn.execute(
        """
        INSERT INTO papers (
            paper_id, filename, title, sha256, total_pages,
            figure_pages_json, discussion_start_page,
            sections_json, pages_json,
            parse_engine, parse_engine_name, needs_ocr,
            ocr_updated_at, extracted_figures_count, calibrated_sections_json,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            paper_id,
            str(record.get("filename") or f"{paper_id}.pdf"),
            str(record.get("title") or paper_id),
            str(record.get("sha256") or ""),
            int(record.get("total_pages") or 1),
            json.dumps(record.get("figure_pages") or [], ensure_ascii=False),
            record.get("discussion_start_page"),
            json.dumps(record.get("sections") or {}, ensure_ascii=False),
            json.dumps(record.get("pages") or [], ensure_ascii=False),
            str(record.get("parse_engine") or "pymupdf"),
            str(record.get("parse_engine_name") or "PyMuPDF"),
            1 if record.get("needs_ocr") else 0,
            record.get("ocr_updated_at"),
            int(record.get("extracted_figures_count") or 0),
            json.dumps(record.get("calibrated_sections") or [], ensure_ascii=False),
            str(record.get("created_at") or ""),
            str(record.get("updated_at") or record.get("created_at") or ""),
        ),
    )
    return True


def _insert_session_if_missing(conn: sqlite3.Connection, session: ReadingSession) -> bool:
    paper_exists = conn.execute(
        "SELECT 1 FROM papers WHERE paper_id = ?", (session.paper_id,)
    ).fetchone()
    if paper_exists is None:
        return False
    session_exists = conn.execute(
        "SELECT 1 FROM sessions WHERE paper_id = ?", (session.paper_id,)
    ).fetchone()
    if session_exists is not None:
        return False

    conn.execute(
        """
        INSERT INTO sessions (
            paper_id, mode, direct_style, direct_stage_unlocked,
            current_step, sub_round, messages_json, checklist_json,
            thread_notes_json, panorama_json, final_verdict,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session.paper_id,
            session.mode,
            session.direct_style,
            1 if session.direct_stage_unlocked else 0,
            session.current_step,
            session.sub_round,
            json.dumps([m.model_dump() for m in session.messages], ensure_ascii=False),
            json.dumps([c.model_dump() for c in session.checklist], ensure_ascii=False),
            json.dumps(session.thread_notes.model_dump(), ensure_ascii=False),
            json.dumps(session.panorama.model_dump(), ensure_ascii=False),
            session.final_verdict,
            session.created_at,
            session.updated_at,
        ),
    )
    return True


def _migrate_legacy_files_locked(conn: sqlite3.Connection) -> None:
    papers_root = get_papers_root()
    if not papers_root.is_dir():
        return

    for entry in sorted(papers_root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.is_symlink():
            continue
        if not _PAPER_ID_RE.fullmatch(entry.name):
            continue

        parsed_path = entry / "parsed.json"
        if parsed_path.is_file():
            try:
                parsed_data = json.loads(parsed_path.read_text(encoding="utf-8"))
                if isinstance(parsed_data, dict):
                    parsed_data.setdefault("paper_id", entry.name)
                    _insert_paper_if_missing(conn, parsed_data)
            except Exception:
                # Ignore corrupted legacy folder without breaking startup
                continue

        session_path = entry / "session.json"
        if session_path.is_file():
            try:
                raw_sess = json.loads(session_path.read_text(encoding="utf-8"))
                if isinstance(raw_sess, dict):
                    raw_sess.setdefault("paper_id", entry.name)
                    validated = ReadingSession.model_validate(raw_sess)
                    _insert_session_if_missing(conn, validated)
            except Exception:
                continue


def init_and_migrate_db() -> Path:
    """Initialize SQLite schema and migrate any legacy M2/M4 JSON records not yet in DB."""
    db_path = get_db_path()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            with conn:
                _create_schema(conn)
                _migrate_legacy_files_locked(conn)
        _INITIALIZED_DBS.add(db_path)
    return db_path


def ensure_db_ready() -> Path:
    db_path = get_db_path()
    with _DB_LOCK:
        if db_path not in _INITIALIZED_DBS or not db_path.is_file():
            return init_and_migrate_db()
    return db_path


def upsert_paper_record(record: Dict[str, Any]) -> None:
    db_path = ensure_db_ready()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO papers (
                        paper_id, filename, title, sha256, total_pages,
                        figure_pages_json, discussion_start_page,
                        sections_json, pages_json,
                        parse_engine, parse_engine_name, needs_ocr,
                        ocr_updated_at, extracted_figures_count, calibrated_sections_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(paper_id) DO UPDATE SET
                        filename = excluded.filename,
                        title = excluded.title,
                        sha256 = excluded.sha256,
                        total_pages = excluded.total_pages,
                        figure_pages_json = excluded.figure_pages_json,
                        discussion_start_page = excluded.discussion_start_page,
                        sections_json = excluded.sections_json,
                        pages_json = excluded.pages_json,
                        parse_engine = excluded.parse_engine,
                        parse_engine_name = excluded.parse_engine_name,
                        needs_ocr = excluded.needs_ocr,
                        ocr_updated_at = excluded.ocr_updated_at,
                        extracted_figures_count = excluded.extracted_figures_count,
                        calibrated_sections_json = excluded.calibrated_sections_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        record["paper_id"],
                        record["filename"],
                        record["title"],
                        record["sha256"],
                        int(record["total_pages"]),
                        json.dumps(record.get("figure_pages") or [], ensure_ascii=False),
                        record.get("discussion_start_page"),
                        json.dumps(record.get("sections") or {}, ensure_ascii=False),
                        json.dumps(record.get("pages") or [], ensure_ascii=False),
                        str(record.get("parse_engine") or "pymupdf"),
                        str(record.get("parse_engine_name") or "PyMuPDF"),
                        1 if record.get("needs_ocr") else 0,
                        record.get("ocr_updated_at"),
                        int(record.get("extracted_figures_count") or 0),
                        json.dumps(record.get("calibrated_sections") or [], ensure_ascii=False),
                        record["created_at"],
                        record.get("updated_at", record["created_at"]),
                    ),
                )


def _row_to_paper_record(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "paper_id": row["paper_id"],
        "filename": row["filename"],
        "title": row["title"],
        "sha256": row["sha256"],
        "total_pages": int(row["total_pages"]),
        "figure_pages": json.loads(row["figure_pages_json"] or "[]"),
        "discussion_start_page": row["discussion_start_page"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "parse_engine": row["parse_engine"] or "pymupdf",
        "parse_engine_name": row["parse_engine_name"] or "PyMuPDF",
        "needs_ocr": bool(row["needs_ocr"]),
        "ocr_updated_at": row["ocr_updated_at"],
        "extracted_figures_count": int(row["extracted_figures_count"] or 0),
        "calibrated_sections": json.loads(row["calibrated_sections_json"] or "[]"),
        "sections": json.loads(row["sections_json"] or "{}"),
        "pages": json.loads(row["pages_json"] or "[]"),
    }


def get_paper_record(paper_id: str) -> Optional[Dict[str, Any]]:
    db_path = ensure_db_ready()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE paper_id = ?", (paper_id,)
            ).fetchone()
            if row is None:
                return None
            return _row_to_paper_record(row)


def _compute_session_progress(row: sqlite3.Row) -> Dict[str, Any]:
    mode = row["s_mode"]
    if mode is None:
        return {
            "reading_mode": None,
            "current_step": 1,
            "is_completed": False,
            "has_session_activity": False,
            "last_read_at": row["updated_at"],
        }

    current_step = int(row["s_current_step"] or 1)
    direct_style = str(row["s_direct_style"] or "two_stage")
    direct_unlocked = bool(row["s_direct_stage_unlocked"])
    final_verdict = str(row["s_final_verdict"] or "").strip()

    try:
        messages = json.loads(row["s_messages_json"] or "[]")
    except Exception:
        messages = []
    try:
        checklist = json.loads(row["s_checklist_json"] or "[]")
    except Exception:
        checklist = []

    has_messages = len(messages) > 0
    has_checked = any(bool(item.get("checked")) for item in checklist if isinstance(item, dict))
    has_activity = has_messages or current_step > 1 or has_checked or bool(final_verdict)

    has_direct_assistant = any(
        isinstance(m, dict) and m.get("mode") == "direct" and m.get("role") == "assistant"
        for m in messages
    )
    has_stage2_assistant = any(
        isinstance(m, dict)
        and m.get("mode") == "direct"
        and m.get("role") == "assistant"
        and (m.get("direct_stage") == 2 or int(m.get("step") or 0) >= 6)
        for m in messages
    )

    if mode == "coach":
        is_completed = bool(final_verdict)
    else:
        is_completed = (
            (direct_style == "full" and has_direct_assistant)
            or (direct_style == "two_stage" and direct_unlocked and has_stage2_assistant)
        )

    p_updated = str(row["updated_at"] or "")
    s_updated = str(row["s_updated_at"] or "")
    last_read_at = max(p_updated, s_updated) if s_updated else p_updated

    return {
        "reading_mode": str(mode),
        "current_step": max(1, min(7, current_step)),
        "is_completed": is_completed,
        "has_session_activity": has_activity,
        "last_read_at": last_read_at,
    }


def list_paper_summaries() -> List[PaperSummary]:
    db_path = ensure_db_ready()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            rows = conn.execute(
                """
                SELECT
                    p.paper_id,
                    p.filename,
                    p.title,
                    p.sha256,
                    p.total_pages,
                    p.figure_pages_json,
                    p.discussion_start_page,
                    p.parse_engine,
                    p.parse_engine_name,
                    p.needs_ocr,
                    p.ocr_updated_at,
                    p.extracted_figures_count,
                    p.created_at,
                    p.updated_at,
                    s.mode AS s_mode,
                    s.direct_style AS s_direct_style,
                    s.direct_stage_unlocked AS s_direct_stage_unlocked,
                    s.current_step AS s_current_step,
                    s.messages_json AS s_messages_json,
                    s.checklist_json AS s_checklist_json,
                    s.final_verdict AS s_final_verdict,
                    s.updated_at AS s_updated_at
                FROM papers p
                LEFT JOIN sessions s ON p.paper_id = s.paper_id
                ORDER BY COALESCE(s.updated_at, p.updated_at) DESC, p.created_at DESC
                """
            ).fetchall()

    summaries: List[PaperSummary] = []
    for row in rows:
        prog = _compute_session_progress(row)
        summaries.append(
            PaperSummary(
                paper_id=row["paper_id"],
                filename=row["filename"],
                title=row["title"],
                sha256=row["sha256"],
                total_pages=int(row["total_pages"]),
                figure_pages=json.loads(row["figure_pages_json"] or "[]"),
                discussion_start_page=row["discussion_start_page"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                reading_mode=prog["reading_mode"],
                current_step=prog["current_step"],
                is_completed=prog["is_completed"],
                has_session_activity=prog["has_session_activity"],
                last_read_at=prog["last_read_at"],
                parse_engine=row["parse_engine"] or "pymupdf",
                parse_engine_name=row["parse_engine_name"] or "PyMuPDF",
                needs_ocr=bool(row["needs_ocr"]),
                ocr_updated_at=row["ocr_updated_at"],
                extracted_figures_count=int(row["extracted_figures_count"] or 0),
            )
        )
    return summaries


def get_session_record(paper_id: str) -> Optional[ReadingSession]:
    db_path = ensure_db_ready()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE paper_id = ?", (paper_id,)
            ).fetchone()
            if row is None:
                return None
            payload = {
                "paper_id": row["paper_id"],
                "mode": row["mode"],
                "direct_style": row["direct_style"],
                "direct_stage_unlocked": bool(row["direct_stage_unlocked"]),
                "current_step": int(row["current_step"]),
                "sub_round": int(row["sub_round"]),
                "messages": json.loads(row["messages_json"] or "[]"),
                "checklist": json.loads(row["checklist_json"] or "[]"),
                "thread_notes": json.loads(row["thread_notes_json"] or "{}"),
                "panorama": json.loads(row["panorama_json"] or "{}"),
                "final_verdict": row["final_verdict"] or "",
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            return ReadingSession.model_validate(payload)


def upsert_session_record(session: ReadingSession) -> ReadingSession:
    db_path = ensure_db_ready()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO sessions (
                        paper_id, mode, direct_style, direct_stage_unlocked,
                        current_step, sub_round, messages_json, checklist_json,
                        thread_notes_json, panorama_json, final_verdict,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(paper_id) DO UPDATE SET
                        mode = excluded.mode,
                        direct_style = excluded.direct_style,
                        direct_stage_unlocked = excluded.direct_stage_unlocked,
                        current_step = excluded.current_step,
                        sub_round = excluded.sub_round,
                        messages_json = excluded.messages_json,
                        checklist_json = excluded.checklist_json,
                        thread_notes_json = excluded.thread_notes_json,
                        panorama_json = excluded.panorama_json,
                        final_verdict = excluded.final_verdict,
                        updated_at = excluded.updated_at
                    """,
                    (
                        session.paper_id,
                        session.mode,
                        session.direct_style,
                        1 if session.direct_stage_unlocked else 0,
                        session.current_step,
                        session.sub_round,
                        json.dumps([m.model_dump() for m in session.messages], ensure_ascii=False),
                        json.dumps([c.model_dump() for c in session.checklist], ensure_ascii=False),
                        json.dumps(session.thread_notes.model_dump(), ensure_ascii=False),
                        json.dumps(session.panorama.model_dump(), ensure_ascii=False),
                        session.final_verdict,
                        session.created_at,
                        session.updated_at,
                    ),
                )
    return session


def delete_paper_records(paper_id: str) -> bool:
    db_path = ensure_db_ready()
    with _DB_LOCK:
        with contextlib.closing(_connect(db_path)) as conn:
            with conn:
                cur = conn.execute("DELETE FROM papers WHERE paper_id = ?", (paper_id,))
                return cur.rowcount > 0
