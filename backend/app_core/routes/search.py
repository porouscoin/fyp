"""Keyword search routes (FastAPI)."""
from __future__ import annotations

import json
import os
import re

import numpy as np
from fastapi import APIRouter, Request, Form
from pydantic import BaseModel
from sklearn.metrics.pairwise import cosine_similarity

router = APIRouter(tags=["search"])


# ── Semantic (natural-language) search ────────────────────────────────────────

class SemanticSearchRequest(BaseModel):
    query: str
    max_results: int = 10


@router.post("/semantic-search")
async def semantic_search(request: Request, body: SemanticSearchRequest):
    """Encode the user's natural-language query with the same sentence model
    used for the paper corpus and return the most similar papers by cosine distance."""
    state = request.app.state.app_state

    if state.df is None or state.embeddings is None:
        return {"error": "No paper data loaded. Please run prepare_data.py first."}

    query = body.query.strip()
    if not query:
        return {"error": "Please provide a search query."}

    max_results = max(1, min(body.max_results, 100))

    try:
        # Encode query with the same model used for paper embeddings
        query_embedding = state.sentence_model.encode(
            [query], convert_to_tensor=False, show_progress_bar=False
        )
        if hasattr(query_embedding, "cpu"):
            query_embedding = query_embedding.cpu().numpy()
        query_embedding = np.array(query_embedding).reshape(1, -1)

        # Cosine similarity against every paper
        similarities = cosine_similarity(query_embedding, state.embeddings)[0]

        # Top-N indices (descending similarity)
        top_indices = np.argsort(similarities)[::-1][:max_results]

        df = state.df
        papers = []
        for rank, idx in enumerate(top_indices, 1):
            row = df.iloc[idx]
            title = str(row.get("title", "Untitled"))
            authors = row.get("authors", [])
            if isinstance(authors, str):
                authors = [a.strip() for a in authors.split(",")]
            authors = list(authors)[:3] if len(authors) > 3 else list(authors)

            published = "Unknown"
            pub_val = row.get("published")
            if pub_val is not None:
                try:
                    published = pub_val.strftime("%Y-%m-%d")
                except Exception:
                    published = str(pub_val)

            abstract = str(row.get("cleaned_text", ""))[:300]
            if len(abstract) == 300:
                abstract += "..."

            pdf_url = str(row.get("pdf_url", ""))
            arxiv_id = ""
            if pdf_url:
                arxiv_id = re.sub(r"v\d+$", "", pdf_url.split("/")[-1])

            papers.append({
                "rank": rank,
                "title": title,
                "authors": authors,
                "published": published,
                "abstract": abstract,
                "pdf_url": pdf_url,
                "arxiv_id": arxiv_id,
                "arxiv_url": f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "",
                "similarity": round(float(similarities[idx]), 4),
            })

        return {
            "success": True,
            "papers": papers,
            "total_results": len(papers),
            "query": query,
            "search_info": f"Found {len(papers)} papers most relevant to your query",
        }
    except Exception as exc:
        return {"error": f"Semantic search failed: {str(exc)}"}


@router.post("/search-keywords")
async def search_by_keywords(
    request: Request,
    keywords: str = Form(""),
    max_results: int = Form(20),
    date_from: int = Form(None),
    date_to: int = Form(None),
    sort_by: str = Form("relevance"),
    category: str = Form(""),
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
        papers = api_handler.search_papers_by_keywords(
            keywords,
            max_results,
            date_from=date_from or None,
            date_to=date_to or None,
            sort_by=sort_by or "relevance",
            category=category.strip() or None,
        )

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
        print(f"⚠️ Search error: {exc}")
        return {"error": "Search failed. Please try again with different keywords."}


# ── helper shared by search-query ─────────────────────────────────────────────
def _format_paper_list(papers, *, max_results: int = 50):
    paper_list = []
    for index, paper in enumerate(papers[:max_results], 1):
        try:
            authors = [a.name for a in paper.authors] if paper.authors else ["Unknown Authors"]
            authors_list = authors[:3]
            arxiv_id = re.sub(r"v\d+$", "", paper.entry_id.split("/")[-1])
            abstract = (paper.summary or "No abstract available")
            if len(abstract) > 300:
                abstract = abstract[:300] + "..."
            try:
                published = paper.published.strftime("%Y-%m-%d") if paper.published else "Unknown"
            except Exception:
                published = str(getattr(paper, "published", "Unknown"))
            paper_list.append({
                "rank": index,
                "title": getattr(paper, "title", "Untitled") or "Untitled",
                "authors": authors_list,
                "published": published,
                "abstract": abstract,
                "pdf_url": getattr(paper, "pdf_url", "") or "",
                "arxiv_id": arxiv_id,
                "arxiv_url": f"https://arxiv.org/abs/{arxiv_id}",
            })
        except Exception:
            continue
    return paper_list


@router.post("/search-query")
async def search_by_natural_query(
    request: Request,
    query: str = Form(""),
    max_results: int = Form(20),
):
    """Use an LLM to parse a natural-language query into structured arXiv search params."""
    state = request.app.state.app_state
    api_handler = state.api_handler

    try:
        if not query.strip():
            return {"error": "Please provide a search query"}

        max_results = max(1, min(max_results, 100))

        # ── Step 1: Ask Groq to parse the query ───────────────────────────
        groq_url   = os.getenv("GROQ_URL",   "https://api.groq.com/openai/v1/chat/completions")
        groq_key   = os.getenv("GROQ_API_KEY", "")
        groq_model = os.getenv("GROQ_MODEL",  "llama-3.1-8b-instant")

        system_prompt = (
            "You are a research paper search assistant. "
            "Given a natural-language search request, extract structured parameters. "
            "Return ONLY valid JSON with exactly these fields:\n"
            "  keywords  : string – concise technical keywords for arXiv (no filler words)\n"
            "  date_from : integer year or null  (e.g. 2020)\n"
            "  date_to   : integer year or null  (e.g. 2024)\n"
            "  sort_by   : \"relevance\" or \"date\"\n\n"
            "Examples:\n"
            "  Input: 'papers on transformers for NLP from 2020 to 2022'\n"
            "  Output: {\"keywords\":\"transformers NLP\",\"date_from\":2020,\"date_to\":2022,\"sort_by\":\"relevance\"}\n"
            "  Input: 'latest papers on diffusion models'\n"
            "  Output: {\"keywords\":\"diffusion models\",\"date_from\":null,\"date_to\":null,\"sort_by\":\"date\"}"
        )

        structured: dict = {}
        parsed_labels: dict = {}

        try:
            resp = http_requests.post(
                groq_url,
                json={
                    "model": groq_model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user",   "content": query},
                    ],
                    "max_tokens": 120,
                    "temperature": 0.1,
                },
                headers={
                    "Authorization": f"Bearer {groq_key}",
                    "Content-Type": "application/json",
                },
                timeout=20,
            )
            if resp.status_code == 200:
                raw = resp.json()["choices"][0]["message"]["content"]
                m = re.search(r'\{.*?\}', raw, re.DOTALL)
                if m:
                    structured = json.loads(m.group())
        except Exception as llm_err:
            print(f"⚠️  LLM query parse failed ({llm_err}); falling back to raw query")

        keywords  = str(structured.get("keywords") or query).strip() or query
        date_from = structured.get("date_from")
        date_to   = structured.get("date_to")
        sort_by   = structured.get("sort_by", "relevance")

        if date_from:
            parsed_labels["date_from"] = date_from
        if date_to:
            parsed_labels["date_to"] = date_to
        parsed_labels["sort_by"] = sort_by
        parsed_labels["keywords"] = keywords

        print(f"🤖 Parsed query → {parsed_labels}")

        # ── Step 2: Run the arXiv search ──────────────────────────────────
        papers = api_handler.search_papers_by_query_params(
            keywords=keywords,
            date_from=date_from,
            date_to=date_to,
            sort_by=sort_by,
            max_results=max_results,
        )

        if not papers:
            return {
                "error": (
                    f'No papers found for "{keywords}"'
                    + (f" between {date_from}–{date_to}" if date_from or date_to else "")
                    + ". Try rephrasing your query."
                ),
                "parsed": parsed_labels,
            }

        paper_list = _format_paper_list(papers, max_results=max_results)
        if not paper_list:
            return {"error": "Found papers but could not process them.", "parsed": parsed_labels}

        date_range_str = ""
        if date_from or date_to:
            date_range_str = f" ({date_from or '…'}–{date_to or 'present'})"

        return {
            "success": True,
            "papers": paper_list,
            "total_results": len(paper_list),
            "keywords": keywords,
            "parsed": parsed_labels,
            "search_info": f"Found {len(paper_list)} papers for \"{keywords}\"{date_range_str}",
        }

    except Exception as exc:
        print(f"⚠️ Query search error: {exc}")
        return {"error": "Search failed. Please try rephrasing your query."}
