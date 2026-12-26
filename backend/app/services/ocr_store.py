"""Local atomic JSON storage (0o600 permissions) for OCR engines and parsing strategy."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.ocr import (
    OcrEngineConfig,
    OcrEngineCreate,
    OcrEnginePublic,
    OcrEngineUpdate,
    OcrRoutingConfig,
    OcrSettingsResponse,
)
from app.services.db import get_data_root
from app.services.provider_store import mask_api_key


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def to_public_ocr_engine(engine: OcrEngineConfig) -> OcrEnginePublic:
    return OcrEnginePublic(
        id=engine.id,
        name=engine.name,
        provider_type=engine.provider_type,
        api_url=engine.api_url,
        model=engine.model,
        auth_scheme=engine.auth_scheme,
        enabled=engine.enabled,
        extra_options=dict(engine.extra_options or {}),
        has_api_key=bool(engine.api_key.strip()),
        api_key_preview=mask_api_key(engine.api_key),
        created_at=engine.created_at,
        updated_at=engine.updated_at,
    )


class OcrStore:
    """Thread-safe local JSON store with 0o600 permissions and secret preservation on blank updates."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _empty_state(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "engines": [],
            "routing": OcrRoutingConfig().model_dump(),
        }

    def _read_locked(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return self._empty_state()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return self._empty_state()
        if not isinstance(raw, dict):
            return self._empty_state()
        raw.setdefault("version", 1)
        raw.setdefault("engines", [])
        raw.setdefault("routing", OcrRoutingConfig().model_dump())
        return raw

    def _write_locked(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        tmp_path = self.path.parent / f".tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}-{self.path.name}"
        fd: Optional[int] = None
        try:
            fd = os.open(
                str(tmp_path),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o600,
            )
            with os.fdopen(fd, "wb") as fh:
                fd = None
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(str(tmp_path), str(self.path))
            if os.name != "nt":
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def _load_locked(self) -> Tuple[List[OcrEngineConfig], OcrRoutingConfig]:
        raw = self._read_locked()
        engines = [OcrEngineConfig.model_validate(item) for item in raw.get("engines", [])]
        routing = OcrRoutingConfig.model_validate(raw.get("routing") or {})
        return engines, routing

    def _save_locked(
        self, engines: List[OcrEngineConfig], routing: OcrRoutingConfig
    ) -> None:
        data = {
            "version": 1,
            "engines": [e.model_dump() for e in engines],
            "routing": routing.model_dump(),
        }
        self._write_locked(data)

    def get_settings_response(self) -> OcrSettingsResponse:
        with self._lock:
            engines, routing = self._load_locked()
            return OcrSettingsResponse(
                engines=[to_public_ocr_engine(e) for e in engines],
                routing=routing,
            )

    def list_internal(self) -> List[OcrEngineConfig]:
        with self._lock:
            engines, _ = self._load_locked()
            return list(engines)

    def get_routing(self) -> OcrRoutingConfig:
        with self._lock:
            _, routing = self._load_locked()
            return routing

    def get(self, engine_id: str) -> OcrEngineConfig:
        with self._lock:
            engines, _ = self._load_locked()
            for item in engines:
                if item.id == engine_id:
                    return item
        raise KeyError(f"未找到 OCR 引擎配置: {engine_id}")

    def create(self, payload: OcrEngineCreate) -> OcrSettingsResponse:
        with self._lock:
            engines, routing = self._load_locked()
            now = _now_iso()
            default_model = (
                payload.model.strip()
                if payload.model.strip()
                else ("glm-ocr" if payload.provider_type == "glm_ocr" else "")
            )
            new_engine = OcrEngineConfig(
                id=uuid.uuid4().hex[:10],
                name=payload.name.strip(),
                provider_type=payload.provider_type,
                api_url=payload.api_url.strip(),
                api_key=(payload.api_key or "").strip(),
                model=default_model,
                auth_scheme=payload.auth_scheme,
                enabled=payload.enabled,
                extra_options=dict(payload.extra_options or {}),
                created_at=now,
                updated_at=now,
            )
            engines.append(new_engine)

            if routing.primary_engine_id is None and new_engine.enabled:
                routing.primary_engine_id = new_engine.id

            self._save_locked(engines, routing)
            return OcrSettingsResponse(
                engines=[to_public_ocr_engine(e) for e in engines],
                routing=routing,
            )

    def update(self, engine_id: str, payload: OcrEngineUpdate) -> OcrSettingsResponse:
        with self._lock:
            engines, routing = self._load_locked()
            target_idx: Optional[int] = None
            for idx, item in enumerate(engines):
                if item.id == engine_id:
                    target_idx = idx
                    break
            if target_idx is None:
                raise KeyError(f"未找到 OCR 引擎配置: {engine_id}")

            old = engines[target_idx]
            if payload.clear_api_key:
                next_key = ""
            else:
                incoming = payload.api_key
                old_mask = mask_api_key(old.api_key)
                if (
                    incoming is None
                    or incoming.strip() == ""
                    or (old_mask is not None and incoming.strip() == old_mask)
                ):
                    next_key = old.api_key
                else:
                    next_key = incoming.strip()

            updated = OcrEngineConfig(
                id=old.id,
                name=payload.name.strip() if payload.name is not None else old.name,
                provider_type=(
                    payload.provider_type
                    if payload.provider_type is not None
                    else old.provider_type
                ),
                api_url=payload.api_url.strip() if payload.api_url is not None else old.api_url,
                api_key=next_key,
                model=payload.model.strip() if payload.model is not None else old.model,
                auth_scheme=(
                    payload.auth_scheme
                    if payload.auth_scheme is not None
                    else old.auth_scheme
                ),
                enabled=payload.enabled if payload.enabled is not None else old.enabled,
                extra_options=(
                    dict(payload.extra_options)
                    if payload.extra_options is not None
                    else dict(old.extra_options)
                ),
                created_at=old.created_at,
                updated_at=_now_iso(),
            )
            engines[target_idx] = updated
            self._save_locked(engines, routing)
            return OcrSettingsResponse(
                engines=[to_public_ocr_engine(e) for e in engines],
                routing=routing,
            )

    def delete(self, engine_id: str) -> OcrSettingsResponse:
        with self._lock:
            engines, routing = self._load_locked()
            next_engines = [e for e in engines if e.id != engine_id]
            if len(next_engines) == len(engines):
                raise KeyError(f"未找到 OCR 引擎配置: {engine_id}")

            if routing.primary_engine_id == engine_id:
                first_enabled = next((e.id for e in next_engines if e.enabled), None)
                routing.primary_engine_id = first_enabled
            routing.fallback_engine_ids = [
                fid for fid in routing.fallback_engine_ids if fid != engine_id
            ]

            self._save_locked(next_engines, routing)
            return OcrSettingsResponse(
                engines=[to_public_ocr_engine(e) for e in next_engines],
                routing=routing,
            )

    def set_routing(self, routing: OcrRoutingConfig) -> OcrSettingsResponse:
        with self._lock:
            engines, _ = self._load_locked()
            valid_ids = {e.id for e in engines}

            if (
                routing.primary_engine_id is not None
                and routing.primary_engine_id not in valid_ids
            ):
                raise ValueError(f"无效的主力 OCR 引擎 ID: {routing.primary_engine_id}")

            cleaned_fallbacks: List[str] = []
            seen: set[str] = set()
            for fid in routing.fallback_engine_ids:
                if fid not in valid_ids:
                    raise ValueError(f"无效的备用 OCR 引擎 ID: {fid}")
                if fid == routing.primary_engine_id or fid in seen:
                    continue
                seen.add(fid)
                cleaned_fallbacks.append(fid)

            normalized = OcrRoutingConfig(
                parse_strategy=routing.parse_strategy,
                primary_engine_id=routing.primary_engine_id,
                fallback_engine_ids=cleaned_fallbacks,
                fallback_to_pymupdf=routing.fallback_to_pymupdf,
            )
            self._save_locked(engines, normalized)
            return OcrSettingsResponse(
                engines=[to_public_ocr_engine(e) for e in engines],
                routing=normalized,
            )


_OCR_STORE_LOCK = threading.Lock()
_OCR_STORE_CACHE: Dict[Path, OcrStore] = {}


def get_ocr_store() -> OcrStore:
    path = (get_data_root() / "ocr_settings.json").resolve()
    with _OCR_STORE_LOCK:
        store = _OCR_STORE_CACHE.get(path)
        if store is None:
            store = OcrStore(path)
            _OCR_STORE_CACHE[path] = store
        return store
