"""RAG-based Question Answering for research papers using Groq API."""
from __future__ import annotations

import io
import os
import re
import time
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import arxiv
import fitz  # PyMuPDF
import requests


# ── Rate-limit / chunking constants ──────────────────────────────────
REQUESTS_PER_MINUTE = 30
TOKENS_PER_MINUTE = 14_000
MAX_ANSWER_TOKENS = 1024
SAFE_DELAY = 2.5
BURST_DELAY = 4.0
MAX_RETRIES = 5
CHUNK_SIZE = 1500          # characters per chunk
CHUNK_OVERLAP = 200        # overlap between adjacent chunks
TOP_K_CHUNKS = 5           # chunks to include as context
CACHE_TTL_HOURS = 6


class _RateLimiter:
    """Simple sliding-window rate limiter."""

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


class PaperQA:
    """Download a paper, chunk it, and answer questions with RAG."""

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
        # paper_key -> (timestamp, chunks)
        self._chunk_cache: Dict[str, Tuple[datetime, List[str]]] = {}
        self._cache_lock = threading.Lock()

    # ── public API ────────────────────────────────────────────────────
    def ask(
        self,
        question: str,
        arxiv_id: Optional[str] = None,
        pdf_url: Optional[str] = None,
        title: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, object]:
        """Answer *question* about a paper identified by arxiv_id or pdf_url."""
        if not self.api_key:
            return {"success": False, "answer": "Groq API key is not configured."}

        paper_key = arxiv_id or pdf_url
        if not paper_key:
            return {"success": False, "answer": "An ArXiv ID or PDF URL is required."}

        try:
            chunks = self._get_chunks(arxiv_id, pdf_url, title)
        except Exception as exc:
            return {"success": False, "answer": f"Failed to load paper: {exc}"}

        if not chunks:
            return {"success": False, "answer": "Could not extract text from the paper."}

        # Retrieve most relevant chunks
        relevant = self._retrieve(question, chunks)
        context = "\n\n---\n\n".join(relevant)

        # Build messages
        messages = self._build_messages(question, context, title, chat_history)

        # Call Groq
        return self._call_llm(messages)

    # ── chunking & caching ────────────────────────────────────────────
    def _get_chunks(
        self,
        arxiv_id: Optional[str],
        pdf_url: Optional[str],
        title: Optional[str],
    ) -> List[str]:
        key = arxiv_id or pdf_url or ""
        with self._cache_lock:
            cached = self._chunk_cache.get(key)
            if cached:
                ts, chunks = cached
                if datetime.now() - ts < timedelta(hours=CACHE_TTL_HOURS):
                    return chunks

        # Resolve PDF URL if only arxiv_id provided
        resolved_url = pdf_url
        if resolved_url:
            resolved_url = str(resolved_url)
            # Handle relative /api/temp-pdf/... paths from uploaded PDFs
            if resolved_url.startswith("/api/temp-pdf/"):
                fname = os.path.basename(resolved_url)
                local_path = os.path.abspath(os.path.join("temp_uploads", fname))
                if os.path.exists(local_path):
                    resolved_url = local_path
                else:
                    raise ValueError(f"Uploaded PDF not found: {fname}")
        if not resolved_url:
            clean_id = re.sub(r"v\d+$", "", (arxiv_id or "").split("/")[-1].replace(".pdf", ""))
            search = arxiv.Search(id_list=[clean_id])
            results = list(search.results())
            if not results:
                raise ValueError(f"No paper found for ID {clean_id}")
            resolved_url = str(results[0].pdf_url)
            if resolved_url.startswith("http://arxiv.org"):
                resolved_url = resolved_url.replace("http://", "https://", 1)

        text = self._download_and_extract(str(resolved_url))
        text = self._clean(text)
        chunks = self._chunk_text(text)

        with self._cache_lock:
            self._chunk_cache[key] = (datetime.now(), chunks)

        return chunks

    def _download_and_extract(self, url: str) -> str:
        if os.path.isabs(url) and os.path.exists(url):
            with open(url, "rb") as f:
                pdf_bytes = f.read()
        else:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            pdf_bytes = resp.content

        with fitz.open(stream=io.BytesIO(pdf_bytes), filetype="pdf") as doc:
            pages = [page.get_text("text") for page in doc]
        return "\n".join(pages)

    @staticmethod
    def _clean(text: str) -> str:
        text = re.sub(r"\r", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
        return text.strip()

    @staticmethod
    def _chunk_text(text: str) -> List[str]:
        """Split *text* into overlapping chunks of ~CHUNK_SIZE characters."""
        chunks: List[str] = []
        start = 0
        while start < len(text):
            end = start + CHUNK_SIZE
            # try to break at paragraph or sentence boundary
            if end < len(text):
                for sep in ["\n\n", "\n", ". ", " "]:
                    pos = text.rfind(sep, start + CHUNK_SIZE // 2, end + 100)
                    if pos != -1:
                        end = pos + len(sep)
                        break
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            start = end - CHUNK_OVERLAP
        return chunks

    # ── simple keyword retrieval ──────────────────────────────────────
    @staticmethod
    def _retrieve(question: str, chunks: List[str], top_k: int = TOP_K_CHUNKS) -> List[str]:
        """Rank chunks by keyword overlap with the question (TF-style)."""
        q_tokens = set(re.findall(r"\w+", question.lower()))
        scored: List[Tuple[float, int, str]] = []
        for idx, chunk in enumerate(chunks):
            c_tokens = re.findall(r"\w+", chunk.lower())
            if not c_tokens:
                continue
            overlap = sum(1 for t in c_tokens if t in q_tokens)
            score = overlap / len(c_tokens)
            scored.append((score, idx, chunk))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [s[2] for s in scored[:top_k]]

    # ── prompt construction ───────────────────────────────────────────
    @staticmethod
    def _build_messages(
        question: str,
        context: str,
        title: Optional[str],
        chat_history: Optional[List[Dict[str, str]]],
    ) -> List[Dict[str, str]]:
        paper_ref = f' "{title}"' if title else ""
        system_prompt = (
            f"You are a research assistant answering questions about the paper{paper_ref}.\n"
            "Use ONLY the provided excerpts to answer. If the excerpts do not contain "
            "enough information, say so honestly.\n"
            "Be concise and precise. Use bullet points or numbered lists when appropriate.\n"
            "Cite specific details from the excerpts when possible."
        )

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]

        # Include prior turns if provided
        if chat_history:
            for turn in chat_history[-6:]:  # keep last 6 turns max
                messages.append({"role": turn.get("role", "user"), "content": turn.get("content", "")})

        user_content = (
            f"Relevant excerpts from the paper:\n\n{context}\n\n"
            f"Question: {question}"
        )
        messages.append({"role": "user", "content": user_content})
        return messages

    # ── LLM call ──────────────────────────────────────────────────────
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
                        "temperature": 0.3,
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
                    answer = data["choices"][0]["message"]["content"].strip()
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
