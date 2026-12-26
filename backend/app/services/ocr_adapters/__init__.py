"""Pluggable high-precision OCR protocol adapters (GLM-OCR, MinerU v4, PaddleOCR)."""

from app.services.ocr_adapters.base import (
    ExtractedFigureAsset,
    OcrPageMarkdown,
    OcrParseResult,
    OcrProviderError,
)
from app.services.ocr_adapters.glm_ocr import GlmOcrAdapter
from app.services.ocr_adapters.mineru import MinerUOcrAdapter
from app.services.ocr_adapters.paddle_ocr import PaddleOcrAdapter

__all__ = [
    "ExtractedFigureAsset",
    "GlmOcrAdapter",
    "MinerUOcrAdapter",
    "OcrPageMarkdown",
    "OcrParseResult",
    "OcrProviderError",
    "PaddleOcrAdapter",
]
