"""GitHub Release update checker and allowlisted native browser URL opener."""

from __future__ import annotations

from datetime import datetime, timezone
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, Optional, Tuple
import urllib.parse

import httpx

from app.schemas.system import (
    OpenExternalUrlResponse,
    ReleaseAssetInfo,
    UpdateCheckResponse,
)
from app.version import (
    APP_VERSION,
    GITHUB_LATEST_RELEASE_API,
    GITHUB_RELEASES_URL,
)

SEMVER_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:[-+](.+))?$")
CONTROL_CHARS_RE = re.compile(r"[\r\n\x00]")

SUCCESS_CACHE_TTL_SECONDS = 1800.0  # 30 minutes
FAILURE_CACHE_TTL_SECONDS = 60.0

ALLOWED_EXTERNAL_HOSTS = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "platform.deepseek.com",
        "api-docs.deepseek.com",
        "mineru.net",
        "aistudio.baidu.com",
        "paddleocr.ai",
        "open.bigmodel.cn",
        "bigmodel.cn",
        "aistudio.google.com",
        "console.anthropic.com",
        "platform.openai.com",
        "platform.moonshot.cn",
        "platform.minimaxi.com",
    }
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def normalize_version_string(raw: str) -> Optional[str]:
    text = (raw or "").strip()
    m = SEMVER_RE.match(text)
    if not m:
        return None
    base = f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(3))}"
    suffix = m.group(4)
    return f"{base}-{suffix}" if suffix else base


def parse_semver(raw: str) -> Optional[Tuple[int, int, int, int]]:
    """Parse SemVer into comparable tuple; stable release sorts higher than pre-release."""
    text = (raw or "").strip()
    m = SEMVER_RE.match(text)
    if not m:
        return None
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    is_stable = 0 if m.group(4) else 1
    return (major, minor, patch, is_stable)


def is_newer_version(latest: str, current: str) -> bool:
    latest_tuple = parse_semver(latest)
    current_tuple = parse_semver(current)
    if latest_tuple is None or current_tuple is None:
        return False
    return latest_tuple > current_tuple


def _extract_assets(
    raw_assets: Any,
) -> Tuple[Optional[ReleaseAssetInfo], Optional[ReleaseAssetInfo]]:
    macos_asset: Optional[ReleaseAssetInfo] = None
    windows_setup: Optional[ReleaseAssetInfo] = None
    windows_any_exe: Optional[ReleaseAssetInfo] = None

    if not isinstance(raw_assets, list):
        return None, None

    for item in raw_assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        dl_url = str(item.get("browser_download_url") or "").strip()
        size_bytes = int(item.get("size") or 0)
        if not name or not dl_url.lower().startswith("https://"):
            continue
        lower = name.lower()
        info = ReleaseAssetInfo(
            name=name,
            download_url=dl_url,
            size_bytes=max(0, size_bytes),
        )
        if lower.endswith(".dmg") and macos_asset is None:
            macos_asset = info
        elif lower.endswith("-setup.exe") and windows_setup is None:
            windows_setup = info
        elif lower.endswith(".exe") and windows_any_exe is None:
            windows_any_exe = info

    return macos_asset, (windows_setup or windows_any_exe)


class UpdateChecker:
    def __init__(
        self,
        *,
        api_url: str = GITHUB_LATEST_RELEASE_API,
        releases_url: str = GITHUB_RELEASES_URL,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        self.api_url = api_url
        self.releases_url = releases_url
        self._transport = transport
        self._timeout_seconds = timeout_seconds
        self._cached_response: Optional[UpdateCheckResponse] = None
        self._cached_at_mono: float = 0.0
        self._cached_version_key: str = ""

    def clear_cache(self) -> None:
        self._cached_response = None
        self._cached_at_mono = 0.0
        self._cached_version_key = ""

    async def check_for_update(
        self,
        *,
        force: bool = False,
        current_version: str = APP_VERSION,
    ) -> UpdateCheckResponse:
        now_mono = time.monotonic()
        if (
            not force
            and self._cached_response is not None
            and self._cached_version_key == current_version
        ):
            ttl = (
                SUCCESS_CACHE_TTL_SECONDS
                if self._cached_response.checked
                else FAILURE_CACHE_TTL_SECONDS
            )
            if (now_mono - self._cached_at_mono) < ttl:
                return self._cached_response

        checked_at = _now_iso()
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"CritiRead/{current_version}",
        }

        try:
            client_kwargs: Dict[str, Any] = {
                "timeout": self._timeout_seconds,
                "follow_redirects": True,
            }
            if self._transport is not None:
                client_kwargs["transport"] = self._transport

            async with httpx.AsyncClient(**client_kwargs) as client:
                resp = await client.get(self.api_url, headers=headers)

            if resp.status_code != 200:
                if resp.status_code == 403:
                    err_msg = "GitHub API 请求频率受限，请稍后再试或直接前往 Releases 页面查看"
                elif resp.status_code == 404:
                    err_msg = "暂未找到已发布的正式 Release 版本"
                else:
                    err_msg = f"检查更新返回异常状态码（HTTP {resp.status_code}）"
                result = UpdateCheckResponse(
                    checked=False,
                    current_version=current_version,
                    has_update=False,
                    release_url=self.releases_url,
                    checked_at=checked_at,
                    error=err_msg,
                )
                self._store_cache(result, current_version, now_mono)
                return result

            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError("GitHub Release 响应格式无效")

            tag_name = str(data.get("tag_name") or "").strip()
            latest_ver = normalize_version_string(tag_name)
            is_draft = bool(data.get("draft", False))
            is_prerelease = bool(data.get("prerelease", False))

            raw_html_url = str(data.get("html_url") or "").strip()
            release_url = (
                raw_html_url
                if raw_html_url.lower().startswith("https://")
                else self.releases_url
            )
            release_title = str(data.get("name") or tag_name or "").strip() or None
            release_notes = str(data.get("body") or "").strip() or None
            published_at = str(data.get("published_at") or "").strip() or None
            macos_asset, windows_asset = _extract_assets(data.get("assets"))

            has_update = (
                bool(latest_ver)
                and not is_draft
                and not is_prerelease
                and is_newer_version(latest_ver or "", current_version)
            )

            result = UpdateCheckResponse(
                checked=True,
                current_version=current_version,
                latest_version=latest_ver,
                latest_tag=tag_name or None,
                has_update=has_update,
                release_url=release_url,
                release_title=release_title,
                release_notes=release_notes,
                published_at=published_at,
                macos_asset=macos_asset,
                windows_asset=windows_asset,
                checked_at=checked_at,
                error=None,
            )
            self._store_cache(result, current_version, now_mono)
            return result
        except Exception as exc:
            result = UpdateCheckResponse(
                checked=False,
                current_version=current_version,
                has_update=False,
                release_url=self.releases_url,
                checked_at=checked_at,
                error=f"无法连接 GitHub 检查更新：{exc}",
            )
            self._store_cache(result, current_version, now_mono)
            return result

    def _store_cache(
        self,
        result: UpdateCheckResponse,
        current_version: str,
        now_mono: float,
    ) -> None:
        self._cached_response = result
        self._cached_version_key = current_version
        self._cached_at_mono = now_mono


_default_checker: Optional[UpdateChecker] = None


def get_update_checker() -> UpdateChecker:
    global _default_checker
    if _default_checker is None:
        _default_checker = UpdateChecker()
    return _default_checker


def validate_external_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("URL 不能为空")
    if len(cleaned) > 2048 or CONTROL_CHARS_RE.search(cleaned):
        raise ValueError("URL 格式非法")

    parsed = urllib.parse.urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()

    if scheme != "https":
        raise PermissionError("为保障本地安全，仅允许打开受信任的 HTTPS 外部链接")
    if host not in ALLOWED_EXTERNAL_HOSTS:
        raise PermissionError(
            f"为保障本地安全，拒绝打开未授权域名：{host or '(empty)'}"
        )
    return cleaned


def open_external_url_native(raw_url: str) -> OpenExternalUrlResponse:
    """Open an allowlisted HTTPS URL in the user's default system browser."""
    clean_url = validate_external_url(raw_url)

    if sys.platform == "darwin":
        subprocess.Popen(
            ["open", clean_url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    elif sys.platform == "win32":
        os.startfile(clean_url)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(
            ["xdg-open", clean_url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    return OpenExternalUrlResponse(opened=True, url=clean_url)
