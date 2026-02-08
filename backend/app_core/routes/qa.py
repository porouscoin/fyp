"""Q&A route – ask questions about a paper via RAG."""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel
from typing import List, Optional

router = APIRouter(tags=["qa"])


class QARequest(BaseModel):
    question: str
    arxiv_id: Optional[str] = None
    pdf_url: Optional[str] = None
    title: Optional[str] = None
    chat_history: Optional[List[dict]] = None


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
    )
    return result
