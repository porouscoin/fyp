"""Keyword search routes (FastAPI)."""
from __future__ import annotations

import re

from fastapi import APIRouter, Request, Form

router = APIRouter(tags=["search"])


@router.post("/search-keywords")
async def search_by_keywords(
    request: Request,
    keywords: str = Form(""),
    max_results: int = Form(20),
):
    state = request.app.state.app_state
    api_handler = state.api_handler

    try:
        if not keywords:
            return {"error": "Please provide search keywords"}

        if max_results > 100:
            max_results = 100
        elif max_results < 1:
            max_results = 20

        print(f"🔍 Searching arXiv for: {keywords}")
        papers = api_handler.search_papers_by_keywords(keywords, max_results)

        if not papers:
            simplified_query = api_handler.simplify_search_query(keywords)
            key_terms = api_handler.extract_key_terms(keywords)
            error_msg = f'No papers found for "{keywords}". '
            if simplified_query != keywords:
                error_msg += f"Try simplifying your search terms or use keywords like: {', '.join(key_terms[:5])}"
            else:
                error_msg += "Try using different or more general keywords."
            return {
                "error": error_msg,
                "suggestions": key_terms[:5] if key_terms else [],
                "simplified_query": simplified_query,
            }

        paper_list = []
        for index, paper in enumerate(papers, 1):
            try:
                authors = [a.name for a in paper.authors] if paper.authors else ["Unknown Authors"]
                authors_list = authors[:3] if len(authors) > 3 else authors

                arxiv_id = paper.entry_id.split("/")[-1]
                arxiv_id_clean = re.sub(r"v\d+$", "", arxiv_id)

                abstract = paper.summary if hasattr(paper, "summary") and paper.summary else "No abstract available"
                if len(abstract) > 300:
                    abstract = abstract[:300] + "..."

                published = "Unknown"
                if hasattr(paper, "published") and paper.published:
                    try:
                        published = paper.published.strftime("%Y-%m-%d")
                    except Exception:
                        published = str(paper.published)

                paper_list.append({
                    "rank": index,
                    "title": paper.title if hasattr(paper, "title") and paper.title else "Untitled",
                    "authors": authors_list,
                    "published": published,
                    "abstract": abstract,
                    "pdf_url": paper.pdf_url if hasattr(paper, "pdf_url") else "",
                    "arxiv_id": arxiv_id_clean,
                    "arxiv_url": f"https://arxiv.org/abs/{arxiv_id_clean}",
                })
            except Exception:
                continue

        if not paper_list:
            return {"error": "Found papers but could not process them."}

        return {
            "success": True,
            "papers": paper_list,
            "total_results": len(paper_list),
            "keywords": keywords,
            "search_info": f"Successfully found {len(paper_list)} papers",
        }
    except Exception as exc:
        return {"error": f"Search failed: {str(exc)}."}
