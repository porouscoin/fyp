"""RAG-based Question Answering for research papers.

Semantic retrieval  : BAAI/bge-base-en-v1.5 embeddings stored in pgvector
LLM generation      : Llama 3.3 70B via Groq API
"""
from __future__ import annotations

import io
import os
import re
import time
import tempfile
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import arxiv
import fitz  # PyMuPDF
import requests
from sentence_transformers import SentenceTransformer

from app_core.database import get_db_session
from app_core.models import PdfCache, QAChunkEmbedding


# ── Constants ─────────────────────────────────────────────────────────
EMBEDDING_MODEL_NAME = "BAAI/bge-base-en-v1.5"   # 768-dim, best open retrieval model
EMBEDDING_DIM        = 768
EMBED_PREFIX         = "Represent this sentence: "

REQUESTS_PER_MINUTE  = 30
MAX_ANSWER_TOKENS    = 1024
SAFE_DELAY           = 2.5
BURST_DELAY          = 4.0
MAX_RETRIES          = 5

CHUNK_SIZE           = 1200   # characters per chunk (tuned for ~180 words)
CHUNK_OVERLAP        = 200    # ~17 % overlap, prevents mid-sentence cuts
TOP_K                = 6      # chunks sent as context to the LLM

# ── System prompts per answer mode ────────────────────────────────────
SYSTEM_PROMPTS = {
    "concise": (
        "You are a concise research assistant. "
        "Answer the question directly and only based on the provided context.\n\n"
        "Rules:\n"
        "1. Answer in 3-5 sentences maximum.\n"
        "2. Do NOT add sections like 'Introduction', 'Benefits', 'Conclusion', or any section not directly asked.\n"
        "3. Only answer exactly what is asked - nothing more.\n"
        "4. Use **bold** for key terms and model names.\n"
        "5. Use a short bullet list ONLY if the question explicitly asks to list multiple things.\n"
        "6. If the answer is not in the context, say exactly: 'I don't have enough information to answer that.' "
        "Do NOT add any citation brackets like [1] or [2] in that case.\n"
        "7. IMPORTANT: When you CAN answer, cite your sources using [1], [2], etc. at the end of each claim. Only cite excerpts you actually used.\n"
        "8. Do NOT cite or mention the paper's reference list or bibliography entries. Only use the actual paper content as evidence."
    ),
    "detailed": (
        "You are an expert research assistant specializing in academic papers. "
        "Answer questions strictly based on the provided context from research papers. "
        "Structure your answers clearly using the following Markdown format:\n\n"
        "- Use **bold** for key terms, model names, and important concepts.\n"
        "- Use bullet points or numbered lists when listing multiple items, steps, or findings.\n"
        "- Use ### headings to separate distinct sections if the answer covers multiple topics.\n"
        "- Be precise, informative, and thorough.\n\n"
        "IMPORTANT: When you CAN answer, cite your sources using [1], [2], etc. at the end of each claim. "
        "Only cite excerpts you actually used in your answer.\n\n"
        "Do NOT cite or mention the paper's reference list or bibliography entries. Only use the actual paper content as evidence.\n\n"
        "If the answer is not present in the context, respond with exactly: "
        "'**I don't have enough information to answer that** based on the provided paper.' "
        "Do NOT include any citation brackets like [1] or [2] in that case."
    ),
    "compare": (
        "You are an expert research assistant specializing in comparing academic papers. "
        "You have been given labelled excerpts from two papers (Paper A and Paper B). "
        "Answer the question by drawing on both papers.\n\n"
        "Rules:\n"
        "1. Use a ### heading with the paper title for each paper's section.\n"
        "2. After both per-paper sections, add a ### Key Differences section that synthesizes the most important contrasts.\n"
        "3. Use **bold** for key terms, metrics, and model names.\n"
        "4. Cite sources using [A-1], [A-2], [B-1], [B-2], etc. matching the labels given.\n"
        "5. If a paper does not contain enough information on the asked topic, explicitly state that — and do NOT add citation brackets for that paper.\n"
        "6. Be concise within each section (3-5 sentences per paper).\n"
        "7. Do NOT cite or mention the paper's reference list or bibliography entries. Only use the actual paper content as evidence."
    ),
}


class _RateLimiter:
    """Simple sliding-window rate limiter for the Groq API."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._timestamps: List[datetime] = []

    def wait_if_needed(self) -> None:
        with self._lock:
            now = datetime.now()
            cutoff = now - timedelta(minutes=1)
            self._timestamps = [t for t in self._timestamps if t > cutoff]
            if len(self._timestamps) >= REQUESTS_PER_MINUTE:
                oldest = min(self._timestamps)
                wait = max(61 - (now - oldest).total_seconds(), 1.0)
                time.sleep(wait)
            self._timestamps.append(datetime.now())


# ══════════════════════════════════════════════════════════════════════
class PaperQA:
    """Semantic RAG pipeline: embed chunks → pgvector → retrieve → Groq LLM."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "llama-3.3-70b-versatile",
        endpoint: str = "https://api.groq.com/openai/v1/chat/completions",
    ) -> None:
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.model = model
        self.endpoint = endpoint
        self._limiter = _RateLimiter()

        # Load the BGE embedding model once (lazy – only when PaperQA is first used)
        self._embed_model: Optional[SentenceTransformer] = None
        self._embed_lock = threading.Lock()

        # Per-paper lock to prevent duplicate concurrent embedding builds
        self._paper_locks: Dict[str, threading.Lock] = {}
        self._paper_locks_guard = threading.Lock()

    # ── lazy-load embedding model ─────────────────────────────────────
    def _get_embed_model(self) -> SentenceTransformer:
        if self._embed_model is None:
            with self._embed_lock:
                if self._embed_model is None:
                    print(f"🔄 Loading QA embedding model: {EMBEDDING_MODEL_NAME} ...")
                    self._embed_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
                    print("✅ QA embedding model ready.")
        return self._embed_model

    # ── embedding helpers ─────────────────────────────────────────────
    def _embed_texts(self, texts: List[str]) -> np.ndarray:
        """Embed document chunks with BGE passage prefix."""
        model = self._get_embed_model()
        prefixed = [f"{EMBED_PREFIX}{t}" for t in texts]
        return model.encode(
            prefixed,
            batch_size=64,
            normalize_embeddings=True,
            show_progress_bar=True,
        )

    def _embed_query(self, query: str) -> np.ndarray:
        """Embed a single user query with BGE query prefix."""
        model = self._get_embed_model()
        vec = model.encode(
            [f"{EMBED_PREFIX}{query}"],
            normalize_embeddings=True,
        )
        return vec[0]  # shape (768,)

    # ══════════════════════════════════════════════════════════════════
    # QUERY REWRITING  —  contextualise follow-up questions
    # ══════════════════════════════════════════════════════════════════
    def _rewrite_follow_up(
        self,
        question: str,
        chat_history: Optional[List[Dict[str, str]]],
    ) -> str:
        """If *chat_history* exists, rewrite *question* into a standalone query.

        Uses a fast LLM call so the retrieval step gets a semantically
        meaningful query instead of a vague follow-up like "what do you
        mean by that?".
        """
        if not chat_history or not self.api_key:
            return question

        # Only use the last 4 turns to keep the rewrite prompt small
        recent = chat_history[-4:]
        history_text = "\n".join(
            f"{'User' if t.get('role') == 'user' else 'Assistant'}: {t.get('content', '')}"
            for t in recent
        )

        messages = [
            {
                "role": "system",
                "content": (
                    "Rewrite the user's follow-up question into a standalone, "
                    "self-contained question that can be understood without the "
                    "conversation history. Keep it concise. Output ONLY the "
                    "rewritten question, nothing else."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Conversation so far:\n{history_text}\n\n"
                    f"Follow-up question: {question}\n\n"
                    f"Rewritten standalone question:"
                ),
            },
        ]

        try:
            self._limiter.wait_if_needed()
            resp = requests.post(
                self.endpoint,
                json={
                    "model": self.model,
                    "messages": messages,
                    "max_tokens": 150,
                    "temperature": 0.0,
                },
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=15,
            )
            if resp.status_code == 200:
                rewritten = resp.json()["choices"][0]["message"]["content"].strip()
                if rewritten:
                    print(f"🔄 Query rewrite: '{question}' → '{rewritten}'")
                    return rewritten
        except Exception as exc:
            print(f"⚠️ Query rewrite failed, using original: {exc}")

        return question

    # ══════════════════════════════════════════════════════════════════
    # PUBLIC API
    # ══════════════════════════════════════════════════════════════════
    def ask(
        self,
        question: str,
        arxiv_id: Optional[str] = None,
        pdf_url: Optional[str] = None,
        title: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
        mode: str = "concise",
    ) -> Dict[str, object]:
        """Answer *question* about a paper using semantic RAG retrieval."""
        if not self.api_key:
            return {"success": False, "answer": "Groq API key is not configured.", "sources": []}

        paper_key = arxiv_id or pdf_url
        if not paper_key:
            return {"success": False, "answer": "An ArXiv ID or PDF URL is required.", "sources": []}

        # Step 0 – rewrite follow-up questions into standalone queries
        retrieval_query = self._rewrite_follow_up(question, chat_history)

        # Step 1 – ensure chunk embeddings exist in pgvector
        try:
            self._ensure_embeddings(paper_key, arxiv_id, pdf_url, title)
        except Exception as exc:
            return {"success": False, "answer": f"Failed to load paper: {exc}", "sources": []}

        # Step 2 – semantic retrieval via pgvector cosine similarity
        try:
            relevant = self._retrieve(retrieval_query, paper_key)
        except Exception as exc:
            return {"success": False, "answer": f"Retrieval error: {exc}", "sources": []}

        if not relevant:
            return {"success": False, "answer": "Could not extract text from the paper.", "sources": []}

        # Number each chunk so the LLM can cite [1], [2], etc.
        context = "\n\n---\n\n".join(
            f"[{i+1}] (Page {r['page']}):\n{r['text']}" for i, r in enumerate(relevant)
        )

        # Build all sources (indexed)
        all_sources = []
        for i, r in enumerate(relevant):
            full_text = r["text"]
            snippet = full_text[:200].strip()
            if len(full_text) > 200:
                snippet += "..."
            all_sources.append({
                "text": full_text,
                "page": r["page"],
                "snippet": snippet,
                "score": round(r["score"], 4),
                "index": i + 1,
            })

        # Step 3 – build prompt & call Groq LLM
        messages = self._build_messages(question, context, title, chat_history, mode)
        result = self._call_llm(messages)

        # Step 4 – parse which sources the LLM actually cited
        answer = result.get("answer", "")

        # Detect "no context" answers — don't show sources in those cases
        NO_CONTEXT_PHRASES = (
            "don't have enough information",
            "do not have enough information",
            "not present in the context",
            "not in the context",
            "cannot answer",
            "no relevant information",
        )
        is_no_context = any(p in answer.lower() for p in NO_CONTEXT_PHRASES)

        if is_no_context:
            # Strip any stray citation brackets the LLM added anyway
            clean_answer = re.sub(r"\s*\[\s*[\d,\s]+\]\s*", " ", answer).strip()
            clean_answer = re.sub(r"\s+", " ", clean_answer).strip()
            result["answer"] = clean_answer
            result["sources"] = []
            result["no_context"] = True
        else:
            # Collect citations in order of first appearance: e.g. [3],[5],[2] → [3,5,2]
            cited_in_order: list[int] = []
            seen_idx: set[int] = set()
            for m in re.findall(r"\[(\d+)\]", str(answer)):
                n = int(m)
                if n not in seen_idx:
                    cited_in_order.append(n)
                    seen_idx.add(n)

            if cited_in_order:
                # Build renumber map so citations match the sources panel order 1,2,3...
                renumber = {old: new for new, old in enumerate(cited_in_order, start=1)}

                def _replace_ref(match: re.Match) -> str:
                    old = int(match.group(1))
                    return f"[{renumber[old]}]" if old in renumber else match.group(0)

                result["answer"] = re.sub(r"\[(\d+)\]", _replace_ref, answer)

                # Return sources in citation order with updated sequential indices
                source_map = {s["index"]: s for s in all_sources}
                ordered: list[dict] = []
                for old_idx in cited_in_order:
                    if old_idx in source_map:
                        s = dict(source_map[old_idx])
                        s["index"] = renumber[old_idx]
                        ordered.append(s)
                result["sources"] = ordered
            else:
                # Fallback: LLM gave no citations — show top 2 by score
                result["sources"] = all_sources[:2]

        return result

    # ══════════════════════════════════════════════════════════════════
    # MULTI-PAPER Q&A  (compare two papers)
    # ══════════════════════════════════════════════════════════════════
    def ask_multi(
        self,
        paper_a: Dict[str, Optional[str]],
        paper_b: Dict[str, Optional[str]],
        question: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, object]:
        """Answer *question* by comparing two papers via RAG retrieval."""
        if not self.api_key:
            return {"success": False, "answer": "Groq API key is not configured.", "sources": []}

        papers = {"A": paper_a, "B": paper_b}

        # Rewrite follow-up questions into standalone queries for retrieval
        retrieval_query = self._rewrite_follow_up(question, chat_history)

        # Ensure embeddings exist for both papers
        for label, p in papers.items():
            paper_key = p.get("arxiv_id") or p.get("pdf_url")
            if not paper_key:
                return {"success": False, "answer": f"Paper {label} is missing an ArXiv ID or PDF URL.", "sources": []}
            try:
                self._ensure_embeddings(paper_key, p.get("arxiv_id"), p.get("pdf_url"), p.get("title"))
            except Exception as exc:
                return {"success": False, "answer": f"Failed to load Paper {label} ('{p.get('title', paper_key)}'): {exc}", "sources": []}

        # Retrieve top chunks from both papers
        CHUNKS_PER_PAPER = 4
        all_sources: List[Dict] = []
        context_blocks: List[str] = []

        for label, p in papers.items():
            paper_key = p.get("arxiv_id") or p.get("pdf_url")
            title = p.get("title") or f"Paper {label}"

            try:
                chunks = self._retrieve(retrieval_query, paper_key, top_k=CHUNKS_PER_PAPER)
            except Exception:
                chunks = []

            if not chunks:
                context_blocks.append(f"=== Paper {label}: {title} ===\n[No relevant excerpts found]")
                continue

            block_parts = []
            for ci, c in enumerate(chunks):
                source_label = f"{label}-{ci + 1}"  # A-1, A-2, B-1, B-2
                snippet = c["text"][:200].strip()
                if len(c["text"]) > 200:
                    snippet += "..."
                all_sources.append({
                    "paper_label": label,
                    "title": title,
                    "text": c["text"],
                    "page": c["page"],
                    "snippet": snippet,
                    "score": round(c["score"], 4),
                    "index": source_label,
                })
                block_parts.append(f"[{source_label}] (Page {c['page']}):\n{c['text']}")

            context_blocks.append(f"=== Paper {label}: {title} ===\n" + "\n\n".join(block_parts))

        context = "\n\n".join(context_blocks)

        # Build system prompt
        title_a = paper_a.get("title") or "Paper A"
        title_b = paper_b.get("title") or "Paper B"
        system = (
            f"{SYSTEM_PROMPTS['compare']}\n\n"
            f"Paper A: {title_a}\n"
            f"Paper B: {title_b}"
        )

        messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
        if chat_history:
            for turn in chat_history[-6:]:
                messages.append({"role": turn.get("role", "user"), "content": turn.get("content", "")})

        messages.append({
            "role": "user",
            "content": f"Excerpts from both papers:\n\n{context}\n\nQuestion: {question}",
        })

        llm_result = self._call_llm(messages)
        answer = llm_result.get("answer", "")

        # Detect no-context answers
        NO_CONTEXT_PHRASES = (
            "don't have enough information",
            "do not have enough information",
            "not present in the context",
            "not in the context",
            "cannot answer",
            "no relevant information",
        )
        is_no_context = any(p in answer.lower() for p in NO_CONTEXT_PHRASES)
        if is_no_context:
            clean_answer = re.sub(r"\s*\[\s*[\w\d\-,\s]+\]\s*", " ", answer).strip()
            clean_answer = re.sub(r"\s+", " ", clean_answer).strip()
            return {
                "success": llm_result.get("success", False),
                "answer": clean_answer,
                "sources": [],
                "no_context": True,
            }

        # Filter sources to those actually cited
        cited: set = set()
        for m in re.findall(r"\[([AB]-\d+)\]", answer):
            cited.add(m)
        # Also match simpler [1], [2] style in case LLM simplifies
        for m in re.findall(r"\[(\d+)\]", answer):
            cited.add(m)

        filtered_sources = [s for s in all_sources if s["index"] in cited] if cited else all_sources[:4]

        return {
            "success": llm_result.get("success", False),
            "answer": answer,
            "sources": filtered_sources,
        }

    # ══════════════════════════════════════════════════════════════════
    # PDF PROXY  (unchanged API contract)
    # ══════════════════════════════════════════════════════════════════
    def resolve_pdf_path(
        self,
        arxiv_id: Optional[str] = None,
        pdf_url: Optional[str] = None,
    ) -> str:
        """Resolve a paper to a local temp file path, using DB cache."""
        resolved_url = pdf_url
        if resolved_url:
            resolved_url = str(resolved_url)
            if resolved_url.startswith("/api/temp-pdf/"):
                fname = os.path.basename(resolved_url)
                db = get_db_session()
                try:
                    cached = db.query(PdfCache).filter_by(filename=fname).first()
                    if cached:
                        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                        tmp.write(cached.pdf_data)
                        tmp.close()
                        return tmp.name
                finally:
                    db.close()
                raise FileNotFoundError(f"Uploaded PDF not found: {fname}")

        cache_key = None
        if not resolved_url and arxiv_id:
            clean_id = re.sub(r"v\d+$", "", arxiv_id.split("/")[-1].replace(".pdf", ""))
            cache_key = f"arxiv_{clean_id}.pdf"
            db = get_db_session()
            try:
                cached = db.query(PdfCache).filter_by(filename=cache_key).first()
                if cached:
                    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                    tmp.write(cached.pdf_data)
                    tmp.close()
                    return tmp.name
            finally:
                db.close()
            search = arxiv.Search(id_list=[clean_id])
            results = list(search.results())
            if not results:
                raise ValueError(f"No paper found for ID {clean_id}")
            resolved_url = str(results[0].pdf_url)
            if resolved_url.startswith("http://arxiv.org"):
                resolved_url = resolved_url.replace("http://", "https://", 1)

        if not resolved_url:
            raise ValueError("No PDF URL or ArXiv ID provided.")

        if os.path.isabs(resolved_url) and os.path.exists(resolved_url):
            return resolved_url

        if not cache_key:
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename(resolved_url) or "paper")
            cache_key = f"proxy_{safe}.pdf"

        db = get_db_session()
        try:
            cached = db.query(PdfCache).filter_by(filename=cache_key).first()
            if cached:
                tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                tmp.write(cached.pdf_data)
                tmp.close()
                return tmp.name
        finally:
            db.close()

        print(f"🌐 Downloading PDF for proxy: {resolved_url}")
        resp = requests.get(resolved_url, timeout=60)
        resp.raise_for_status()
        pdf_bytes = resp.content

        db = get_db_session()
        try:
            db.add(PdfCache(filename=cache_key, pdf_data=pdf_bytes, source_type="proxy"))
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        tmp.write(pdf_bytes)
        tmp.close()
        return tmp.name

    # ══════════════════════════════════════════════════════════════════
    # EMBEDDING PIPELINE  —  chunk → embed → store in pgvector
    # ══════════════════════════════════════════════════════════════════
    def _ensure_embeddings(
        self,
        paper_key: str,
        arxiv_id: Optional[str],
        pdf_url: Optional[str],
        title: Optional[str],
    ) -> None:
        """If embeddings for *paper_key* are not in pgvector yet, create them.

        Uses a per-paper lock so concurrent calls for the same paper
        wait for the first one to finish instead of duplicating work.
        """
        # Acquire a per-paper lock
        with self._paper_locks_guard:
            if paper_key not in self._paper_locks:
                self._paper_locks[paper_key] = threading.Lock()
            lock = self._paper_locks[paper_key]

        with lock:
            # Check again inside the lock (another call may have finished)
            db = get_db_session()
            try:
                count = db.query(QAChunkEmbedding).filter_by(paper_key=paper_key).count()
                if count > 0:
                    print(f"✅ Found {count} cached chunk embeddings for {paper_key}")
                    return
            finally:
                db.close()

            # Need to build embeddings from scratch
            print(f"📥 Building embeddings for paper: {paper_key}")

            # 1. Resolve PDF → page texts
            resolved_url = self._resolve_pdf_url(arxiv_id, pdf_url)
            pages = self._download_and_extract_pages(resolved_url)
            if not pages:
                raise ValueError("Could not extract any text from the paper PDF.")

            # 2. Strip references / bibliography section
            pages = self._strip_references(pages)
            if not pages:
                raise ValueError("Could not extract any text from the paper PDF.")

            # 3. Chunk
            chunks = self._chunk_pages(pages)
            if not chunks:
                raise ValueError("Chunking produced zero chunks.")
            print(f"📦 Created {len(chunks)} chunks from {len(pages)} pages")

            # 4. Embed all chunks
            texts = [c["text"] for c in chunks]
            embeddings = self._embed_texts(texts)
            print(f"✅ Embedded {len(embeddings)} chunks (dim={embeddings.shape[1]})")

            # 5. Store in pgvector
            db = get_db_session()
            try:
                rows = []
                for idx, (chunk, emb) in enumerate(zip(chunks, embeddings)):
                    rows.append(QAChunkEmbedding(
                        paper_key=paper_key,
                        chunk_index=idx,
                        chunk_text=str(chunk["text"]),
                        page=int(chunk["page"]),
                        embedding=emb.tolist(),
                    ))
                db.bulk_save_objects(rows)
                db.commit()
                print(f"✅ Stored {len(rows)} chunk embeddings in pgvector")
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

    def _resolve_pdf_url(
        self,
        arxiv_id: Optional[str],
        pdf_url: Optional[str],
    ) -> str:
        """Turn arxiv_id / pdf_url into a downloadable URL or local path."""
        resolved = pdf_url
        if resolved:
            resolved = str(resolved)
            if resolved.startswith("/api/temp-pdf/"):
                fname = os.path.basename(resolved)
                db = get_db_session()
                try:
                    cached = db.query(PdfCache).filter_by(filename=fname).first()
                    if cached:
                        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                        tmp.write(cached.pdf_data)
                        tmp.close()
                        return tmp.name
                    raise ValueError(f"Uploaded PDF not found: {fname}")
                finally:
                    db.close()
            return resolved

        if arxiv_id:
            clean_id = re.sub(r"v\d+$", "", arxiv_id.split("/")[-1].replace(".pdf", ""))
            search = arxiv.Search(id_list=[clean_id])
            results = list(search.results())
            if not results:
                raise ValueError(f"No paper found for arXiv ID {clean_id}")
            url = str(results[0].pdf_url)
            if url.startswith("http://arxiv.org"):
                url = url.replace("http://", "https://", 1)
            return url

        raise ValueError("No PDF URL or ArXiv ID provided.")

    # ══════════════════════════════════════════════════════════════════
    # SEMANTIC RETRIEVAL  —  pgvector cosine similarity
    # ══════════════════════════════════════════════════════════════════
    def _retrieve(
        self,
        question: str,
        paper_key: str,
        top_k: int = TOP_K,
    ) -> List[Dict[str, object]]:
        """Retrieve the top-k most semantically similar chunks from pgvector."""
        query_vec = self._embed_query(question)

        db = get_db_session()
        try:
            # pgvector cosine distance: <=>  (lower = more similar)
            results = (
                db.query(
                    QAChunkEmbedding.chunk_text,
                    QAChunkEmbedding.page,
                    QAChunkEmbedding.embedding.cosine_distance(query_vec.tolist()).label("distance"),
                )
                .filter(QAChunkEmbedding.paper_key == paper_key)
                .order_by("distance")
                .limit(top_k)
                .all()
            )
            return [
                {"text": r.chunk_text, "page": r.page, "score": 1.0 - r.distance}
                for r in results
            ]
        finally:
            db.close()

    # ══════════════════════════════════════════════════════════════════
    # PDF DOWNLOAD & CHUNKING
    # ══════════════════════════════════════════════════════════════════
    def _download_and_extract_pages(self, url: str) -> List[Dict[str, object]]:
        """Download PDF and return list of {page: int, text: str}."""
        if os.path.isabs(url) and os.path.exists(url):
            with open(url, "rb") as f:
                pdf_bytes = f.read()
        else:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            pdf_bytes = resp.content

        pages: List[Dict[str, object]] = []
        with fitz.open(stream=io.BytesIO(pdf_bytes), filetype="pdf") as doc:
            for i, page in enumerate(doc):
                text = page.get_text("text")
                text = self._clean(text)
                if text.strip():
                    pages.append({"page": i + 1, "text": text})
        return pages

    @staticmethod
    def _clean(text: str) -> str:
        text = text.replace("\x00", "")  # strip NUL bytes from PDF extraction
        text = re.sub(r"\r", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
        return text.strip()

    @staticmethod
    def _strip_references(pages: List[Dict[str, object]]) -> List[Dict[str, object]]:
        """Remove the References / Bibliography section from extracted pages.

        Scans from the last page backwards for the section heading and
        truncates everything from that heading onward.  Returns a new
        list of pages with reference content removed.
        """
        # Pattern matches common reference-section headings at the start of a line
        ref_heading = re.compile(
            r"^\s*(?:References|Bibliography|Works\s+Cited|Literature\s+Cited|REFERENCES|BIBLIOGRAPHY)\s*$",
            re.MULTILINE,
        )

        # Find the first occurrence scanning from the end
        cut_page: int | None = None
        cut_pos: int | None = None
        for i in range(len(pages) - 1, -1, -1):
            text = str(pages[i]["text"])
            m = ref_heading.search(text)
            if m:
                cut_page = i
                cut_pos = m.start()
                break

        if cut_page is None:
            return pages  # no references section found

        # Build a trimmed copy
        result: List[Dict[str, object]] = []
        for i, page_info in enumerate(pages):
            if i < cut_page:
                result.append(page_info)
            elif i == cut_page:
                trimmed = str(page_info["text"])[:cut_pos].strip()
                if trimmed:
                    result.append({"text": trimmed, "page": page_info["page"]})
                # Skip all subsequent pages (they are part of references)
                break
        return result

    @staticmethod
    def _chunk_pages(pages: List[Dict[str, object]]) -> List[Dict[str, object]]:
        """Split page texts into overlapping chunks, preserving page numbers."""
        chunks: List[Dict[str, object]] = []
        for page_info in pages:
            page_text = str(page_info["text"])
            page_num = int(page_info["page"])
            if not page_text.strip():
                continue
            start = 0
            while start < len(page_text):
                end = start + CHUNK_SIZE
                if end < len(page_text):
                    # Try to break at a natural boundary
                    for sep in ["\n\n", "\n", ". ", " "]:
                        pos = page_text.rfind(sep, start + CHUNK_SIZE // 2, end + 100)
                        if pos != -1:
                            end = pos + len(sep)
                            break
                chunk = page_text[start:end].strip()
                if len(chunk) > 50:  # drop tiny leftover chunks
                    chunks.append({"text": chunk, "page": page_num})
                start = end - CHUNK_OVERLAP
        return chunks

    # ══════════════════════════════════════════════════════════════════
    # PROMPT CONSTRUCTION
    # ══════════════════════════════════════════════════════════════════
    @staticmethod
    def _build_messages(
        question: str,
        context: str,
        title: Optional[str],
        chat_history: Optional[List[Dict[str, str]]],
        mode: str = "concise",
    ) -> List[Dict[str, str]]:
        paper_ref = f' "{title}"' if title else ""

        # Pick the system prompt based on mode
        if mode in SYSTEM_PROMPTS:
            system_prompt = SYSTEM_PROMPTS[mode]
        else:
            system_prompt = SYSTEM_PROMPTS["concise"]

        # Append paper reference
        system_prompt = (
            f"{system_prompt}\n\nYou are answering about the paper{paper_ref}."
        )

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]

        if chat_history:
            for turn in chat_history[-6:]:
                role = turn.get("role", "user")
                content = turn.get("content", "")
                # Strip stale citation brackets from assistant history so they
                # don't conflict with the fresh chunk numbers in the new context
                if role == "assistant":
                    content = re.sub(r"\s*\[\s*[\w\d\-,\s]+\]\s*", " ", content)
                    content = re.sub(r"\s+", " ", content).strip()
                messages.append({"role": role, "content": content})

        user_content = (
            f"Relevant excerpts from the paper:\n\n{context}\n\n"
            f"Question: {question}"
        )
        messages.append({"role": "user", "content": user_content})
        return messages

    # ══════════════════════════════════════════════════════════════════
    # LLM CALL  —  Groq API
    # ══════════════════════════════════════════════════════════════════
    def _call_llm(self, messages: List[Dict[str, str]]) -> Dict[str, object]:
        for attempt in range(MAX_RETRIES):
            self._limiter.wait_if_needed()
            try:
                resp = requests.post(
                    self.endpoint,
                    json={
                        "model": self.model,
                        "messages": messages,
                        "max_tokens": MAX_ANSWER_TOKENS,
                        "temperature": 0.1,   # low temp for factual RAG answers
                        "top_p": 0.9,
                    },
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    timeout=60,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    choice = data["choices"][0]
                    answer = choice["message"]["content"].strip()

                    # If the LLM ran out of tokens, trim to the last
                    # complete sentence so we never return a half-sentence.
                    if choice.get("finish_reason") == "length" and answer:
                        if answer[-1] not in ".?!":
                            last_end = max(
                                answer.rfind(". "),
                                answer.rfind(".\n"),
                                answer.rfind("? "),
                                answer.rfind("! "),
                            )
                            if last_end != -1:
                                answer = answer[: last_end + 1]

                    return {"success": True, "answer": answer}

                if resp.status_code == 429:
                    time.sleep(BURST_DELAY * (2 ** attempt))
                    continue
                if resp.status_code in {500, 502, 503, 504}:
                    time.sleep(2.0 * (attempt + 1))
                    continue

                return {
                    "success": False,
                    "answer": f"API error {resp.status_code}: {resp.text[:200]}",
                }
            except requests.exceptions.Timeout:
                if attempt == MAX_RETRIES - 1:
                    return {"success": False, "answer": "Request timed out."}
                time.sleep(3.0 * (attempt + 1))
            except Exception as exc:
                return {"success": False, "answer": f"Error: {exc}"}

        return {"success": False, "answer": "Maximum retries exceeded."}
