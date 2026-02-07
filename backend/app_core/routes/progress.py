"""Server-sent events endpoint supplying progress updates (FastAPI)."""
from __future__ import annotations

import json
import queue
import time

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

router = APIRouter(tags=["progress"])


@router.get("/progress/{session_id}")
async def progress_stream(session_id: str, request: Request):
    state = request.app.state.app_state
    progress_queue = state.progress.get_queue(session_id)

    def generate():
        if progress_queue is None:
            yield f"data: {json.dumps({'error': 'Session not found'})}\n\n"
            return

        start_time = time.time()
        max_duration = 300
        heartbeat_count = 0

        try:
            while True:
                if time.time() - start_time > max_duration:
                    yield f"data: {json.dumps({'error': 'Processing timeout'})}\n\n"
                    break
                try:
                    timeout = 45 if heartbeat_count < 10 else 30
                    progress_data = progress_queue.get(timeout=timeout)
                    yield f"data: {json.dumps(progress_data)}\n\n"
                    heartbeat_count = 0
                    if progress_data.get("completed") and progress_data.get("step") == "complete":
                        break
                except queue.Empty:
                    heartbeat_count += 1
                    elapsed_minutes = (time.time() - start_time) / 60
                    if heartbeat_count <= 3:
                        payload = {"heartbeat": True, "message": f"Processing... ({elapsed_minutes:.1f}min)"}
                    elif heartbeat_count <= 6:
                        payload = {"heartbeat": True, "message": "Large paper detected - processing may take longer..."}
                    else:
                        payload = {"timeout_warning": True, "message": "Processing is taking longer than expected."}
                    yield f"data: {json.dumps(payload)}\n\n"
                except Exception:
                    break
        finally:
            state.progress.cleanup(session_id)

    return StreamingResponse(generate(), media_type="text/event-stream")
