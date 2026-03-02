"""Q&A route – ask questions about a paper via RAG."""
from __future__ import annotations

import asyncio
import os
import threading

from fastapi import APIRouter, Request, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Dict, List, Optional

router = APIRouter(tags=["qa"])

# Track background embedding jobs: paper_key → status
# status is one of: "processing", "ready", or "error: <message>"
_prepare_status: Dict[str, str] = {}
_prepare_lock = threading.Lock()


class QARequest(BaseModel):
    question: str
    arxiv_id: Optional[str] = None
    pdf_url: Optional[str] = None
    title: Optional[str] = None
    chat_history: Optional[List[dict]] = None
    mode: Optional[str] = "concise"


class PrepareRequest(BaseModel):
    arxiv_id: Optional[str] = None
    pdf_url: Optional[str] = None
    title: Optional[str] = None


def _run_prepare(qa, paper_key: str, arxiv_id, pdf_url, title):
    """Background thread target: generate embeddings and update status."""
    try:
        qa._ensure_embeddings(paper_key, arxiv_id, pdf_url, title)
        with _prepare_lock:
            _prepare_status[paper_key] = "ready"
    except Exception as exc:
        with _prepare_lock:
            _prepare_status[paper_key] = f"error: {exc}"


@router.post("/paper-qa/prepare")
async def paper_qa_prepare(request: Request, body: PrepareRequest):
    """Start embedding generation in background (non-blocking).

    Returns immediately with status. Frontend should poll this endpoint
    until status is 'ready'.
    """
    state = request.app.state.app_state
    qa = state.paper_qa

    paper_key = body.arxiv_id or body.pdf_url
    if not paper_key:
        return {"status": "error", "error": "An ArXiv ID or PDF URL is required."}

    # Check if embeddings already exist in DB (fast path)
    from app_core.database import get_db_session
    from app_core.models import QAChunkEmbedding
    db = get_db_session()
    try:
        count = db.query(QAChunkEmbedding).filter_by(paper_key=paper_key).count()
        if count > 0:
            return {"status": "ready"}
    finally:
        db.close()

    # Check if a background job is already running / finished
    with _prepare_lock:
        current = _prepare_status.get(paper_key)
        if current == "ready":
            return {"status": "ready"}
        if current == "processing":
            return {"status": "processing"}
        if current and current.startswith("error:"):
            error_msg = current[7:]
            # Clear the error so user can retry
            del _prepare_status[paper_key]
            return {"status": "error", "error": error_msg}

        # Start a new background job
        _prepare_status[paper_key] = "processing"

    thread = threading.Thread(
        target=_run_prepare,
        args=(qa, paper_key, body.arxiv_id, body.pdf_url, body.title),
        daemon=True,
    )
    thread.start()
    return {"status": "processing"}


@router.post("/paper-qa")
async def paper_qa(request: Request, body: QARequest):
    """Answer a question about a paper using RAG."""
    state = request.app.state.app_state
    qa = state.paper_qa

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        lambda: qa.ask(
            question=body.question,
            arxiv_id=body.arxiv_id,
            pdf_url=body.pdf_url,
            title=body.title,
            chat_history=body.chat_history,
            mode=body.mode or "concise",
        ),
    )
    return result


@router.get("/pdf-proxy")
async def pdf_proxy(
    request: Request,
    arxiv_id: Optional[str] = Query(None),
    pdf_url: Optional[str] = Query(None),
):
    """Serve a paper's PDF for the in-app viewer (avoids CORS issues)."""
    state = request.app.state.app_state
    qa = state.paper_qa

    try:
        local_path = qa.resolve_pdf_path(arxiv_id=arxiv_id, pdf_url=pdf_url)
        if not os.path.exists(local_path):
            return {"error": "PDF not found"}
        return FileResponse(
            local_path,
            media_type="application/pdf",
            headers={"Cache-Control": "public, max-age=3600"},
        )
    except Exception as exc:
        return {"error": str(exc)}
