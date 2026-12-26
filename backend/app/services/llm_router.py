"""Unified multi-provider BYOK LLM router over native httpx REST & SSE endpoints."""

from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Literal, Optional, Sequence, Tuple, Union

import httpx

from app.schemas.provider import ProviderConfig, ProviderTestResult
from app.services.provider_store import ProviderStore, get_provider_store

ChatMessage = Dict[str, str]
ImageInput = Union[bytes, str]
RoleType = Literal["chat", "vision"]

DATA_URI_RE = re.compile(r"^data:([^;]+);base64,(.+)$", re.IGNORECASE | re.DOTALL)
INLINE_THINK_RE = re.compile(r"(?s)<think>.*?</think>")
ANTHROPIC_VERSION = "2023-06-01"


def _redact(text: str, api_key: str) -> str:
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        return text
    return text.replace(cleaned_key, "***")


def _detect_image_mime(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def _normalize_images(images: Optional[Sequence[ImageInput]]) -> List[Tuple[str, str]]:
    if not images:
        return []
    normalized: List[Tuple[str, str]] = []
    for item in images:
        if isinstance(item, bytes):
            mime = _detect_image_mime(item)
            b64 = base64.b64encode(item).decode("ascii")
            normalized.append((mime, b64))
        elif isinstance(item, str):
            trimmed = item.strip()
            if not trimmed:
                continue
            m = DATA_URI_RE.match(trimmed)
            if m:
                normalized.append((m.group(1).strip(), m.group(2).strip()))
            else:
                try:
                    raw = base64.b64decode(trimmed, validate=False)
                    mime = _detect_image_mime(raw)
                except Exception:
                    mime = "image/png"
                normalized.append((mime, trimmed))
    return normalized


class ThinkTagFilter:
    """Stateful streaming filter that strips <think>...</think> across arbitrary chunk boundaries."""

    OPEN_TAG = "<think>"
    CLOSE_TAG = "</think>"

    def __init__(self) -> None:
        self._in_think = False
        self._buf = ""

    @staticmethod
    def _partial_prefix_len(text: str, tag: str) -> int:
        max_len = min(len(text), len(tag) - 1)
        for length in range(max_len, 0, -1):
            if text.endswith(tag[:length]):
                return length
        return 0

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: List[str] = []

        while self._buf:
            if not self._in_think:
                idx = self._buf.find(self.OPEN_TAG)
                if idx != -1:
                    if idx > 0:
                        out.append(self._buf[:idx])
                    self._buf = self._buf[idx + len(self.OPEN_TAG) :]
                    self._in_think = True
                else:
                    hold = self._partial_prefix_len(self._buf, self.OPEN_TAG)
                    emit_end = len(self._buf) - hold
                    if emit_end > 0:
                        out.append(self._buf[:emit_end])
                    self._buf = self._buf[emit_end:]
                    break
            else:
                idx = self._buf.find(self.CLOSE_TAG)
                if idx != -1:
                    self._buf = self._buf[idx + len(self.CLOSE_TAG) :]
                    self._in_think = False
                else:
                    hold = self._partial_prefix_len(self._buf, self.CLOSE_TAG)
                    self._buf = self._buf[len(self._buf) - hold :] if hold else ""
                    break

        return "".join(out)

    def flush(self) -> str:
        if self._in_think:
            self._buf = ""
            return ""
        rem = self._buf
        self._buf = ""
        return rem


class LLMProviderError(Exception):
    def __init__(
        self,
        *,
        provider_id: Optional[str],
        status_code: Optional[int],
        message: str,
        retryable: bool,
    ) -> None:
        super().__init__(message)
        self.provider_id = provider_id
        self.status_code = status_code
        self.message = message
        self.retryable = retryable


@dataclass
class LLMResult:
    text: str
    provider_id: str
    provider_name: str
    model: str
    used_fallback: bool
    attempts: List[Dict[str, Any]] = field(default_factory=list)
    latency_ms: int = 0
    reasoning: Optional[str] = None


def _extract_error_detail(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return ""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])[:300]
            if isinstance(err, str) and err:
                return err[:300]
            if parsed.get("message"):
                return str(parsed["message"])[:300]
            if parsed.get("detail"):
                return str(parsed["detail"])[:300]
    except Exception:
        pass
    return text[:300]


def _build_http_error(
    provider: ProviderConfig, status_code: int, raw_body: bytes
) -> LLMProviderError:
    detail = _extract_error_detail(raw_body)
    retryable = status_code == 429 or 500 <= status_code <= 599

    if status_code in (401, 403):
        prefix = "鉴权失败：API Key 无效或无权限"
    elif status_code == 404:
        prefix = "模型名或接口地址无效（404）"
    elif status_code == 429:
        prefix = "请求过多或额度不足（429）"
    elif 500 <= status_code <= 599:
        prefix = f"服务端异常（{status_code}）"
    else:
        prefix = f"请求失败（HTTP {status_code}）"

    full_msg = f"{prefix}：{detail}" if detail else prefix
    full_msg = _redact(full_msg, provider.api_key)
    return LLMProviderError(
        provider_id=provider.id,
        status_code=status_code,
        message=full_msg,
        retryable=retryable,
    )


def _build_network_error(provider: ProviderConfig, exc: Exception) -> LLMProviderError:
    if isinstance(exc, httpx.TimeoutException):
        prefix = "请求超时"
    else:
        prefix = "无法连接到接口地址"
    detail = str(exc).strip()
    full_msg = f"{prefix}：{detail[:300]}" if detail else prefix
    full_msg = _redact(full_msg, provider.api_key)
    return LLMProviderError(
        provider_id=provider.id,
        status_code=None,
        message=full_msg,
        retryable=True,
    )


def _split_system_and_chat(
    messages: Sequence[ChatMessage],
) -> Tuple[Optional[str], List[ChatMessage]]:
    sys_parts: List[str] = []
    chat_msgs: List[ChatMessage] = []
    for msg in messages:
        role = str(msg.get("role", "user")).strip().lower()
        content = str(msg.get("content", ""))
        if role == "system":
            if content.strip():
                sys_parts.append(content)
        else:
            chat_msgs.append({"role": role, "content": content})
    system_prompt = "\n\n".join(sys_parts) if sys_parts else None
    return system_prompt, chat_msgs


def _last_user_index(messages: Sequence[ChatMessage]) -> int:
    for idx in range(len(messages) - 1, -1, -1):
        if messages[idx].get("role") == "user":
            return idx
    return len(messages) - 1


# ---------------------------------------------------------------------------
# Protocol request builders & response parsers
# ---------------------------------------------------------------------------


def _build_gemini_request(
    provider: ProviderConfig,
    messages: Sequence[ChatMessage],
    images: List[Tuple[str, str]],
    *,
    max_tokens: int,
    temperature: float,
    stream: bool,
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    base = provider.base_url.rstrip("/")
    if not (base.endswith("/v1beta") or base.endswith("/v1")):
        base = f"{base}/v1beta"
    if stream:
        url = f"{base}/models/{provider.model}:streamGenerateContent?alt=sse"
    else:
        url = f"{base}/models/{provider.model}:generateContent"

    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if provider.api_key:
        headers["x-goog-api-key"] = provider.api_key

    system_prompt, chat_msgs = _split_system_and_chat(messages)
    attach_idx = _last_user_index(chat_msgs) if images and chat_msgs else -1

    contents: List[Dict[str, Any]] = []
    for idx, msg in enumerate(chat_msgs):
        g_role = "model" if msg["role"] == "assistant" else "user"
        parts: List[Dict[str, Any]] = []
        if msg["content"]:
            parts.append({"text": msg["content"]})
        if idx == attach_idx:
            for mime, b64 in images:
                parts.append({"inline_data": {"mime_type": mime, "data": b64}})
        if not parts:
            parts.append({"text": ""})
        contents.append({"role": g_role, "parts": parts})

    body: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": temperature,
        },
    }
    if system_prompt:
        body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    return url, headers, body


def _parse_gemini_payload(data: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    if not isinstance(data, dict):
        return "", None
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates, list):
        return "", None
    content = (candidates[0] or {}).get("content") or {}
    parts = content.get("parts") or []
    texts: List[str] = []
    thoughts: List[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        t = part.get("text")
        if not isinstance(t, str):
            continue
        if part.get("thought") is True:
            thoughts.append(t)
        else:
            texts.append(t)
    reasoning = "".join(thoughts) if thoughts else None
    return "".join(texts), reasoning


def _build_anthropic_request(
    provider: ProviderConfig,
    messages: Sequence[ChatMessage],
    images: List[Tuple[str, str]],
    *,
    max_tokens: int,
    temperature: float,
    stream: bool,
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    base = provider.base_url.rstrip("/")
    url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"

    headers: Dict[str, str] = {
        "content-type": "application/json",
        "anthropic-version": ANTHROPIC_VERSION,
    }
    if provider.api_key:
        headers["x-api-key"] = provider.api_key

    system_prompt, chat_msgs = _split_system_and_chat(messages)
    attach_idx = _last_user_index(chat_msgs) if images and chat_msgs else -1

    a_messages: List[Dict[str, Any]] = []
    for idx, msg in enumerate(chat_msgs):
        a_role = "assistant" if msg["role"] == "assistant" else "user"
        if idx == attach_idx and images:
            blocks: List[Dict[str, Any]] = []
            if msg["content"]:
                blocks.append({"type": "text", "text": msg["content"]})
            for mime, b64 in images:
                blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime,
                            "data": b64,
                        },
                    }
                )
            a_messages.append({"role": a_role, "content": blocks})
        else:
            a_messages.append({"role": a_role, "content": msg["content"]})

    body: Dict[str, Any] = {
        "model": provider.model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": a_messages,
        "stream": stream,
    }
    if system_prompt:
        body["system"] = system_prompt

    return url, headers, body


def _parse_anthropic_payload(data: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    blocks = data.get("content") or []
    texts: List[str] = []
    thoughts: List[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text" and isinstance(block.get("text"), str):
            texts.append(block["text"])
        elif btype == "thinking" and isinstance(block.get("thinking"), str):
            thoughts.append(block["thinking"])
    reasoning = "".join(thoughts) if thoughts else None
    return "".join(texts), reasoning


def _build_openai_request(
    provider: ProviderConfig,
    messages: Sequence[ChatMessage],
    images: List[Tuple[str, str]],
    *,
    max_tokens: int,
    temperature: float,
    stream: bool,
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    base = provider.base_url.rstrip("/")
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"

    msg_list = [{"role": str(m.get("role", "user")), "content": str(m.get("content", ""))} for m in messages]
    attach_idx = _last_user_index(msg_list) if images and msg_list else -1

    o_messages: List[Dict[str, Any]] = []
    for idx, msg in enumerate(msg_list):
        if idx == attach_idx and images:
            content_parts: List[Dict[str, Any]] = []
            if msg["content"]:
                content_parts.append({"type": "text", "text": msg["content"]})
            for mime, b64 in images:
                content_parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
            o_messages.append({"role": msg["role"], "content": content_parts})
        else:
            o_messages.append({"role": msg["role"], "content": msg["content"]})

    body: Dict[str, Any] = {
        "model": provider.model,
        "messages": o_messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": stream,
    }
    return url, headers, body


def _parse_openai_payload(data: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    choices = data.get("choices") or []
    if not choices or not isinstance(choices, list):
        return "", None
    message = (choices[0] or {}).get("message") or {}
    raw_content = message.get("content")
    if isinstance(raw_content, list):
        text = "".join(
            str(part.get("text", ""))
            for part in raw_content
            if isinstance(part, dict) and part.get("type") in (None, "text")
        )
    elif isinstance(raw_content, str):
        text = raw_content
    else:
        text = ""

    reasoning_val = message.get("reasoning_content") or message.get("reasoning")
    reasoning = str(reasoning_val) if isinstance(reasoning_val, str) and reasoning_val else None

    cleaned_text = INLINE_THINK_RE.sub("", text).strip()
    return cleaned_text, reasoning


def _build_request(
    provider: ProviderConfig,
    messages: Sequence[ChatMessage],
    images: List[Tuple[str, str]],
    *,
    max_tokens: int,
    temperature: float,
    stream: bool,
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    if provider.protocol == "gemini":
        return _build_gemini_request(
            provider, messages, images, max_tokens=max_tokens, temperature=temperature, stream=stream
        )
    if provider.protocol == "anthropic":
        return _build_anthropic_request(
            provider, messages, images, max_tokens=max_tokens, temperature=temperature, stream=stream
        )
    return _build_openai_request(
        provider, messages, images, max_tokens=max_tokens, temperature=temperature, stream=stream
    )


def _parse_non_stream_response(
    provider: ProviderConfig, data: Dict[str, Any]
) -> Tuple[str, Optional[str]]:
    if provider.protocol == "gemini":
        return _parse_gemini_payload(data)
    if provider.protocol == "anthropic":
        return _parse_anthropic_payload(data)
    return _parse_openai_payload(data)


# ---------------------------------------------------------------------------
# Unified LLMRouter
# ---------------------------------------------------------------------------


class LLMRouter:
    """Routes non-streaming & SSE streaming calls across Gemini, Anthropic, and OpenAI-compatible APIs."""

    def __init__(
        self,
        store: ProviderStore,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._store = store
        self._transport = transport

    def _make_client(self, timeout: float, url: str = "") -> httpx.AsyncClient:
        trust_env = True
        if url:
            host = (httpx.URL(url).host or "").lower()
            if host in ("localhost", "127.0.0.1", "::1"):
                trust_env = False
        return httpx.AsyncClient(
            transport=self._transport,
            timeout=httpx.Timeout(timeout, connect=10.0),
            trust_env=trust_env,
        )

    def _resolve_chain(self, role: RoleType, has_images: bool) -> List[ProviderConfig]:
        providers_by_id = {p.id: p for p in self._store.list_internal()}
        routing = self._store.get_routing()

        primary_id: Optional[str]
        if role == "vision" or has_images:
            primary_id = routing.vision_provider_id or routing.chat_provider_id
        else:
            primary_id = routing.chat_provider_id

        candidate_ids: List[str] = []
        if primary_id:
            candidate_ids.append(primary_id)
        for fid in routing.fallback_provider_ids:
            if fid not in candidate_ids:
                candidate_ids.append(fid)

        chain: List[ProviderConfig] = []
        for cid in candidate_ids:
            prov = providers_by_id.get(cid)
            if prov is None or not prov.enabled:
                continue
            if has_images and not prov.supports_vision:
                continue
            chain.append(prov)

        if not chain:
            msg = (
                "未配置支持读图的可用模型，请在「模型设置」中添加支持多模态的模型"
                if has_images
                else "未配置可用模型，请在「模型设置」中添加并指定主模型"
            )
            raise LLMProviderError(
                provider_id=None,
                status_code=None,
                message=msg,
                retryable=False,
            )
        return chain

    async def call_provider(
        self,
        provider: ProviderConfig,
        messages: Sequence[ChatMessage],
        images: Optional[Sequence[ImageInput]] = None,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.3,
        timeout: float = 60.0,
    ) -> Tuple[str, Optional[str]]:
        norm_images = _normalize_images(images)
        url, headers, body = _build_request(
            provider,
            messages,
            norm_images,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=False,
        )
        async with self._make_client(timeout, url) as client:
            try:
                resp = await client.post(url, headers=headers, json=body)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise _build_network_error(provider, exc) from exc

            if resp.status_code >= 400:
                raise _build_http_error(provider, resp.status_code, resp.content)

            try:
                data = resp.json()
            except Exception as exc:
                raise LLMProviderError(
                    provider_id=provider.id,
                    status_code=resp.status_code,
                    message=f"响应 JSON 解析失败：{exc}",
                    retryable=False,
                ) from exc

            if isinstance(data, dict) and data.get("error"):
                raise _build_http_error(provider, resp.status_code, resp.content)

            return _parse_non_stream_response(provider, data)

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        images: Optional[Sequence[ImageInput]] = None,
        role: RoleType = "chat",
        max_tokens: int = 1024,
        temperature: float = 0.3,
        timeout: float = 60.0,
    ) -> LLMResult:
        norm_images = _normalize_images(images)
        chain = self._resolve_chain(role=role, has_images=bool(norm_images))
        attempts: List[Dict[str, Any]] = []
        last_error: Optional[LLMProviderError] = None

        for idx, provider in enumerate(chain):
            started = time.perf_counter()
            try:
                text, reasoning = await self.call_provider(
                    provider,
                    messages,
                    images=images,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    timeout=timeout,
                )
                latency_ms = max(0, int((time.perf_counter() - started) * 1000))
                return LLMResult(
                    text=text,
                    provider_id=provider.id,
                    provider_name=provider.name,
                    model=provider.model,
                    used_fallback=(idx > 0),
                    attempts=attempts,
                    latency_ms=latency_ms,
                    reasoning=reasoning,
                )
            except LLMProviderError as exc:
                attempts.append(
                    {
                        "provider_id": provider.id,
                        "status_code": exc.status_code,
                        "error": exc.message,
                    }
                )
                last_error = exc
                if not exc.retryable:
                    raise

        summary = "; ".join(f"{a['provider_id']}: {a['error']}" for a in attempts)
        raise LLMProviderError(
            provider_id=last_error.provider_id if last_error else None,
            status_code=last_error.status_code if last_error else None,
            message=f"所有候选模型均调用失败（{summary}）",
            retryable=False,
        )

    async def _iter_provider_sse(
        self,
        provider: ProviderConfig,
        resp: httpx.Response,
    ) -> AsyncIterator[str]:
        think_filter = ThinkTagFilter()
        async for raw_line in resp.aiter_lines():
            line = raw_line.strip()
            if not line or line.startswith(":") or line.startswith("event:"):
                continue
            if not line.startswith("data:"):
                continue
            payload_str = line[5:].strip()
            if not payload_str:
                continue

            if provider.protocol == "openai_compatible":
                if payload_str == "[DONE]":
                    break
                try:
                    data = json.loads(payload_str)
                except Exception:
                    continue
                if isinstance(data, dict) and data.get("error"):
                    raise _build_http_error(provider, 500, payload_str.encode("utf-8"))
                choices = data.get("choices") or []
                if not choices or not isinstance(choices, list):
                    continue
                delta = (choices[0] or {}).get("delta") or {}
                content_piece = delta.get("content")
                if isinstance(content_piece, str) and content_piece:
                    emitted = think_filter.feed(content_piece)
                    if emitted:
                        yield emitted
            elif provider.protocol == "anthropic":
                try:
                    data = json.loads(payload_str)
                except Exception:
                    continue
                etype = data.get("type")
                if etype == "content_block_delta":
                    delta = data.get("delta") or {}
                    if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                        if delta["text"]:
                            yield delta["text"]
                elif etype == "error":
                    raise _build_http_error(provider, 500, payload_str.encode("utf-8"))
                elif etype == "message_stop":
                    break
            elif provider.protocol == "gemini":
                try:
                    data = json.loads(payload_str)
                except Exception:
                    continue
                if isinstance(data, dict) and data.get("error"):
                    raise _build_http_error(provider, 500, payload_str.encode("utf-8"))
                text_piece, _ = _parse_gemini_payload(data)
                if text_piece:
                    yield text_piece

        if provider.protocol == "openai_compatible":
            tail = think_filter.flush()
            if tail:
                yield tail

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        images: Optional[Sequence[ImageInput]] = None,
        role: RoleType = "chat",
        max_tokens: int = 1024,
        temperature: float = 0.3,
        timeout: float = 60.0,
    ) -> AsyncIterator[Dict[str, Any]]:
        norm_images = _normalize_images(images)
        chain = self._resolve_chain(role=role, has_images=bool(norm_images))
        attempts: List[Dict[str, Any]] = []
        last_error: Optional[LLMProviderError] = None

        for idx, provider in enumerate(chain):
            url, headers, body = _build_request(
                provider,
                messages,
                norm_images,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=True,
            )
            emitted_any_delta = False
            meta_emitted = False

            try:
                async with self._make_client(timeout, url) as client:
                    async with client.stream("POST", url, headers=headers, json=body) as resp:
                        if resp.status_code >= 400:
                            err_bytes = await resp.aread()
                            raise _build_http_error(provider, resp.status_code, err_bytes)

                        meta_emitted = True
                        yield {
                            "type": "meta",
                            "provider_id": provider.id,
                            "provider_name": provider.name,
                            "model": provider.model,
                            "used_fallback": idx > 0,
                            "attempts": list(attempts),
                        }

                        async for text_chunk in self._iter_provider_sse(provider, resp):
                            emitted_any_delta = True
                            yield {"type": "delta", "text": text_chunk}

                        yield {"type": "done"}
                        return
            except (httpx.TimeoutException, httpx.TransportError) as raw_exc:
                err = _build_network_error(provider, raw_exc)
                if emitted_any_delta or meta_emitted:
                    yield {"type": "error", "message": err.message}
                    return
                attempts.append(
                    {
                        "provider_id": provider.id,
                        "status_code": err.status_code,
                        "error": err.message,
                    }
                )
                last_error = err
                continue
            except LLMProviderError as err:
                if emitted_any_delta or meta_emitted:
                    yield {"type": "error", "message": err.message}
                    return
                attempts.append(
                    {
                        "provider_id": provider.id,
                        "status_code": err.status_code,
                        "error": err.message,
                    }
                )
                last_error = err
                if not err.retryable:
                    raise

        summary = "; ".join(f"{a['provider_id']}: {a['error']}" for a in attempts)
        raise LLMProviderError(
            provider_id=last_error.provider_id if last_error else None,
            status_code=last_error.status_code if last_error else None,
            message=f"所有候选模型流式调用均失败（{summary}）",
            retryable=False,
        )

    async def test_provider(self, provider: ProviderConfig) -> ProviderTestResult:
        started = time.perf_counter()
        try:
            text, _ = await self.call_provider(
                provider,
                [{"role": "user", "content": "ping — reply with the single word: pong"}],
                images=None,
                max_tokens=32,
                temperature=0.0,
                timeout=20.0,
            )
            latency_ms = max(0, int((time.perf_counter() - started) * 1000))
            reply_preview = text.strip()[:120] if text.strip() else "(空回复，可能为推理模型 token 截断)"
            return ProviderTestResult(
                ok=True,
                latency_ms=latency_ms,
                provider_id=provider.id if provider.id != "__draft__" else None,
                model=provider.model,
                reply=reply_preview,
                error=None,
                status_code=200,
            )
        except LLMProviderError as exc:
            latency_ms = max(0, int((time.perf_counter() - started) * 1000))
            return ProviderTestResult(
                ok=False,
                latency_ms=latency_ms,
                provider_id=provider.id if provider.id != "__draft__" else None,
                model=provider.model,
                reply="",
                error=exc.message,
                status_code=exc.status_code,
            )


def get_llm_router() -> LLMRouter:
    return LLMRouter(get_provider_store())
