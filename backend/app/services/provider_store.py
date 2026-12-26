"""Local atomic JSON storage for BYOK LLM providers and routing configuration."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.schemas.provider import (
    ProviderConfig,
    ProviderCreate,
    ProviderPublic,
    ProviderUpdate,
    RoutingConfig,
    SettingsResponse,
)


def default_data_dir() -> Path:
    env_dir = os.environ.get("CRITIREAD_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path(__file__).resolve().parents[2] / "data").resolve()


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def mask_api_key(api_key: str) -> Optional[str]:
    key = (api_key or "").strip()
    if not key:
        return None
    if len(key) <= 8:
        return "****"
    return f"{key[:3]}...{key[-4:]}"


def to_public(provider: ProviderConfig) -> ProviderPublic:
    preview = mask_api_key(provider.api_key)
    return ProviderPublic(
        id=provider.id,
        name=provider.name,
        protocol=provider.protocol,
        base_url=provider.base_url,
        model=provider.model,
        supports_vision=provider.supports_vision,
        enabled=provider.enabled,
        has_api_key=bool(provider.api_key.strip()),
        api_key_preview=preview,
        created_at=provider.created_at,
        updated_at=provider.updated_at,
    )


class ProviderStore:
    """Thread-safe local JSON store with 0o600 permissions and atomic replacement."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _empty_state(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "providers": [],
            "routing": RoutingConfig().model_dump(),
        }

    def _read_locked(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return self._empty_state()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return self._empty_state()
        raw.setdefault("version", 1)
        raw.setdefault("providers", [])
        raw.setdefault("routing", RoutingConfig().model_dump())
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

    def _load_models_locked(self) -> tuple[List[ProviderConfig], RoutingConfig]:
        raw = self._read_locked()
        providers = [ProviderConfig.model_validate(item) for item in raw.get("providers", [])]
        routing = RoutingConfig.model_validate(raw.get("routing") or {})
        return providers, routing

    def _save_models_locked(
        self, providers: List[ProviderConfig], routing: RoutingConfig
    ) -> None:
        data = {
            "version": 1,
            "providers": [p.model_dump() for p in providers],
            "routing": routing.model_dump(),
        }
        self._write_locked(data)

    def get_settings_response(self) -> SettingsResponse:
        with self._lock:
            providers, routing = self._load_models_locked()
            return SettingsResponse(
                providers=[to_public(p) for p in providers],
                routing=routing,
            )

    def list_public(self) -> List[ProviderPublic]:
        with self._lock:
            providers, _ = self._load_models_locked()
            return [to_public(p) for p in providers]

    def list_internal(self) -> List[ProviderConfig]:
        with self._lock:
            providers, _ = self._load_models_locked()
            return list(providers)

    def get(self, provider_id: str) -> ProviderConfig:
        with self._lock:
            providers, _ = self._load_models_locked()
            for item in providers:
                if item.id == provider_id:
                    return item
        raise KeyError(f"未找到模型配置: {provider_id}")

    def create(self, payload: ProviderCreate) -> SettingsResponse:
        with self._lock:
            providers, routing = self._load_models_locked()
            now = _now_iso()
            new_provider = ProviderConfig(
                id=uuid.uuid4().hex[:10],
                name=payload.name,
                protocol=payload.protocol,
                base_url=payload.base_url,
                api_key=payload.api_key,
                model=payload.model,
                supports_vision=payload.supports_vision,
                enabled=payload.enabled,
                created_at=now,
                updated_at=now,
            )
            providers.append(new_provider)

            if routing.chat_provider_id is None and new_provider.enabled:
                routing.chat_provider_id = new_provider.id
            if (
                routing.vision_provider_id is None
                and new_provider.supports_vision
                and new_provider.enabled
            ):
                routing.vision_provider_id = new_provider.id

            self._save_models_locked(providers, routing)
            return SettingsResponse(
                providers=[to_public(p) for p in providers],
                routing=routing,
            )

    def update(self, provider_id: str, payload: ProviderUpdate) -> SettingsResponse:
        with self._lock:
            providers, routing = self._load_models_locked()
            target_idx: Optional[int] = None
            for idx, item in enumerate(providers):
                if item.id == provider_id:
                    target_idx = idx
                    break
            if target_idx is None:
                raise KeyError(f"未找到模型配置: {provider_id}")

            old = providers[target_idx]

            # Key preservation rule: blank or matching masked preview keeps original secret
            if payload.clear_api_key:
                next_api_key = ""
            else:
                incoming_key = payload.api_key
                old_mask = mask_api_key(old.api_key)
                if (
                    incoming_key is None
                    or incoming_key.strip() == ""
                    or (old_mask is not None and incoming_key.strip() == old_mask)
                ):
                    next_api_key = old.api_key
                else:
                    next_api_key = incoming_key.strip()

            updated = ProviderConfig(
                id=old.id,
                name=payload.name if payload.name is not None else old.name,
                protocol=payload.protocol if payload.protocol is not None else old.protocol,
                base_url=payload.base_url if payload.base_url is not None else old.base_url,
                api_key=next_api_key,
                model=payload.model if payload.model is not None else old.model,
                supports_vision=(
                    payload.supports_vision
                    if payload.supports_vision is not None
                    else old.supports_vision
                ),
                enabled=payload.enabled if payload.enabled is not None else old.enabled,
                created_at=old.created_at,
                updated_at=_now_iso(),
            )
            providers[target_idx] = updated

            self._save_models_locked(providers, routing)
            return SettingsResponse(
                providers=[to_public(p) for p in providers],
                routing=routing,
            )

    def delete(self, provider_id: str) -> SettingsResponse:
        with self._lock:
            providers, routing = self._load_models_locked()
            next_providers = [p for p in providers if p.id != provider_id]
            if len(next_providers) == len(providers):
                raise KeyError(f"未找到模型配置: {provider_id}")

            if routing.chat_provider_id == provider_id:
                routing.chat_provider_id = None
            if routing.vision_provider_id == provider_id:
                routing.vision_provider_id = None
            routing.fallback_provider_ids = [
                fid for fid in routing.fallback_provider_ids if fid != provider_id
            ]

            self._save_models_locked(next_providers, routing)
            return SettingsResponse(
                providers=[to_public(p) for p in next_providers],
                routing=routing,
            )

    def get_routing(self) -> RoutingConfig:
        with self._lock:
            _, routing = self._load_models_locked()
            return routing

    def set_routing(self, routing: RoutingConfig) -> SettingsResponse:
        with self._lock:
            providers, _ = self._load_models_locked()
            valid_ids = {p.id for p in providers}

            if routing.chat_provider_id is not None and routing.chat_provider_id not in valid_ids:
                raise ValueError(f"无效的主对话模型 ID: {routing.chat_provider_id}")
            if (
                routing.vision_provider_id is not None
                and routing.vision_provider_id not in valid_ids
            ):
                raise ValueError(f"无效的多模态读图模型 ID: {routing.vision_provider_id}")

            cleaned_fallbacks: List[str] = []
            seen: set[str] = set()
            for fid in routing.fallback_provider_ids:
                if fid not in valid_ids:
                    raise ValueError(f"无效的备用回退模型 ID: {fid}")
                if fid == routing.chat_provider_id or fid in seen:
                    continue
                seen.add(fid)
                cleaned_fallbacks.append(fid)

            normalized = RoutingConfig(
                chat_provider_id=routing.chat_provider_id,
                vision_provider_id=routing.vision_provider_id,
                fallback_provider_ids=cleaned_fallbacks,
            )
            self._save_models_locked(providers, normalized)
            return SettingsResponse(
                providers=[to_public(p) for p in providers],
                routing=normalized,
            )


_STORE_LOCK = threading.Lock()
_STORE_CACHE: Dict[Path, ProviderStore] = {}


def get_provider_store() -> ProviderStore:
    path = default_data_dir() / "providers.json"
    with _STORE_LOCK:
        store = _STORE_CACHE.get(path)
        if store is None:
            store = ProviderStore(path)
            _STORE_CACHE[path] = store
        return store
