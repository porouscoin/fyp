"""FastAPI route registration."""
from __future__ import annotations

from .analyze import router as analyze_router
from .search import router as search_router
from .system import router as system_router
from .progress import router as progress_router
from .trends import router as trends_router
from .qa import router as qa_router

__all__ = [
    "analyze_router",
    "search_router",
    "system_router",
    "progress_router",
    "trends_router",
    "qa_router",
]
