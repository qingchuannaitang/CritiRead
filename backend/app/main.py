"""CritiRead local backend API — Milestone 5 (SQLite library, Markdown export & 7-step engine)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from typing import AsyncIterator, List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.routers.export import router as export_router
from app.routers.ocr import router as ocr_router
from app.routers.papers import router as papers_router
from app.routers.sessions import router as sessions_router
from app.routers.settings import router as settings_router
from app.routers.system import router as system_router
from app.services.db import init_and_migrate_db
from app.services.markdown_exporter import init_export_storage
from app.version import APP_VERSION


DEFAULT_CORS_ORIGINS: List[str] = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
]


def get_cors_origins() -> List[str]:
    raw_base = os.environ.get("CORS_ORIGINS", "").strip()
    base = (
        [origin.strip() for origin in raw_base.split(",") if origin.strip()]
        if raw_base
        else list(DEFAULT_CORS_ORIGINS)
    )
    extra_raw = os.environ.get("CRITIREAD_EXTRA_ORIGINS", "").strip()
    extra = [origin.strip() for origin in extra_raw.split(",") if origin.strip()]

    merged: List[str] = []
    seen: set[str] = set()
    for origin in base + extra:
        if origin not in seen:
            seen.add(origin)
            merged.append(origin)
    return merged or list(DEFAULT_CORS_ORIGINS)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_and_migrate_db()
    init_export_storage()
    yield


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "critiread-backend"
    version: str = APP_VERSION


app = FastAPI(
    title="CritiRead Backend",
    version=APP_VERSION,
    description="CritiRead local backend API (Tauri v2 desktop Sidecar, pluggable OCR, SQLite library & 7-step engine)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=[
        "Content-Length",
        "Accept-Ranges",
        "Content-Range",
        "Content-Disposition",
    ],
)

app.include_router(papers_router)
app.include_router(settings_router)
app.include_router(ocr_router)
app.include_router(sessions_router)
app.include_router(export_router)
app.include_router(system_router)


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
async def health_check() -> HealthResponse:
    """Verify that the CritiRead local backend is running."""
    return HealthResponse(
        status="ok",
        service="critiread-backend",
        version=APP_VERSION,
    )
