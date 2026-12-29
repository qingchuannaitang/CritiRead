"""Structured Nature 7-Step Markdown reading note generator and local vault saver."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.export import (
    ExportMarkdownResponse,
    ExportSaveRequest,
    ExportSaveResponse,
    ExportSettingsResponse,
    ExportSettingsUpdate,
    ExportStyle,
    OpenFolderResponse,
    PickFolderResponse,
    StorageMode,
)
from app.schemas.paper import PaperDetail
from app.schemas.session import ChecklistItem, ReadingSession
from app.services.db import get_data_root
from app.services.llm_router import ChatMessage, LLMRouter
from app.services.pdf_parser import load_paper_raw, sanitize_paper_detail
from app.services.session_engine import is_session_spoiler_locked, load_or_create_session

_EXPORT_SETTINGS_LOCK = threading.Lock()
STANDALONE_SUBDIRS: Tuple[str, ...] = ("notes", "cards", "figures")
DEFAULT_OBSIDIAN_SUBFOLDER = "CritiRead"
_YEAR_RE = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
_ZOTERO_PREFIX_RE = re.compile(r"^(.+?)\s*[-–—]\s*(?:19[89]\d|20[0-3]\d)\s*[-–—]\s*")
_ILLEGAL_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_ILLEGAL_SUBFOLDER_RE = re.compile(r'[<>:"|?*\x00-\x1f]+')
_AFFILIATION_NOISE_RE = re.compile(
    r"(?:university|hospital|institute|department|college|school|laboratory|center|centre|"
    r"academy|faculty|medical|science|@|http|doi:|received|accepted|published|correspondence|"
    r"大学|学院|医院|研究所|实验室|研究中心|科室|中国|德国|美国|英国|邮政编码|关键词|摘要|"
    r"收稿|修改稿|接受|在线发表|通讯作者|通信作者|基金|\b\d{5,6}\b|\bchina\b|\bgermany\b|\busa\b|\buk\b)",
    re.IGNORECASE,
)
_THINK_BLOCK_RE = re.compile(r"(?s)<think>.*?</think>")
_GLUED_HEADING_RE = re.compile(
    r"([^\n#`])(#{2,4}\s+(?:客观事实核对|概念校准|判断挑战|本次精读能力复盘|阶段[一二三]|Step\s*\d|三栏全景|稳健|核心|方法|对照|替代|终局|[\u4e00-\u9fff]))"
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CHINESE_HEADING_RE = re.compile(r"(?m)^(#{1,4}\s*.*[\u4e00-\u9fff].*)$")
_PANORAMA_TABLE_RE = re.compile(
    r"\|[^\n]*稳健[^\n]*\|[^\n]*不稳健[^\n]*\|[^\n]*结论强度[^\n]*\|\s*\n\|[-:\s|]+\|\s*\n((?:\|[^\n]+\|\s*(?:\n|$))+)"
)
_SINGLE_AUTHOR_RE = re.compile(
    r"^(?:[\u4e00-\u9fff]{2,4}\s*[（(][A-Za-z][A-Za-z\s.\-]{1,40}[)）]|"
    r"[A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+)"
    r"(?:\s*[a-zA-Z0-9,\s*†‡§]+)?$"
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _today_str() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _export_settings_path() -> Path:
    return (get_data_root() / "export_settings.json").resolve()


def get_default_standalone_dir() -> Path:
    """Resolve ~/Documents/CritiRead dynamically so tests overriding HOME stay fully isolated."""
    home_raw = os.environ.get("HOME", "").strip()
    home_path = Path(home_raw).expanduser() if home_raw else Path.home()
    return (home_path / "Documents" / "CritiRead").resolve()


def _ensure_standalone_dirs(root: Path) -> Path:
    expanded = root.expanduser()
    if expanded.exists() and not expanded.is_dir():
        raise ValueError(f"独立工作区路径不是文件夹：{expanded}")
    expanded.mkdir(parents=True, exist_ok=True)
    for sub in STANDALONE_SUBDIRS:
        sub_path = expanded / sub
        if sub_path.exists() and not sub_path.is_dir():
            raise ValueError(f"工作区子路径冲突（非文件夹）：{sub_path}")
        sub_path.mkdir(parents=True, exist_ok=True)
    resolved = expanded.resolve()
    if not os.access(resolved, os.W_OK):
        raise ValueError(f"独立工作区目录无写入权限：{resolved}")
    return resolved


def _sanitize_obsidian_subfolder(raw: Optional[str]) -> str:
    if raw is None:
        return DEFAULT_OBSIDIAN_SUBFOLDER
    cleaned = raw.strip().replace("\\", "/").strip("/")
    if not cleaned:
        return ""
    if _ILLEGAL_SUBFOLDER_RE.search(cleaned):
        raise ValueError("归档子目录包含非法路径字符")
    candidate = Path(cleaned)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("归档子目录必须为仓库内的相对路径，不能包含 ..")
    parts = [p.strip() for p in candidate.parts if p.strip() and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError("归档子目录必须为仓库内的相对路径，不能包含 ..")
    return "/".join(parts)


def _validate_target_dir(raw_dir: str) -> Path:
    cleaned = (raw_dir or "").strip()
    if not cleaned:
        raise ValueError("请先配置本地笔记导出目录路径")
    expanded = Path(cleaned).expanduser()
    if not expanded.exists():
        raise ValueError(f"导出目录不存在：{expanded}")
    if not expanded.is_dir():
        raise ValueError(f"目标路径不是有效文件夹：{expanded}")
    if not os.access(expanded, os.W_OK):
        raise ValueError(f"导出目录无写入权限：{expanded}")
    return expanded.resolve()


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


def _is_obsidian_vault_dir(vault_dir: str) -> bool:
    if not vault_dir:
        return False
    p = Path(vault_dir).expanduser()
    return p.is_dir() and (p / ".obsidian").is_dir()


def _build_settings_response(state: Dict[str, Any]) -> ExportSettingsResponse:
    default_standalone = str(get_default_standalone_dir())
    mode: StorageMode = (
        "obsidian" if state.get("storage_mode") == "obsidian" else "standalone"
    )
    standalone_dir = str(state.get("standalone_dir") or default_standalone).strip()
    obsidian_vault_dir = str(state.get("obsidian_vault_dir") or "").strip()
    obsidian_subfolder = str(
        state.get("obsidian_subfolder")
        if state.get("obsidian_subfolder") is not None
        else DEFAULT_OBSIDIAN_SUBFOLDER
    ).strip()
    updated_at = str(state.get("updated_at") or "")

    is_valid_obsidian = _is_obsidian_vault_dir(obsidian_vault_dir)

    if mode == "standalone":
        s_path = Path(standalone_dir).expanduser()
        effective_notes_dir = str((s_path / "notes").resolve()) if standalone_dir else ""
        is_valid = bool(standalone_dir) and s_path.is_dir() and os.access(s_path, os.W_OK)
    else:
        if obsidian_vault_dir:
            v_path = Path(obsidian_vault_dir).expanduser()
            effective_path = (
                (v_path / obsidian_subfolder) if obsidian_subfolder else v_path
            )
            effective_notes_dir = str(effective_path.resolve())
            is_valid = v_path.is_dir() and os.access(v_path, os.W_OK)
        else:
            effective_notes_dir = ""
            is_valid = False

    return ExportSettingsResponse(
        storage_mode=mode,
        standalone_dir=standalone_dir,
        default_standalone_dir=default_standalone,
        standalone_subdirs=list(STANDALONE_SUBDIRS),
        obsidian_vault_dir=obsidian_vault_dir,
        obsidian_subfolder=obsidian_subfolder,
        is_valid_obsidian_vault=is_valid_obsidian,
        effective_notes_dir=effective_notes_dir,
        export_dir=effective_notes_dir,
        is_valid=is_valid,
        updated_at=updated_at,
    )


def _load_or_init_settings_state_locked() -> Dict[str, Any]:
    path = _export_settings_path()
    default_standalone = get_default_standalone_dir()
    now = _now_iso()

    raw: Optional[Dict[str, Any]] = None
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except Exception:
            raw = None

    # Already v2 dual-mode settings
    if raw is not None and "storage_mode" in raw:
        state: Dict[str, Any] = {
            "version": 2,
            "storage_mode": (
                "obsidian" if raw.get("storage_mode") == "obsidian" else "standalone"
            ),
            "standalone_dir": str(raw.get("standalone_dir") or default_standalone).strip(),
            "obsidian_vault_dir": str(raw.get("obsidian_vault_dir") or "").strip(),
            "obsidian_subfolder": (
                str(raw.get("obsidian_subfolder")).strip()
                if raw.get("obsidian_subfolder") is not None
                else DEFAULT_OBSIDIAN_SUBFOLDER
            ),
            "updated_at": str(raw.get("updated_at") or now),
        }
        if state["storage_mode"] == "standalone":
            try:
                resolved_standalone = _ensure_standalone_dirs(Path(state["standalone_dir"]))
                state["standalone_dir"] = str(resolved_standalone)
            except Exception:
                pass
        return state

    # Smooth migration from legacy v1 {"export_dir": "..."} or first-time bootstrap
    legacy_dir = str((raw or {}).get("export_dir") or "").strip()
    updated_at = str((raw or {}).get("updated_at") or now)

    try:
        resolved_default = str(_ensure_standalone_dirs(default_standalone))
    except Exception:
        resolved_default = str(default_standalone)

    if legacy_dir:
        p = Path(legacy_dir).expanduser().resolve()
        if p.name == "notes" and (p.parent / "cards").is_dir():
            migrated = {
                "version": 2,
                "storage_mode": "standalone",
                "standalone_dir": str(p.parent),
                "obsidian_vault_dir": "",
                "obsidian_subfolder": DEFAULT_OBSIDIAN_SUBFOLDER,
                "updated_at": updated_at,
            }
        elif (p.parent / ".obsidian").is_dir():
            migrated = {
                "version": 2,
                "storage_mode": "obsidian",
                "standalone_dir": resolved_default,
                "obsidian_vault_dir": str(p.parent),
                "obsidian_subfolder": p.name,
                "updated_at": updated_at,
            }
        else:
            migrated = {
                "version": 2,
                "storage_mode": "obsidian",
                "standalone_dir": resolved_default,
                "obsidian_vault_dir": str(p),
                "obsidian_subfolder": "",
                "updated_at": updated_at,
            }
    else:
        migrated = {
            "version": 2,
            "storage_mode": "standalone",
            "standalone_dir": resolved_default,
            "obsidian_vault_dir": "",
            "obsidian_subfolder": DEFAULT_OBSIDIAN_SUBFOLDER,
            "updated_at": now,
        }

    _atomic_write_text(path, json.dumps(migrated, ensure_ascii=False, indent=2) + "\n")
    return migrated


def init_export_storage() -> ExportSettingsResponse:
    """Initialize export settings and default ~/Documents/CritiRead/{notes,cards,figures} on startup."""
    return get_export_settings()


def get_export_settings() -> ExportSettingsResponse:
    with _EXPORT_SETTINGS_LOCK:
        state = _load_or_init_settings_state_locked()
    return _build_settings_response(state)


def update_export_settings(raw_dir: str) -> ExportSettingsResponse:
    """Legacy wrapper kept for backward-compatible direct calls."""
    return update_export_settings_v2(ExportSettingsUpdate(export_dir=raw_dir))


def update_export_settings_v2(payload: ExportSettingsUpdate) -> ExportSettingsResponse:
    now = _now_iso()
    with _EXPORT_SETTINGS_LOCK:
        state = _load_or_init_settings_state_locked()

        # Legacy v1 single-field update path: only `export_dir` was supplied
        is_legacy_only = (
            payload.export_dir is not None
            and payload.storage_mode is None
            and payload.standalone_dir is None
            and not payload.reset_standalone_dir
            and payload.obsidian_vault_dir is None
            and payload.obsidian_subfolder is None
        )
        if is_legacy_only:
            cleaned_legacy = (payload.export_dir or "").strip()
            if not cleaned_legacy:
                state["storage_mode"] = "obsidian"
                state["obsidian_vault_dir"] = ""
                state["obsidian_subfolder"] = ""
            else:
                resolved = _validate_target_dir(cleaned_legacy)
                state["storage_mode"] = "obsidian"
                state["obsidian_vault_dir"] = str(resolved)
                state["obsidian_subfolder"] = ""
            state["updated_at"] = now
            _atomic_write_text(
                _export_settings_path(),
                json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            )
            return _build_settings_response(state)

        next_mode: StorageMode = (
            payload.storage_mode
            if payload.storage_mode is not None
            else ("obsidian" if state.get("storage_mode") == "obsidian" else "standalone")
        )
        next_standalone = str(state.get("standalone_dir") or get_default_standalone_dir())
        next_obsidian_vault = str(state.get("obsidian_vault_dir") or "")
        next_obsidian_sub = str(
            state.get("obsidian_subfolder")
            if state.get("obsidian_subfolder") is not None
            else DEFAULT_OBSIDIAN_SUBFOLDER
        )

        if payload.reset_standalone_dir:
            next_standalone = str(_ensure_standalone_dirs(get_default_standalone_dir()))
        elif payload.standalone_dir is not None:
            cleaned_s = payload.standalone_dir.strip()
            if not cleaned_s:
                next_standalone = str(_ensure_standalone_dirs(get_default_standalone_dir()))
            else:
                next_standalone = str(_ensure_standalone_dirs(Path(cleaned_s)))
        elif next_mode == "standalone":
            next_standalone = str(_ensure_standalone_dirs(Path(next_standalone)))

        if payload.obsidian_subfolder is not None:
            next_obsidian_sub = _sanitize_obsidian_subfolder(payload.obsidian_subfolder)
        else:
            next_obsidian_sub = _sanitize_obsidian_subfolder(next_obsidian_sub)

        if payload.obsidian_vault_dir is not None:
            cleaned_v = payload.obsidian_vault_dir.strip()
            if cleaned_v:
                resolved_v = _validate_target_dir(cleaned_v)
                next_obsidian_vault = str(resolved_v)
            else:
                next_obsidian_vault = ""

        if next_mode == "obsidian":
            if not next_obsidian_vault:
                raise ValueError("切换到 Obsidian 仓库模式前，请先选择或填写 Obsidian 仓库根目录")
            _validate_target_dir(next_obsidian_vault)

        next_state = {
            "version": 2,
            "storage_mode": next_mode,
            "standalone_dir": next_standalone,
            "obsidian_vault_dir": next_obsidian_vault,
            "obsidian_subfolder": next_obsidian_sub,
            "updated_at": now,
        }
        _atomic_write_text(
            _export_settings_path(),
            json.dumps(next_state, ensure_ascii=False, indent=2) + "\n",
        )
        return _build_settings_response(next_state)


def _run_osascript(args: List[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )


def _run_powershell_folder_picker(prompt: str) -> subprocess.CompletedProcess[str]:
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$dlg.Description = $env:CRITIREAD_PICK_PROMPT; "
        "$dlg.ShowNewFolderButton = $true; "
        "$res = $dlg.ShowDialog(); "
        "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $dlg.SelectedPath }"
    )
    env = os.environ.copy()
    env["CRITIREAD_PICK_PROMPT"] = prompt
    kwargs: Dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": env,
        "timeout": 120,
        "check": False,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
        **kwargs,
    )


def pick_folder_native(prompt: Optional[str] = None) -> PickFolderResponse:
    """Open native macOS Finder or Windows FolderBrowserDialog folder chooser."""
    safe_prompt = re.sub(r"[\r\n\x00]+", " ", (prompt or "请选择 CritiRead 存储文件夹")).strip()[:100]

    if sys.platform == "win32":
        try:
            proc = _run_powershell_folder_picker(safe_prompt)
        except Exception as exc:
            return PickFolderResponse(
                supported=False,
                cancelled=False,
                path=None,
                is_valid_obsidian_vault=False,
                message=f"无法唤起 Windows 文件夹选择器，请手动输入文件夹路径（{exc}）",
            )

        if proc.returncode != 0:
            err_text = (proc.stderr or "").strip()
            return PickFolderResponse(
                supported=False,
                cancelled=False,
                path=None,
                is_valid_obsidian_vault=False,
                message=f"无法打开系统文件夹选择器，请手动输入路径{f'：{err_text}' if err_text else ''}",
            )

        chosen_raw = (proc.stdout or "").strip()
        if not chosen_raw:
            return PickFolderResponse(supported=True, cancelled=True, path=None)

        chosen_path = Path(chosen_raw).expanduser().resolve()
        return PickFolderResponse(
            supported=True,
            cancelled=False,
            path=str(chosen_path),
            is_valid_obsidian_vault=(chosen_path / ".obsidian").is_dir(),
        )

    if sys.platform != "darwin":
        return PickFolderResponse(
            supported=False,
            cancelled=False,
            path=None,
            is_valid_obsidian_vault=False,
            message="当前系统不支持原生文件夹选择器，请直接在输入框手动填写路径",
        )

    cmd = [
        "osascript",
        "-e",
        "on run argv",
        "-e",
        "return POSIX path of (choose folder with prompt (item 1 of argv))",
        "-e",
        "end run",
        "--",
        safe_prompt,
    ]
    try:
        proc = _run_osascript(cmd)
    except Exception as exc:
        return PickFolderResponse(
            supported=False,
            cancelled=False,
            path=None,
            is_valid_obsidian_vault=False,
            message=f"无法唤起系统访达选择器，请手动输入文件夹路径（{exc}）",
        )

    if proc.returncode != 0:
        err_text = (proc.stderr or "").strip()
        if "-128" in err_text or "cancel" in err_text.lower():
            return PickFolderResponse(
                supported=True,
                cancelled=True,
                path=None,
                is_valid_obsidian_vault=False,
            )
        return PickFolderResponse(
            supported=False,
            cancelled=False,
            path=None,
            is_valid_obsidian_vault=False,
            message=f"无法打开系统文件夹选择器，请手动输入路径{f'：{err_text}' if err_text else ''}",
        )

    chosen_raw = (proc.stdout or "").strip()
    if not chosen_raw:
        return PickFolderResponse(supported=True, cancelled=True, path=None)

    chosen_path = Path(chosen_raw).expanduser().resolve()
    return PickFolderResponse(
        supported=True,
        cancelled=False,
        path=str(chosen_path),
        is_valid_obsidian_vault=(chosen_path / ".obsidian").is_dir(),
    )


def _run_file_manager_cmd(cmd: List[str]) -> None:
    if sys.platform == "win32":
        # explorer.exe commonly returns exit code 1 even on success; launch without check=True
        subprocess.Popen(cmd)
        return
    subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=True,
    )


def open_in_file_manager(raw_path: Optional[str] = None) -> OpenFolderResponse:
    """Safely open a configured workspace/vault directory or reveal a saved file in Finder/Explorer."""
    settings = get_export_settings()
    allowed_roots: List[Path] = []
    if settings.standalone_dir:
        allowed_roots.append(Path(settings.standalone_dir).expanduser().resolve())
    if settings.obsidian_vault_dir:
        allowed_roots.append(Path(settings.obsidian_vault_dir).expanduser().resolve())

    if not allowed_roots:
        raise ValueError("尚未配置任何可用的本地存储工作区目录")

    is_default_open = not (raw_path or "").strip()
    if is_default_open:
        if not settings.effective_notes_dir:
            raise ValueError("当前存储模式尚未配置目标目录")
        target_raw = Path(settings.effective_notes_dir).expanduser()
        if not target_raw.exists():
            # Auto-create configured notes dir inside allowed root before opening
            if settings.storage_mode == "standalone":
                _ensure_standalone_dirs(Path(settings.standalone_dir))
            elif settings.obsidian_vault_dir and Path(settings.obsidian_vault_dir).is_dir():
                vault_root = Path(settings.obsidian_vault_dir).expanduser().resolve()
                candidate_resolved = target_raw.resolve()
                if candidate_resolved == vault_root or candidate_resolved.is_relative_to(vault_root):
                    candidate_resolved.mkdir(parents=True, exist_ok=True)
    else:
        cleaned = (raw_path or "").strip()
        if "\x00" in cleaned:
            raise PermissionError("非法路径字符")
        target_raw = Path(cleaned).expanduser()

    resolved_target = target_raw.resolve()
    if not any(
        resolved_target == root or resolved_target.is_relative_to(root)
        for root in allowed_roots
    ):
        raise PermissionError(
            "安全拦截：仅允许打开当前配置的工作区或 Obsidian 仓库目录及其子文件"
        )

    if not resolved_target.exists():
        raise FileNotFoundError(f"目标路径不存在：{resolved_target}")

    is_file = resolved_target.is_file()
    if sys.platform == "darwin":
        cmd = ["open", "-R", str(resolved_target)] if is_file else ["open", str(resolved_target)]
    elif sys.platform == "win32":
        cmd = (
            ["explorer", f"/select,{resolved_target}"]
            if is_file
            else ["explorer", str(resolved_target)]
        )
    else:
        cmd = ["xdg-open", str(resolved_target.parent if is_file else resolved_target)]

    _run_file_manager_cmd(cmd)
    return OpenFolderResponse(
        ok=True,
        opened_path=str(resolved_target),
        revealed_file=is_file,
    )


def _yaml_quote(value: str) -> str:
    single_line = re.sub(r"\s+", " ", (value or "")).strip()
    escaped = single_line.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _escape_table_cell(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", (value or "")).strip()
    if not cleaned:
        return "—"
    return cleaned.replace("|", "\\|")


def _extract_year(paper: PaperDetail) -> str:
    m_file = _YEAR_RE.search(paper.filename or "")
    if m_file:
        return m_file.group(1)
    m_meta = _YEAR_RE.search(paper.sections.metadata.text or "")
    if m_meta:
        return m_meta.group(1)
    return ""


def _strip_inline_markdown(value: str) -> str:
    s = re.sub(r"\*\*(.*?)\*\*", r"\1", value or "")
    s = re.sub(r"\*(.*?)\*", r"\1", s)
    s = s.replace("`", "")
    s = re.sub(r"^\s*[#>]+\s*", "", s)
    return re.sub(r"\s+", " ", s).strip()


def sanitize_assistant_markdown_for_export(text: str) -> str:
    """Clean leaked proxy thinking preambles and fix glued Markdown headings."""
    cleaned = _THINK_BLOCK_RE.sub("", text or "").strip()
    cleaned = _GLUED_HEADING_RE.sub(r"\1\n\n\2", cleaned)

    m_heading = _CHINESE_HEADING_RE.search(cleaned)
    if m_heading and m_heading.start() > 0:
        prefix = cleaned[: m_heading.start()].strip()
        # Strip pure-English reasoning trace emitted before first structured Chinese heading
        if prefix and not _CJK_RE.search(prefix):
            cleaned = cleaned[m_heading.start() :].strip()

    return cleaned


def _extract_panorama_rows_from_session(session: ReadingSession) -> List[Tuple[str, str, str]]:
    for m in reversed(session.messages):
        if m.mode == "coach" and m.step == 7 and m.role == "assistant" and m.content.strip():
            norm = sanitize_assistant_markdown_for_export(m.content)
            tbl = _PANORAMA_TABLE_RE.search(norm)
            if tbl:
                rows: List[Tuple[str, str, str]] = []
                for raw_row in tbl.group(1).splitlines():
                    row = raw_row.strip()
                    if not (row.startswith("|") and row.endswith("|")):
                        continue
                    cols = [c.strip() for c in row.strip("|").split("|")]
                    if len(cols) >= 3 and any(cols[:3]):
                        rows.append((cols[0], cols[1], cols[2]))
                if rows:
                    return rows
    return []


def _extract_authors(paper: PaperDetail) -> str:
    stem = Path(paper.filename or "").stem
    m_zotero = _ZOTERO_PREFIX_RE.match(stem)
    if m_zotero:
        author_part = m_zotero.group(1).strip()
        if 1 <= len(author_part) <= 80:
            return author_part

    meta_text = paper.sections.metadata.text or ""
    title_norm = re.sub(r"\s+", " ", (paper.title or "")).strip().lower()
    for raw_ln in meta_text.splitlines():
        ln = re.sub(r"\s+", " ", raw_ln).strip()
        if not ln or len(ln) < 3 or len(ln) > 140:
            continue
        if ln.lower() in title_norm or title_norm in ln.lower():
            continue
        if _AFFILIATION_NOISE_RE.search(ln):
            continue
        if _SINGLE_AUTHOR_RE.match(ln):
            cleaned_author = re.sub(r"(?:\s*[a-z](?:,[a-z])*)?(?:,\s*\*)?\s*[*†‡§]*$", "", ln).strip()
            if cleaned_author:
                return cleaned_author[:120]
        # Heuristic: comma-separated or "and"/Chinese "、" author list
        if "," in ln or " and " in ln.lower() or "、" in ln or "等" in ln:
            if not re.search(r"\d{4,}", ln):
                return ln[:120]
    return "未提取"


def _compute_progress_label(session: ReadingSession) -> str:
    if session.mode == "direct":
        has_assistant = any(m.mode == "direct" and m.role == "assistant" for m in session.messages)
        if session.direct_style == "full" and has_assistant:
            return "7/7"
        if session.direct_style == "two_stage":
            if session.direct_stage_unlocked and any(
                m.mode == "direct" and m.role == "assistant" and (m.direct_stage == 2 or m.step >= 6)
                for m in session.messages
            ):
                return "7/7"
            if has_assistant:
                return "5/7"
        return f"{session.current_step}/7"

    if session.final_verdict.strip():
        return "7/7"
    reached = session.current_step
    for m in session.messages:
        if m.mode == "coach" and m.step > reached:
            reached = m.step
    return f"{min(7, max(1, reached))}/7"


def _step_messages(session: ReadingSession, step: int) -> Tuple[List[str], List[str]]:
    users: List[str] = []
    assistants: List[str] = []
    for m in session.messages:
        if m.mode == "coach" and m.step == step:
            text = m.content.strip()
            if not text:
                continue
            if m.role == "user":
                users.append(text)
            elif m.role == "assistant":
                assistants.append(text)
    return users, assistants


def _clip_note(text: str, max_len: int = 2400) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= max_len:
        return cleaned
    window = cleaned[:max_len]
    # Prefer cutting cleanly at a sentence or paragraph boundary rather than mid-word
    for sep in ("\n\n", "。", "\n", ". "):
        pos = window.rfind(sep)
        if pos >= int(max_len * 0.65):
            return window[: pos + len(sep)].rstrip() + "…"
    return window.rstrip() + "…"


def _format_step_body(
    session: ReadingSession,
    step: int,
    thread_note: str,
    empty_placeholder: str,
) -> str:
    users, assistants = _step_messages(session, step)
    lines: List[str] = []
    if thread_note.strip():
        lines.append(f"- **读者核心记录**：{_clip_note(thread_note.strip(), 2400)}")
    elif users:
        lines.append(f"- **读者核心记录**：{_clip_note(users[-1], 2400)}")

    if assistants:
        cleaned_coach = sanitize_assistant_markdown_for_export(assistants[-1])
        lines.append(f"- **教练校准要点**：\n\n{_clip_note(cleaned_coach, 2400)}")

    if not lines:
        return f"> {empty_placeholder}"
    return "\n\n".join(lines)


def _derive_study_design(session: ReadingSession) -> str:
    if session.thread_notes.step1_design_mix.strip():
        return _clip_note(_strip_inline_markdown(session.thread_notes.step1_design_mix.strip()), 120)
    users, _ = _step_messages(session, 1)
    if users:
        return _clip_note(_strip_inline_markdown(re.sub(r"\s+", " ", users[-1])), 120)
    return "待补充（Step 1）"


def _derive_evidence_level(session: ReadingSession) -> str:
    if session.panorama.conclusion_strength.strip():
        return _clip_note(_strip_inline_markdown(session.panorama.conclusion_strength.strip()), 80)
    if session.final_verdict.strip():
        first_clause = re.split(r"[。；;!！\n]", _strip_inline_markdown(session.final_verdict.strip()))[0]
        return _clip_note(first_clause or _strip_inline_markdown(session.final_verdict.strip()), 80)
    return "待评定"


def build_safe_note_filename(title: str, date_str: Optional[str] = None) -> str:
    d_str = date_str or _today_str()
    clean = _ILLEGAL_FILENAME_RE.sub(" ", (title or ""))
    clean = re.sub(r"\s+", " ", clean).strip(" .-_")
    if len(clean) > 80:
        clean = clean[:80].rstrip(" .-_")
    if not clean:
        clean = "未命名文献"
    return f"{d_str} - {clean} - 精读笔记.md"


def build_yaml_frontmatter(
    paper: PaperDetail,
    session: ReadingSession,
    date_read: str,
) -> str:
    authors = _extract_authors(paper)
    year = _extract_year(paper)
    study_design = _derive_study_design(session)
    evidence_level = _derive_evidence_level(session)
    verdict = _strip_inline_markdown(session.final_verdict.strip()) or "待填写一句话最终裁决"
    progress = _compute_progress_label(session)

    lines = [
        "---",
        f"title: {_yaml_quote(paper.title)}",
        f"authors: {_yaml_quote(authors)}",
        f"year: {_yaml_quote(year)}",
        f"file_name: {_yaml_quote(paper.filename)}",
        f"study_design: {_yaml_quote(study_design)}",
        f"evidence_level: {_yaml_quote(evidence_level)}",
        f"verdict: {_yaml_quote(verdict)}",
        f"progress: {_yaml_quote(progress)}",
        f"date_read: {_yaml_quote(date_read)}",
        "tags: [critiread, nature-7-step]",
        "---",
    ]
    return "\n".join(lines)


def _format_step4_table(items: List[ChecklistItem]) -> str:
    step4_items = [c for c in items if c.step == 4]
    rows = [
        "| 审计维度 | 核查状态 | 原文位置 / 有无 | 关键审计记录 |",
        "| --- | --- | --- | --- |",
    ]
    for item in step4_items:
        status = "✅ 已核查" if item.checked else "⬜ 未核查"
        rows.append(
            f"| {_escape_table_cell(item.label)} | {status} | {_escape_table_cell(item.locator)} | {_escape_table_cell(item.note)} |"
        )
    return "\n".join(rows)


def _format_step7_checklist(items: List[ChecklistItem], paper: PaperDetail) -> str:
    step7_items = [c for c in items if c.step == 7]
    lines: List[str] = []
    for item in step7_items:
        mark = "x" if item.checked else " "
        loc = item.locator.strip()
        if not loc and item.id == "s7_funding_coi":
            fp = paper.sections.metadata.funding_page
            cp = paper.sections.metadata.competing_interests_page
            if fp or cp:
                loc = f"自动定位：Funding p.{fp or '?'} / COI p.{cp or '?'}"
        note = item.note.strip()
        detail_parts = [p for p in (f"位置：{loc}" if loc else "", note) if p]
        suffix = f" —— {'；'.join(detail_parts)}" if detail_parts else " —— （待补充）"
        lines.append(f"- [{mark}] **{item.label}**{suffix}")
    return "\n".join(lines)


def _build_template_body(paper: PaperDetail, session: ReadingSession) -> str:
    tn = session.thread_notes
    pan = session.panorama
    verdict_text = session.final_verdict.strip() or "尚未填写一句话最终裁决（可在 Step 7 终局裁决面板补充）。"

    robust = pan.robust_parts.strip() or (
        _clip_note(tn.step5_independent_conclusion, 260)
        if tn.step5_independent_conclusion.strip()
        else "待在 Step 7 第二轮或精读复盘中补充稳健证据项"
    )
    fragile = pan.fragile_parts.strip() or (
        _clip_note(tn.step4_top_flaw, 260)
        if tn.step4_top_flaw.strip()
        else "待在 Step 4 / Step 7 补充核心方法学脆弱点与混杂"
    )
    strength = pan.conclusion_strength.strip() or (
        _clip_note(session.final_verdict, 260)
        if session.final_verdict.strip()
        else "待评定综合结论强度"
    )

    step5_figs = sorted(
        {
            p
            for m in session.messages
            if m.step == 5 and m.attached_figure_pages
            for p in m.attached_figure_pages
        }
    )
    step5_extra = (
        f"\n\n- **已重点核查图表页**：{', '.join(f'p.{p}' for p in step5_figs)}"
        if step5_figs
        else ""
    )

    direct_messages = [
        m for m in session.messages if m.mode == "direct" and m.role == "assistant" and m.content.strip()
    ]
    direct_appendix = ""
    if direct_messages:
        blocks = []
        for idx, dm in enumerate(direct_messages, start=1):
            stage_label = f"（阶段 {dm.direct_stage}）" if dm.direct_stage else ""
            blocks.append(f"#### AI 拆解记录 #{idx}{stage_label}\n\n{_clip_note(dm.content, 3500)}")
        direct_appendix = "\n\n---\n\n## 附录：AI 拆解模式原始记录\n\n" + "\n\n".join(blocks)

    capability_block = (
        f"\n\n**本次精读能力复盘**：\n\n{pan.capability_review.strip()}"
        if pan.capability_review.strip()
        else ""
    )

    step4_table = _format_step4_table(session.checklist)
    step4_flaw = (
        f"- **致命缺陷排序结论（Round 2）**：{tn.step4_top_flaw.strip()}"
        if tn.step4_top_flaw.strip()
        else "- **致命缺陷排序结论（Round 2）**：（尚未在 Step 4 Round 2 完成最大单一缺陷排序）"
    )
    _, s4_assistants = _step_messages(session, 4)
    step4_coach = (
        f"\n\n- **教练方法学核对要点**：\n\n{_clip_note(sanitize_assistant_markdown_for_export(s4_assistants[-1]), 2200)}"
        if s4_assistants
        else ""
    )

    panorama_rows = _extract_panorama_rows_from_session(session)
    if panorama_rows:
        panorama_table_rows = "\n".join(
            f"| {_escape_table_cell(r)} | {_escape_table_cell(f)} | {_escape_table_cell(s)} |"
            for r, f, s in panorama_rows
        )
    else:
        panorama_table_rows = (
            f"| {_escape_table_cell(robust)} | {_escape_table_cell(fragile)} | {_escape_table_cell(strength)} |"
        )

    step7_list = _format_step7_checklist(session.checklist, paper)
    step7_notes = (
        f"\n\n- **唱反调与替代解释记录**：{tn.step7_devils_advocate.strip()}"
        if tn.step7_devils_advocate.strip()
        else ""
    )

    body = f"""# {paper.title}

## 核心摘要与终局裁决

> **一句话最终裁决**：{verdict_text}

### 三栏全景底稿

| 稳健部分（Robust） | 不稳健部分（Fragile） | 结论强度（Conclusion Strength） |
| --- | --- | --- |
{panorama_table_rows}{capability_block}

---

## 阶段一：定位与立论

### Step 1 · 总览概貌（混合设计定位）

{_format_step_body(session, 1, tn.step1_design_mix, "尚未记录 Step 1 混合实验设计定位。")}

### Step 2 · 核心研究问题（可检验问题）

{_format_step_body(session, 2, tn.step2_core_question, "尚未记录 Step 2 引言末段一句话可检验问题。")}

### Step 3 · 知识空白（已知 / 缺失 / 实验落差）

{_format_step_body(session, 3, tn.step3_gap_and_mismatch, "尚未记录 Step 3 知识空白与实验范围落差。")}

---

## 阶段二：方法与数据

### Step 4 · 方法学 5 项硬核审计与致命缺陷排序

{step4_table}

{step4_flaw}{step4_coach}

### Step 5 · 独立数据结论（防剧透锁定视角）

{_format_step_body(session, 5, tn.step5_independent_conclusion, "尚未记录 Step 5 独立数据结论。")}{step5_extra}

---

## 阶段三：对照与反证

### Step 6 · 对照作者结论（标题/摘要与讨论正文措辞落差对比）

{_format_step_body(session, 6, tn.step6_author_comparison, "尚未解锁或记录 Step 6 作者讨论对照与措辞落差。")}

### Step 7 · 资助/利益冲突、核心混杂因素与遗漏局限

{step7_list}{step7_notes}{direct_appendix}
"""
    return body.strip() + "\n"


def _strip_outer_fences_and_frontmatter(text: str) -> str:
    cleaned = (text or "").strip()
    # Unwrap ```markdown ... ``` if model wrapped the entire response
    fence_m = re.match(r"^```(?:markdown|md)?\s*\n(.*?)\n```\s*$", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_m:
        cleaned = fence_m.group(1).strip()
    # Strip any duplicate YAML frontmatter emitted by the model
    if cleaned.startswith("---"):
        fm_m = re.match(r"^---\s*\n.*?\n---\s*\n?", cleaned, re.DOTALL)
        if fm_m:
            cleaned = cleaned[fm_m.end() :].strip()
    return cleaned


def _build_polish_source_transcript(paper: PaperDetail, session: ReadingSession) -> str:
    lines: List[str] = [
        f"论文标题：{paper.title}",
        f"文件名：{paper.filename}",
        f"总页数：{paper.total_pages}",
        f"精读进度：{_compute_progress_label(session)}",
        f"一句话最终裁决：{session.final_verdict or '未填写'}",
        "",
        "## 核查清单（Step 4 & Step 7）",
    ]
    for item in session.checklist:
        mark = "已核查" if item.checked else "未核查"
        lines.append(
            f"- [Step {item.step}][{mark}] {item.label} | 位置：{item.locator or '无'} | 记录：{item.note or '无'}"
        )

    lines.append("")
    lines.append("## 跨步骤主线笔记 (thread_notes)")
    for field_name, val in session.thread_notes.model_dump().items():
        if val:
            lines.append(f"- {field_name}: {val}")

    lines.append("")
    lines.append("## 完整对话记录")
    if not session.messages:
        lines.append("（暂无对话记录，请仅依据元数据与清单整理待补框架，绝不编造数据）")
    else:
        for m in session.messages[-30:]:
            role_cn = "读者" if m.role == "user" else "教练/AI"
            lines.append(f"### [Step {m.step} R{m.sub_round} | {m.mode}] {role_cn}\n{_clip_note(m.content, 1200)}")

    return "\n".join(lines)[:14000]


async def generate_markdown_note(
    paper_id: str,
    style: ExportStyle,
    llm_router: Optional[LLMRouter] = None,
) -> ExportMarkdownResponse:
    raw_paper = load_paper_raw(paper_id)
    session = load_or_create_session(paper_id)
    spoiler_locked = is_session_spoiler_locked(session)
    paper = sanitize_paper_detail(raw_paper, include_discussion=not spoiler_locked)

    date_read = _today_str()
    frontmatter = build_yaml_frontmatter(paper, session, date_read)
    suggested_filename = build_safe_note_filename(paper.title, date_read)

    if style == "template":
        body = _build_template_body(paper, session)
        return ExportMarkdownResponse(
            paper_id=paper_id,
            style="template",
            suggested_filename=suggested_filename,
            markdown=f"{frontmatter}\n\n{body}",
            generated_at=_now_iso(),
        )

    if llm_router is None:
        raise ValueError("AI 提炼润色需要可用的模型路由实例")

    transcript = _build_polish_source_transcript(paper, session)
    system_prompt = (
        "你是 CritiRead 科研批判性精读笔记整理助手。请严格忠实于给定的 7 步精读对话、清单与裁决记录，"
        "提炼润色为一页纸高密度、可直接存入 Obsidian 的中文 Markdown 批判性精读笔记。\n"
        "红线约束：\n"
        "1. 绝不编造对话与原文中未出现的数据、样本量、p 值或实验结论；缺失步骤请明确标注“待补充”。\n"
        "2. 不要输出 YAML Frontmatter（系统会自动拼接标准 Frontmatter），也不要用 ```markdown 代码块包裹全文。\n"
        "3. 必须严格保留以下章节结构：\n"
        "   - `# <论文标题>`\n"
        "   - `## 核心摘要与终局裁决`（含 `> **一句话最终裁决**：...` 与 `### 三栏全景底稿` 三列 Markdown 表格：稳健部分 / 不稳健部分 / 结论强度）\n"
        "   - `## 阶段一：定位与立论`（Step 1 混合设计定位、Step 2 核心可检验问题、Step 3 已知与知识空白）\n"
        "   - `## 阶段二：方法与数据`（Step 4 方法学 5 项审计 Markdown 表格 + 致命缺陷排序结论、Step 5 独立数据结论）\n"
        "   - `## 阶段三：对照与反证`（Step 6 标题/摘要与讨论正文措辞落差对比、Step 7 资助/利益冲突、核心混杂因素与遗漏局限清单）"
    )
    messages: List[ChatMessage] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"以下是本次精读的完整原始记录，请提炼润色：\n\n{transcript}"},
    ]

    result = await llm_router.complete(
        messages,
        role="chat",
        max_tokens=2600,
        temperature=0.2,
    )
    polished_body = _strip_outer_fences_and_frontmatter(result.text)
    if not polished_body:
        polished_body = _build_template_body(paper, session)

    return ExportMarkdownResponse(
        paper_id=paper_id,
        style="ai_polish",
        suggested_filename=suggested_filename,
        markdown=f"{frontmatter}\n\n{polished_body.strip()}\n",
        provider_id=result.provider_id,
        provider_name=result.provider_name,
        model=result.model,
        used_fallback=result.used_fallback,
        generated_at=_now_iso(),
    )


def _sanitize_custom_filename(raw_name: str, fallback_title: str) -> str:
    leaf = Path(raw_name).name
    stem = leaf[:-3] if leaf.lower().endswith(".md") else leaf
    clean = _ILLEGAL_FILENAME_RE.sub(" ", stem)
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    if not clean:
        return build_safe_note_filename(fallback_title)
    if len(clean) > 140:
        clean = clean[:140].rstrip(" .")
    return f"{clean}.md"


def save_markdown_to_local_dir(
    paper_id: str,
    payload: ExportSaveRequest,
) -> ExportSaveResponse:
    raw_paper = load_paper_raw(paper_id)
    title = str(raw_paper.get("title") or paper_id)
    settings = get_export_settings()

    if payload.export_dir is not None and payload.export_dir.strip():
        target_dir = _validate_target_dir(payload.export_dir)
        active_mode = settings.storage_mode
    else:
        active_mode = settings.storage_mode
        if active_mode == "standalone":
            standalone_root = _ensure_standalone_dirs(Path(settings.standalone_dir))
            target_dir = (standalone_root / "notes").resolve()
        else:
            vault_root = _validate_target_dir(settings.obsidian_vault_dir)
            subfolder = _sanitize_obsidian_subfolder(settings.obsidian_subfolder)
            target_dir = ((vault_root / subfolder) if subfolder else vault_root).resolve()
            if target_dir != vault_root and not target_dir.is_relative_to(vault_root):
                raise ValueError("Obsidian 归档子目录超出仓库根目录范围")
            target_dir.mkdir(parents=True, exist_ok=True)

    if payload.filename and payload.filename.strip():
        base_filename = _sanitize_custom_filename(payload.filename, title)
    else:
        base_filename = build_safe_note_filename(title)

    base_stem = base_filename[:-3] if base_filename.lower().endswith(".md") else base_filename
    encoded = payload.markdown.encode("utf-8")

    for idx in range(0, 1000):
        candidate_name = f"{base_stem}.md" if idx == 0 else f"{base_stem} ({idx}).md"
        candidate_path = (target_dir / candidate_name).resolve()
        if not candidate_path.is_relative_to(target_dir):
            raise ValueError("生成的文件路径超出导出目录范围")

        fd: Optional[int] = None
        try:
            fd = os.open(
                str(candidate_path),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o644,
            )
            with os.fdopen(fd, "wb") as fh:
                fd = None
                fh.write(encoded)
                fh.flush()
                os.fsync(fh.fileno())
            return ExportSaveResponse(
                ok=True,
                saved_path=str(candidate_path),
                filename=candidate_name,
                export_dir=str(target_dir),
                storage_mode=active_mode,
            )
        except FileExistsError:
            continue
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass

    raise RuntimeError("重名文件序号超过上限，无法保存精读笔记")
