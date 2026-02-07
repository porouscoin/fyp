"""Application factory – initialise shared state for FastAPI."""
from __future__ import annotations

from .bootstrap import init_app_state as create_app_state

__all__ = ["create_app_state"]
