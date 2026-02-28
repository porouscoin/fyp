"""Q&A route – ask questions about a paper via RAG."""
from __future__ import annotations

import os

from fastapi import APIRouter, Request, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional

router = APIRouter(tags=["qa"])


class QARequest(BaseModel):
    question: str
    arxiv_id: Optional[str] = None
    pdf_url: Optional[str] = None
    title: Optional[str] = None
    chat_history: Optional[List[dict]] = None
    mode: Optional[str] = "concise"


@router.post("/paper-qa")
async def paper_qa(request: Request, body: QARequest):
    """Answer a question about a paper using RAG."""
    state = request.app.state.app_state
    qa = state.paper_qa

    result = qa.ask(
        question=body.question,
        arxiv_id=body.arxiv_id,
        pdf_url=body.pdf_url,
        title=body.title,
        chat_history=body.chat_history,
        mode=body.mode or "concise",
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
