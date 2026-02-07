"""Progress tracking helpers used for long running requests."""
from __future__ import annotations

import queue
import threading
import time
from typing import Dict, Optional


class ProgressManager:
    """Maintain per-session queues for server-sent events."""

    def __init__(self) -> None:
        self._queues: Dict[str, queue.Queue] = {}
        self._lock = threading.Lock()

    def create_session(self, session_id: str) -> None:
        with self._lock:
            self._queues[session_id] = queue.Queue()

    def send(
        self,
        session_id: str,
        step: str,
        message: str,
        completed: bool = False,
        progress: Optional[float] = None,
        extra: Optional[Dict[str, object]] = None,
    ) -> None:
        with self._lock:
            if session_id not in self._queues:
                return
            progress_data = {
                "step": step,
                "message": message,
                "completed": completed,
                "timestamp": time.time(),
            }
            if progress is not None:
                progress_data["progress"] = progress
            if extra:
                progress_data.update(extra)
            self._queues[session_id].put(progress_data)
            print(f"📊 Progress [{session_id}]: {step} - {message}")

    def cleanup(self, session_id: str) -> None:
        with self._lock:
            if session_id in self._queues:
                del self._queues[session_id]

    def get_queue(self, session_id: str):
        return self._queues.get(session_id)
