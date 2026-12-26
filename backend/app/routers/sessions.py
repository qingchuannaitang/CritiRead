"""REST & SSE routes for 7-step critical reading sessions and dual-mode engine."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas.session import (
    ReadingSession,
    SessionChatRequest,
    SessionPatchRequest,
    SessionStartRequest,
)
from app.services.llm_router import LLMRouter, get_llm_router
from app.services.session_engine import (
    apply_session_patch,
    load_or_create_session,
    reset_session,
    stream_session_chat,
    stream_session_start,
)

router = APIRouter(prefix="/api/papers/{paper_id}/session", tags=["sessions"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.get("", response_model=ReadingSession)
async def get_paper_session(paper_id: str) -> ReadingSession:
    try:
        return load_or_create_session(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("", response_model=ReadingSession)
async def patch_paper_session(
    paper_id: str,
    payload: SessionPatchRequest,
) -> ReadingSession:
    try:
        return apply_session_patch(paper_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/start")
async def start_paper_session_stream(
    paper_id: str,
    payload: SessionStartRequest | None = Body(default=None),
    llm_router: LLMRouter = Depends(get_llm_router),
) -> StreamingResponse:
    try:
        # Validate paper exists before starting SSE stream
        load_or_create_session(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    direct_stage = payload.direct_stage if payload else None
    return StreamingResponse(
        stream_session_start(paper_id, llm_router, direct_stage=direct_stage),
        media_type="text/event-stream; charset=utf-8",
        headers=SSE_HEADERS,
    )


@router.post("/chat")
async def chat_paper_session_stream(
    paper_id: str,
    payload: SessionChatRequest,
    llm_router: LLMRouter = Depends(get_llm_router),
) -> StreamingResponse:
    try:
        load_or_create_session(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return StreamingResponse(
        stream_session_chat(paper_id, payload, llm_router),
        media_type="text/event-stream; charset=utf-8",
        headers=SSE_HEADERS,
    )


@router.post("/reset", response_model=ReadingSession)
async def reset_paper_session(paper_id: str) -> ReadingSession:
    try:
        return reset_session(paper_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
