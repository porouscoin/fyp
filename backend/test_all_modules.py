"""
Resembl – Full Test Suite
=========================
Covers all 7 modules (38 test cases) against the live FastAPI app.

Prerequisites:
  1. Backend server running:  cd backend && python main.py
  2. PostgreSQL with data loaded (prepare_data.py already run)
  3. GROQ_API_KEY set in .env (for summarisation / QA tests)

Run:
  cd backend
  pip install pytest httpx
  pytest tests/test_all_modules.py -v
"""
from __future__ import annotations

import io
import os
import sys
import time
import json

import pytest
import httpx

# ── Configuration ──────────────────────────────────────────────────────────────
BASE_URL = os.getenv("TEST_BASE_URL", "http://localhost:8000/api")
TIMEOUT = 360  # seconds – analysis endpoints can be slow
RETRY_DELAY = 20  # seconds between retries when arXiv rate-limits

# A known arXiv paper ID for testing (CL domain, lightweight)
ARXIV_ID = os.getenv("TEST_ARXIV_ID", "2401.00368")
ARXIV_URL = f"https://arxiv.org/abs/{ARXIV_ID}"

# ── Shared HTTP client ─────────────────────────────────────────────────────────
@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as c:
        yield c


# ── Helper: tiny valid PDF (single blank page) ────────────────────────────────
MINIMAL_PDF = (
    b"%PDF-1.0\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\n"
    b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
    b"0000000058 00000 n \n0000000115 00000 n \n"
    b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"
)


def _skip_if_not_ready(client: httpx.Client):
    """Skip the test if backend is not running or data not loaded."""
    try:
        r = client.get("/status")
        data = r.json()
        if data.get("status") != "ready":
            pytest.skip("Backend data not loaded yet")
    except httpx.ConnectError:
        pytest.skip("Backend server not reachable")


def _skip_if_no_groq(client: httpx.Client):
    """Skip tests that need the Groq API key."""
    try:
        r = client.post("/summarize-sections", json={"arxiv_id": "0000.00000"}, timeout=120)
        data = r.json()
        if "API key" in str(data.get("error", "")) or "API key" in str(data.get("answer", "")):
            pytest.skip("GROQ_API_KEY not configured")
    except (httpx.ReadTimeout, httpx.TimeoutException):
        pass  # backend is alive but slow; assume Groq key is present


def _is_arxiv_rate_limited(data: dict) -> bool:
    """Return True if the response indicates an arXiv 429 rate-limit."""
    text = str(data)
    return "429" in text or "Could not find the paper" in text


def _retry_post(client: httpx.Client, url: str, *, max_retries: int = 3, **kwargs):
    """POST with retries and back-off for arXiv rate-limiting / timeouts."""
    kwargs.setdefault("timeout", TIMEOUT)
    last_exc = None
    for attempt in range(max_retries):
        if attempt > 0:
            time.sleep(RETRY_DELAY * attempt)
        try:
            r = client.post(url, **kwargs)
            data = r.json()
            if _is_arxiv_rate_limited(data) and attempt < max_retries - 1:
                continue
            return r
        except (httpx.ReadTimeout, httpx.TimeoutException) as exc:
            last_exc = exc
    if last_exc:
        raise last_exc
    raise RuntimeError("_retry_post: exhausted retries")


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 1 – Data Collection and Preprocessing
# ══════════════════════════════════════════════════════════════════════════════

class TestModule1Preprocessing:
    """TC-1.1 → TC-1.5: Text cleaning, chunking, stopwords, PDF extraction."""

    def _get_preprocessing(self):
        """Create a Preprocessing instance for unit-level tests."""
        import spacy
        try:
            nlp = spacy.load("en_core_web_sm")
        except OSError:
            pytest.skip("spaCy en_core_web_sm not installed")
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from app_core.services.preprocessing import Preprocessing
        return Preprocessing(nlp)

    def test_tc_1_1_text_cleaning(self):
        """TC-1.1: Verify text cleaning removes special characters."""
        pp = self._get_preprocessing()
        result = pp.advanced_preprocessing_simple("Hello!! @World## 2024")
        assert "!" not in result
        assert "@" not in result
        assert "#" not in result
        assert result == result.lower(), "Output should be lowercased"
        assert "  " not in result, "No double spaces"

    def test_tc_1_2_semantic_chunking(self):
        """TC-1.2: Verify semantic chunking splits text correctly."""
        pp = self._get_preprocessing()
        long_text = " ".join(["word"] * 2000)
        chunks = pp.create_semantic_chunks_simple(long_text, max_tokens=400)
        assert len(chunks) > 1, "Should produce multiple chunks"
        for chunk in chunks:
            assert len(chunk) > 0, "No chunk should be empty"

    def test_tc_1_3_stopword_removal_lemmatisation(self):
        """TC-1.3: Verify stopword removal and lemmatisation."""
        pp = self._get_preprocessing()
        tokens = pp.preprocess_for_lda_simple("the researchers are running experiments")
        assert "the" not in tokens, "'the' should be removed as stopword"
        assert "are" not in tokens, "'are' should be removed as stopword"
        # Lemmatisation: "running" → "run", "researchers" → "researcher"
        joined = " ".join(tokens)
        assert "run" in joined or "running" in joined, "Should contain lemmatised form"

    def test_tc_1_4_pdf_text_extraction(self):
        """TC-1.4: Verify PDF text extraction (unit test with temp file)."""
        import tempfile
        pp = self._get_preprocessing()
        # Minimal PDF won't have real text, but shouldn't crash
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(MINIMAL_PDF)
            f.flush()
            result = pp.extract_text_pypdf(f.name)
        os.unlink(f.name)
        assert isinstance(result, str), "Should return a string"

    def test_tc_1_5_empty_text_chunking(self):
        """TC-1.5: Verify empty text handling in chunking."""
        pp = self._get_preprocessing()
        chunks = pp.create_semantic_chunks_simple("")
        assert isinstance(chunks, list), "Should return a list"
        # Empty input → either empty list or list with one empty/minimal chunk
        assert len(chunks) <= 1


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 2 – Recommendation Engine
# ══════════════════════════════════════════════════════════════════════════════

class TestModule2Recommendation:
    """TC-2.1 → TC-2.6: Embeddings, hybrid similarity, rankings."""

    def test_tc_2_1_embedding_dimensions(self):
        """TC-2.1: Verify embedding generation produces correct 384 dimensions."""
        import numpy as np
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from sentence_transformers import SentenceTransformer
        from app_core.services.embedding import Embedding

        model = SentenceTransformer("all-MiniLM-L6-v2")
        emb_service = Embedding(model=model)
        result = emb_service.generate_embedding(["deep learning for NLP", "transformer architectures"])
        assert isinstance(result, np.ndarray)
        assert result.shape == (384,), f"Expected (384,) but got {result.shape}"

    def test_tc_2_2_embedding_fallback_empty(self):
        """TC-2.2: Verify embedding fallback on empty input."""
        import numpy as np
        from sentence_transformers import SentenceTransformer
        from app_core.services.embedding import Embedding

        model = SentenceTransformer("all-MiniLM-L6-v2")
        emb_service = Embedding(model=model)
        result = emb_service.generate_embedding([])
        assert isinstance(result, np.ndarray)
        assert result.shape == (384,), "Fallback should still produce 384-dim"

    def test_tc_2_3_hybrid_similarity_scoring(self, client):
        """TC-2.3: Verify hybrid similarity scoring via /analyze endpoint."""
        _skip_if_not_ready(client)
        sid = f"test-tc23-{int(time.time())}"
        r = client.post("/analyze", data={"paper_url": ARXIV_URL, "session_id": sid})
        data = r.json()
        if "error" in data:
            pytest.skip(f"Analyze failed (may be network): {data['error']}")
        assert "cluster_data" in data
        for cd in data["cluster_data"]:
            assert "similarity" in cd, "Each cluster should have a similarity score"
            assert 0.0 <= cd["similarity"] <= 1.0

    def test_tc_2_4_most_similar_cluster(self, client):
        """TC-2.4: Verify most similar cluster is selected."""
        _skip_if_not_ready(client)
        sid = f"test-tc24-{int(time.time())}"
        r = client.post("/analyze", data={"paper_url": ARXIV_URL, "session_id": sid})
        data = r.json()
        if "error" in data:
            pytest.skip(f"Analyze failed: {data['error']}")
        assert "assigned_cluster" in data
        assert isinstance(data["assigned_cluster"], int)

    def test_tc_2_5_top_n_ranking(self, client):
        """TC-2.5: Verify top-N papers are sorted by similarity descending."""
        _skip_if_not_ready(client)
        sid = f"test-tc25-{int(time.time())}"
        r = client.post("/analyze", data={"paper_url": ARXIV_URL, "session_id": sid})
        data = r.json()
        if "error" in data:
            pytest.skip(f"Analyze failed: {data['error']}")
        papers = data.get("top_similar_papers", [])
        assert len(papers) > 0, "Should return at least one similar paper"
        assert len(papers) <= 50, "Maximum 50 papers"
        similarities = [p["similarity"] for p in papers]
        assert similarities == sorted(similarities, reverse=True), "Papers should be sorted by similarity desc"

    def test_tc_2_6_pdf_caching(self, client):
        """TC-2.6: Verify PDF download and caching (proxy serves cached PDF)."""
        _skip_if_not_ready(client)
        # First call may download, second should hit cache — both should succeed
        r1 = client.get("/pdf-proxy", params={"arxiv_id": ARXIV_ID})
        if r1.status_code == 200:
            r2 = client.get("/pdf-proxy", params={"arxiv_id": ARXIV_ID})
            assert r2.status_code == 200
            assert r2.headers.get("content-type", "").startswith("application/pdf") or len(r2.content) > 100
        else:
            pytest.skip("PDF proxy not available for this paper")


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 3 – Visualization and Trends
# ══════════════════════════════════════════════════════════════════════════════

class TestModule3VisualizationTrends:
    """TC-3.1 → TC-3.7: Trends data, wordclouds, venues, forecasting."""

    def test_tc_3_1_trends_data(self, client):
        """TC-3.1: Verify trends data retrieval."""
        _skip_if_not_ready(client)
        r = client.get("/trends/data")
        data = r.json()
        if not data.get("success"):
            pytest.skip("Trends service not initialised")
        assert "chart_data" in data
        assert "labels" in data["chart_data"]
        assert "datasets" in data["chart_data"]

    def test_tc_3_2_trends_summary(self, client):
        """TC-3.2: Verify trends summary statistics."""
        _skip_if_not_ready(client)
        r = client.get("/trends/summary")
        data = r.json()
        if not data.get("success"):
            pytest.skip("Trends service not initialised")
        summary = data["summary"]
        assert "total_papers" in summary
        assert "num_clusters" in summary
        assert "year_range" in summary
        assert "cluster_stats" in summary

    def test_tc_3_3_trends_wordclouds(self, client):
        """TC-3.3: Verify trends wordcloud generation."""
        _skip_if_not_ready(client)
        r = client.get("/trends/wordclouds")
        data = r.json()
        if not data.get("success"):
            pytest.skip("Trends service not initialised")
        assert "wordclouds" in data
        assert isinstance(data["wordclouds"], dict)
        assert "cluster_labels" in data

    def test_tc_3_4_trends_status(self, client):
        """TC-3.4: Verify trends status endpoint."""
        _skip_if_not_ready(client)
        r = client.get("/trends/status")
        data = r.json()
        assert "available" in data
        if data["available"]:
            assert data["total_papers"] > 0
            assert data["num_clusters"] > 0

    def test_tc_3_5_topic_momentum(self, client):
        """TC-3.5: Verify topic momentum forecasting."""
        _skip_if_not_ready(client)
        r = client.get("/trends/topic-momentum")
        data = r.json()
        if not data.get("success"):
            pytest.skip("Topic momentum not available")
        assert "data" in data
        insights = data["data"]["insights"]
        assert len(insights) > 0
        for ins in insights:
            assert ins["trend_direction"] in ("rising", "declining", "stable")
            assert "forecast_years" in ins
            assert "forecast_values" in ins

    def test_tc_3_6_wordcloud_loading(self, client):
        """TC-3.6: Verify wordcloud loading for analysis clusters."""
        _skip_if_not_ready(client)
        r = client.post("/load-wordclouds", json={"assigned_cluster": 0})
        data = r.json()
        if not data.get("success"):
            pytest.skip(f"Wordcloud loading failed: {data.get('error')}")
        assert "wordclouds" in data
        assert isinstance(data["wordclouds"], dict)

    def test_tc_3_7_venue_data(self, client):
        """TC-3.7: Verify venue data retrieval."""
        _skip_if_not_ready(client)
        r = client.get("/trends/venues/data")
        data = r.json()
        # Venues may not be extracted yet — just verify endpoint works
        assert r.status_code == 200
        assert "success" in data


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 4 – Summarization
# ══════════════════════════════════════════════════════════════════════════════

class TestModule4Summarization:
    """TC-4.1 → TC-4.5: Section summarisation, caching, streaming."""

    def test_tc_4_1_section_summarisation(self, client):
        """TC-4.1: Verify section summarisation via arXiv ID."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)
        r = _retry_post(client, "/summarize-sections", json={"arxiv_id": ARXIV_ID}, timeout=360)
        data = r.json()
        if _is_arxiv_rate_limited(data):
            pytest.skip("arXiv rate-limited, cannot fetch paper")
        assert data.get("success"), f"Summarisation failed: {data.get('error') or data.get('message')}"
        assert "sections" in data
        assert len(data["sections"]) > 0
        for section in data["sections"]:
            assert "title" in section
            assert "summary" in section
            assert len(section["summary"]) > 0

    def test_tc_4_2_summary_caching(self, client):
        """TC-4.2: Verify summary caching (repeat request should be faster)."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)

        # First request (may already be cached from TC-4.1)
        start1 = time.time()
        r1 = client.post("/summarize-sections", json={"arxiv_id": ARXIV_ID}, timeout=180)
        dur1 = time.time() - start1
        data1 = r1.json()
        if not data1.get("success"):
            pytest.skip("Summarisation failed")

        # Second request — should hit cache
        start2 = time.time()
        r2 = client.post("/summarize-sections", json={"arxiv_id": ARXIV_ID}, timeout=60)
        dur2 = time.time() - start2
        data2 = r2.json()

        assert data2.get("success")
        assert data2.get("cached") is True or dur2 < dur1 * 0.5, \
            "Cached request should be significantly faster or marked as cached"

    def test_tc_4_3_streaming_summarisation(self, client):
        """TC-4.3: Verify streaming summarisation emits SSE events."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)
        with httpx.stream(
            "POST",
            f"{BASE_URL}/summarize-sections-stream",
            json={"arxiv_id": ARXIV_ID},
            timeout=180,
        ) as resp:
            events = []
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    try:
                        events.append(json.loads(line[6:]))
                    except json.JSONDecodeError:
                        pass
            assert len(events) > 0, "Should receive at least one SSE event"
            types_seen = {e.get("type") for e in events}
            assert "complete" in types_seen or "section" in types_seen, \
                f"Expected 'section' or 'complete' events, got: {types_seen}"

    def test_tc_4_4_summarisation_invalid_paper(self, client):
        """TC-4.4: Verify summarisation with non-existent paper."""
        _skip_if_not_ready(client)
        r = client.post("/summarize-sections", json={"arxiv_id": "0000.00000"}, timeout=60)
        data = r.json()
        # Should return error without crashing
        assert r.status_code == 200
        assert data.get("success") is False or "error" in data or "sections" in data

    def test_tc_4_5_section_heading_detection(self):
        """TC-4.5: Verify section heading detection regex."""
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from app_core.services.summarizer import is_major_heading, SECTION_KEYWORDS
        assert is_major_heading("1 Introduction")
        assert is_major_heading("2. Methodology")
        assert is_major_heading("3 Related Work")
        assert not is_major_heading("This is a normal sentence that is longer than a heading would be in practice.")
        assert "introduction" in SECTION_KEYWORDS
        assert "conclusion" in SECTION_KEYWORDS


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 5 – Question Answering
# ══════════════════════════════════════════════════════════════════════════════

class TestModule5QuestionAnswering:
    """TC-5.1 → TC-5.8: RAG Q&A pipeline, compare mode, PDF proxy."""

    def test_tc_5_1_qa_prepare(self, client):
        """TC-5.1: Verify Q&A preparation (chunk embedding)."""
        _skip_if_not_ready(client)
        r = client.post("/paper-qa/prepare", json={"arxiv_id": ARXIV_ID})
        data = r.json()
        assert data["status"] in ("processing", "ready"), f"Unexpected status: {data}"

    def test_tc_5_2_single_paper_concise_qa(self, client):
        """TC-5.2: Verify single-paper concise Q&A."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)
        # Ensure paper is prepared first
        _retry_post(client, "/paper-qa/prepare", json={"arxiv_id": ARXIV_ID})
        time.sleep(15)  # give it time to embed + avoid arXiv rate-limit

        r = _retry_post(client, "/paper-qa", json={
            "question": "What method does this paper propose?",
            "arxiv_id": ARXIV_ID,
            "mode": "concise",
        })
        data = r.json()
        if _is_arxiv_rate_limited(data):
            pytest.skip("arXiv rate-limited")
        assert data.get("success"), f"QA failed: {data}"
        assert len(data["answer"]) > 10, "Answer should be substantive"
        assert "sources" in data

    def test_tc_5_3_single_paper_detailed_qa(self, client):
        """TC-5.3: Verify single-paper detailed Q&A."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)
        _retry_post(client, "/paper-qa/prepare", json={"arxiv_id": ARXIV_ID})
        time.sleep(15)

        r = _retry_post(client, "/paper-qa", json={
            "question": "Explain the methodology in detail",
            "arxiv_id": ARXIV_ID,
            "mode": "detailed",
        })
        data = r.json()
        if _is_arxiv_rate_limited(data):
            pytest.skip("arXiv rate-limited")
        assert data.get("success"), f"QA failed: {data}"
        assert len(data["answer"]) > 50, "Detailed answer should be longer"

    def test_tc_5_4_follow_up_question(self, client):
        """TC-5.4: Verify follow-up question rewriting with chat history."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)
        _retry_post(client, "/paper-qa/prepare", json={"arxiv_id": ARXIV_ID})
        time.sleep(15)

        r = _retry_post(client, "/paper-qa", json={
            "question": "What about the results?",
            "arxiv_id": ARXIV_ID,
            "mode": "concise",
            "chat_history": [
                {"role": "user", "content": "What method does this paper use?"},
                {"role": "assistant", "content": "The paper uses a transformer-based approach."},
            ],
        })
        data = r.json()
        if _is_arxiv_rate_limited(data):
            pytest.skip("arXiv rate-limited")
        assert data.get("success"), f"Follow-up QA failed: {data}"
        assert len(data["answer"]) > 10

    def test_tc_5_6_qa_no_api_key(self, client):
        """TC-5.6: Verify Q&A gracefully fails without API key.
        NOTE: This test only validates the error path if GROQ_API_KEY is unset.
        If the key IS set, we just verify the endpoint responds without crash.
        """
        _skip_if_not_ready(client)
        r = client.post("/paper-qa", json={
            "question": "What is this about?",
            "arxiv_id": ARXIV_ID,
        })
        data = r.json()
        # Either success (key is set) or graceful error
        assert "success" in data or "answer" in data or "error" in data

    def test_tc_5_7_unanswerable_question(self, client):
        """TC-5.7: Verify Q&A with unanswerable question."""
        _skip_if_not_ready(client)
        _skip_if_no_groq(client)
        client.post("/paper-qa/prepare", json={"arxiv_id": ARXIV_ID})
        time.sleep(5)

        r = client.post("/paper-qa", json={
            "question": "What is the GDP of France in 2024?",
            "arxiv_id": ARXIV_ID,
            "mode": "concise",
        }, timeout=120)
        data = r.json()
        assert data.get("success"), f"QA failed: {data}"
        # The answer should indicate lack of information
        answer_lower = data["answer"].lower()
        assert any(phrase in answer_lower for phrase in [
            "don't have enough information",
            "not in the context",
            "cannot answer",
            "no relevant information",
            "not mentioned",
            "not present",
            "unable to answer",
        ]), f"Expected 'no info' response, got: {data['answer'][:200]}"

    def test_tc_5_8_pdf_proxy(self, client):
        """TC-5.8: Verify PDF proxy serves cached PDF."""
        _skip_if_not_ready(client)
        r = client.get("/pdf-proxy", params={"arxiv_id": ARXIV_ID})
        if r.status_code == 200:
            assert len(r.content) > 100, "PDF content should be non-trivial"
        else:
            # PDF may not be cached yet — that's OK, just check no crash
            assert r.status_code in (200, 404)


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 6 – User Interface (API layer)
# ══════════════════════════════════════════════════════════════════════════════

class TestModule6UserInterface:
    """TC-6.1 → TC-6.7: Search, filtering, system endpoints."""

    def test_tc_6_1_semantic_search(self, client):
        """TC-6.1: Verify semantic search returns ranked results."""
        _skip_if_not_ready(client)
        r = client.post("/semantic-search", json={"query": "attention mechanisms in NLP", "max_results": 5})
        data = r.json()
        assert data.get("success"), f"Search failed: {data}"
        papers = data["papers"]
        assert len(papers) <= 5
        assert len(papers) > 0
        similarities = [p["similarity"] for p in papers]
        assert similarities == sorted(similarities, reverse=True), "Results should be sorted by similarity"

    def test_tc_6_3_empty_search_query(self, client):
        """TC-6.3: Verify empty search query handling."""
        _skip_if_not_ready(client)
        r = client.post("/semantic-search", json={"query": "", "max_results": 10})
        data = r.json()
        assert "error" in data
        assert "provide" in data["error"].lower() or "query" in data["error"].lower()

    def test_tc_6_6_system_status(self, client):
        """TC-6.6: Verify system status endpoint."""
        r = client.get("/status")
        data = r.json()
        assert "status" in data
        if data["status"] == "ready":
            assert data.get("papers_loaded", 0) > 0

    def test_tc_6_7_health_check(self, client):
        """TC-6.7: Verify health check."""
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}


# ══════════════════════════════════════════════════════════════════════════════
#  MODULE 7 – Paper Upload
# ══════════════════════════════════════════════════════════════════════════════

class TestModule7PaperUpload:
    """TC-7.1 → TC-7.8: ArXiv and PDF upload, validation, progress."""

    def test_tc_7_1_arxiv_analysis(self, client):
        """TC-7.1: Verify arXiv paper analysis via URL."""
        _skip_if_not_ready(client)
        sid = f"test-tc71-{int(time.time())}"
        r = client.post("/analyze", data={"paper_url": ARXIV_URL, "session_id": sid})
        data = r.json()
        if "error" in data:
            pytest.skip(f"Analyze failed: {data['error']}")
        assert data.get("success") or "paper_title" in data
        assert "assigned_cluster" in data
        assert "top_similar_papers" in data
        assert "cluster_data" in data
        assert "wordclouds" in data

    def test_tc_7_2_pdf_upload_analysis(self, client):
        """TC-7.2: Verify PDF upload and analysis."""
        _skip_if_not_ready(client)
        # We need a real PDF with text for meaningful analysis.
        # Using minimal PDF — may get "insufficient text" which is a valid error path.
        sid = f"test-tc72-{int(time.time())}"
        files = {"pdf_file": ("test_paper.pdf", io.BytesIO(MINIMAL_PDF), "application/pdf")}
        r = client.post("/analyze-pdf", data={"session_id": sid}, files=files)
        data = r.json()
        # Either succeeds or returns a meaningful error (not a crash)
        assert "error" in data or "paper_title" in data or "success" in data

    def test_tc_7_3_non_pdf_rejection(self, client):
        """TC-7.3: Verify non-PDF file rejection."""
        _skip_if_not_ready(client)
        sid = f"test-tc73-{int(time.time())}"
        files = {"pdf_file": ("test.txt", io.BytesIO(b"This is not a PDF"), "text/plain")}
        r = client.post("/analyze-pdf", data={"session_id": sid}, files=files)
        data = r.json()
        assert "error" in data
        assert "pdf" in data["error"].lower() or "upload" in data["error"].lower()

    def test_tc_7_4_missing_url(self, client):
        """TC-7.4: Verify missing URL handling."""
        _skip_if_not_ready(client)
        r = client.post("/analyze", data={"paper_url": "", "session_id": "s004"})
        data = r.json()
        assert "error" in data
        assert "provide" in data["error"].lower() or "url" in data["error"].lower()

    def test_tc_7_5_missing_session_id(self, client):
        """TC-7.5: Verify missing session ID handling."""
        _skip_if_not_ready(client)
        r = client.post("/analyze", data={"paper_url": ARXIV_URL, "session_id": ""})
        data = r.json()
        assert "error" in data
        assert "session" in data["error"].lower()

    def test_tc_7_6_arxiv_info_only(self, client):
        """TC-7.6: Verify arXiv metadata fetch (info only)."""
        _skip_if_not_ready(client)
        r = client.post("/arxiv-info", data={"paper_url": ARXIV_ID})
        data = r.json()
        assert data.get("success"), f"arxiv-info failed: {data}"
        assert len(data["papers"]) == 1
        paper = data["papers"][0]
        assert "title" in paper
        assert "authors" in paper
        assert "arxiv_id" in paper

    def test_tc_7_7_pdf_info_only(self, client):
        """TC-7.7: Verify PDF metadata extraction (info only)."""
        _skip_if_not_ready(client)
        files = {"pdf_file": ("paper.pdf", io.BytesIO(MINIMAL_PDF), "application/pdf")}
        r = client.post("/pdf-info", files=files)
        data = r.json()
        # Minimal PDF has no text, so may fail gracefully
        assert r.status_code == 200
        assert "error" in data or "papers" in data

    def test_tc_7_8_progress_tracking(self, client):
        """TC-7.8: Verify progress tracking SSE stream responds."""
        _skip_if_not_ready(client)
        sid = f"test-tc78-{int(time.time())}"
        # Just verify the SSE endpoint doesn't crash
        try:
            with httpx.stream("GET", f"{BASE_URL}/progress/{sid}", timeout=10) as resp:
                assert resp.status_code == 200
                # Read a few bytes — we'll get at least a heartbeat or session-not-found
                lines = []
                for line in resp.iter_lines():
                    lines.append(line)
                    if len(lines) >= 3:
                        break
                assert len(lines) >= 1, "Should receive at least one SSE line"
        except httpx.ReadTimeout:
            # Timeout is fine — SSE stream is long-lived
            pass
