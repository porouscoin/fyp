"""Routes handling paper analysis flows (FastAPI)."""
from __future__ import annotations

import os
import re
import time
import tempfile

import numpy as np
from fastapi import APIRouter, Request, Form, UploadFile, File

from ..utils.converters import convert_numpy_types
from ..database import get_db_session
from ..models import PdfCache

router = APIRouter(tags=["analysis"])


@router.post("/analyze")
def analyze_paper(
    request: Request,
    paper_url: str = Form(""),
    session_id: str = Form(""),
):
    state = request.app.state.app_state
    df = state.df
    kmeans = state.kmeans
    api_handler = state.api_handler
    recommendation = state.recommendation
    topic_model = state.topic_model
    visualisation = state.visualisation

    try:
        if not paper_url:
            return {"error": "Please provide a paper URL"}
        if not session_id:
            return {"error": "Session ID required"}
        if df is None:
            return {"error": "Data not loaded. Please run prepare_data.py first."}

        state.progress.create_session(session_id)

        clean_arxiv_id = ""
        if paper_url:
            clean_arxiv_id = paper_url.split("/")[-1]
            clean_arxiv_id = clean_arxiv_id.replace(".pdf", "")
            clean_arxiv_id = re.sub(r"v\d+$", "", clean_arxiv_id)

        print(f"🔄 Analyzing paper: {paper_url}")
        start_time = time.time()

        # ── Step 1: Fetch metadata ──────────────────────────────────────────
        state.progress.send(session_id, "fetch", "Looking up the paper on arXiv...", progress=0)
        new_paper = api_handler.fetch_new_paper(paper_url)
        if not new_paper:
            state.progress.send(session_id, "error", "Failed to fetch paper")
            return {"error": "Failed to fetch paper. Please check the URL."}
        state.progress.send(session_id, "fetch", "Paper found!", completed=True, progress=10)
        time.sleep(1)

        # ── Steps 2-4: Download, extract, embed (reported by recommendation) ──
        def progress_cb(step, message, completed, pct):
            state.progress.send(session_id, step, message, completed=completed, progress=pct)

        state.progress.send(session_id, "download", "Downloading the paper...", progress=11)
        new_paper_data = recommendation.process_new_paper(new_paper, progress_cb=progress_cb)
        if not new_paper_data:
            state.progress.send(session_id, "error", "Failed to process paper")
            return {"error": "Failed to process paper."}

        # ── Step 5: Find related papers (cluster + similarity) ─────────────
        state.progress.send(session_id, "similar", "Searching for related papers...", progress=56)
        cluster_similarities, most_similar_cluster = recommendation.analyze_paper_cluster_similarity(new_paper_data, df, kmeans)

        # Rank similar papers within the cluster
        cluster_info = cluster_similarities[most_similar_cluster]
        cluster_papers = cluster_info["papers"]
        similarities = cluster_info["similarities"]

        n_top = min(50, len(similarities))
        top_indices = np.argsort(similarities)[-n_top:][::-1]

        top_papers = []
        for rank, idx in enumerate(top_indices, 1):
            paper = cluster_papers.iloc[idx]
            sim = similarities[idx]

            authors = paper.get("authors", [])
            if isinstance(authors, str):
                authors = [authors]
            elif not isinstance(authors, list):
                authors = []
            authors_list = [str(a) for a in authors[:3] if a and str(a) != "nan"] or ["Unknown Authors"]

            pdf_url_val = paper.get("pdf_url", "")
            arxiv_id = ""
            try:
                if pdf_url_val and "arxiv.org" in pdf_url_val:
                    arxiv_id = pdf_url_val.split("/")[-1].replace(".pdf", "")
                    arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
            except Exception:
                arxiv_id = ""

            top_papers.append({
                "rank": int(rank),
                "title": str(paper.get("title", "Untitled")),
                "similarity": float(sim),
                "authors": authors_list,
                "published": paper["published"].strftime("%Y-%m-%d")
                    if hasattr(paper.get("published"), "strftime")
                    else str(paper.get("published", "Unknown")),
                "pdf_url": pdf_url_val,
                "abstract": "Click to load abstract...",
                "arxiv_id": arxiv_id,
            })

        state.progress.send(session_id, "similar", f"Found {len(top_papers)} related papers", completed=True, progress=75)
        time.sleep(1)

        # ── Step 7: Visualizations ──────────────────────────────────────────
        state.progress.send(session_id, "visualizations", "Building visualizations...", progress=76)
        wordclouds = {}
        saved_topics = topic_model.load_saved_cluster_topics()
        processed_topics = {}

        def _get_topic_name_only(cluster_id, cluster_papers_local):
            topic = saved_topics.get(str(cluster_id)) or processed_topics.get(str(cluster_id))
            if topic:
                return topic
            lda_model, _ = topic_model.apply_topic_modeling_to_cluster(cluster_papers_local, num_topics=3)
            topic = topic_model.generate_cluster_topic_name(lda_model)
            topic_model.save_cluster_topic(cluster_id, topic)
            processed_topics[str(cluster_id)] = topic
            return topic

        def _get_existing_wordcloud_only(cluster_id):
            return visualisation.generate_wordcloud_base64(None, cluster_id)

        cluster_papers_main = df[df["cluster"] == most_similar_cluster]
        wc_main = _get_existing_wordcloud_only(most_similar_cluster)
        if not wc_main:
            lda_model, _ = topic_model.apply_topic_modeling_to_cluster(cluster_papers_main, num_topics=5)
            if lda_model:
                wc_main = visualisation.generate_wordcloud_base64(lda_model, most_similar_cluster)
        if wc_main:
            wordclouds[str(most_similar_cluster)] = wc_main

        for cluster_id in sorted(df["cluster"].unique()):
            if cluster_id == most_similar_cluster:
                continue
            existing_wc = _get_existing_wordcloud_only(cluster_id)
            if existing_wc:
                wordclouds[str(cluster_id)] = existing_wc

        state.progress.send(session_id, "visualizations", "Visualizations ready", completed=True, progress=90)
        time.sleep(1)

        # ── Step 8: Finalize ────────────────────────────────────────────────
        state.progress.send(session_id, "finalize", "Wrapping up...", progress=91)
        cluster_data = []
        cluster_topics = {}

        for cluster_id, c_info in cluster_similarities.items():
            cluster_papers_for_topic = df[df["cluster"] == cluster_id]
            topic_name = _get_topic_name_only(cluster_id, cluster_papers_for_topic)
            cluster_topics[str(cluster_id)] = topic_name
            cluster_data.append({
                "cluster_id": int(cluster_id),
                "size": int(c_info["num_papers"]),
                "similarity": float(c_info["mean_similarity"]),
                "is_assigned": cluster_id == most_similar_cluster,
                "topic_name": topic_name,
            })

        main_authors = new_paper_data.get("authors", [])
        if isinstance(main_authors, str):
            main_authors = [main_authors]
        elif not isinstance(main_authors, list):
            main_authors = []
        authors_list = [str(a) for a in main_authors if a and str(a) != "nan"] or ["Unknown Authors"]

        result = {
            "success": True,
            "paper_title": str(new_paper_data.get("title", "Untitled")),
            "assigned_cluster": int(most_similar_cluster),
            "cluster_similarity": float(cluster_similarities[most_similar_cluster]["mean_similarity"]),
            "top_similar_papers": top_papers,
            "wordclouds": wordclouds,
            "total_clusters": int(kmeans.n_clusters),
            "authors": authors_list,
            "published": new_paper_data["published"].strftime("%Y-%m-%d")
                if hasattr(new_paper_data.get("published"), "strftime")
                else str(new_paper_data.get("published", "Unknown")),
            "cluster_data": cluster_data,
            "cluster_topics": cluster_topics,
            "arxiv_id": clean_arxiv_id,
            "pdf_url": str(new_paper_data.get("pdf_url", "")) or None,
        }

        result = convert_numpy_types(result)
        processing_time = time.time() - start_time
        print(f"⚡ Analysis completed in {processing_time:.2f} seconds!")

        state.progress.send(session_id, "finalize", "All done!", completed=True, progress=100)
        state.progress.send(session_id, "complete", "Ready to display results", completed=True)
        return result
    except Exception as exc:
        print(f"Error in analyze_paper: {exc}")
        return {"error": "Something went wrong while analysing the paper. Please try again."}


@router.post("/analyze-pdf")
def analyze_pdf_upload(
    request: Request,
    pdf_file: UploadFile = File(...),
    session_id: str = Form(""),
):
    state = request.app.state.app_state
    df = state.df
    kmeans = state.kmeans
    preprocessing = state.preprocessing
    embedding = state.embedding
    topic_model = state.topic_model
    visualisation = state.visualisation

    try:
        if not pdf_file or pdf_file.filename == "":
            return {"error": "No file selected"}
        if not pdf_file.filename.lower().endswith(".pdf"):
            return {"error": "Please upload a PDF file"}
        if not session_id:
            return {"error": "Session ID required"}
        if df is None:
            return {"error": "Data not loaded. Please run prepare_data.py first."}

        state.progress.create_session(session_id)
        print(f"🔄 Analyzing uploaded PDF: {pdf_file.filename}")
        start_time = time.time()

        # ── Step 1: Upload ──────────────────────────────────────────────────
        state.progress.send(session_id, "upload", "Saving your file...", progress=0)
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", pdf_file.filename)
        temp_basename = f"upload_{int(time.time())}_{safe_name}"
        content = pdf_file.file.read()

        # Save PDF to database
        db = get_db_session()
        try:
            db.add(PdfCache(filename=temp_basename, pdf_data=content, source_type="upload"))
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

        # Write temp file for text extraction
        os.makedirs("temp_uploads", exist_ok=True)
        temp_filename = os.path.join("temp_uploads", temp_basename)
        with open(temp_filename, "wb") as f:
            f.write(content)

        pdf_access_url = f"/api/temp-pdf/{temp_basename}"
        state.progress.send(session_id, "upload", "File uploaded", completed=True, progress=8)
        time.sleep(1)

        # ── Step 2: Extract text ────────────────────────────────────────────
        state.progress.send(session_id, "extract", "Reading the content of your paper...", progress=9)
        raw_text = preprocessing.extract_text_pypdf(temp_filename)
        if not raw_text or len(raw_text.strip()) < 100:
            state.progress.send(session_id, "error", "Could not extract sufficient text from PDF")
            return {"error": "Could not extract sufficient text from PDF."}
        preprocessed_text = preprocessing.advanced_preprocessing_simple(raw_text)
        state.progress.send(session_id, "extract", "Content ready", completed=True, progress=30)

        # ── Step 3: Generate embeddings ─────────────────────────────────────
        chunks = preprocessing.create_semantic_chunks_simple(preprocessed_text, max_tokens=400)
        if not chunks:
            chunks = [preprocessed_text[:2000]]
        state.progress.send(session_id, "embed", "Understanding the paper...", progress=31)
        weighted_embed = embedding.generate_embedding(chunks)
        state.progress.send(session_id, "embed", "Paper understood", completed=True, progress=50)
        time.sleep(1)

        new_paper_data = {
            "title": pdf_file.filename.replace(".pdf", ""),
            "authors": ["Unknown Authors"],
            "published": "Unknown",
            "text": preprocessed_text,
            "embedding": weighted_embed,
            "pdf_url": pdf_access_url,
        }

        # ── Step 4-5: Find related papers (cluster + similarity) ────────────
        state.progress.send(session_id, "similar", "Searching for related papers...", progress=51)
        cluster_similarities, most_similar_cluster = state.recommendation.analyze_paper_cluster_similarity(new_paper_data, df, kmeans)

        similar_cluster_papers = cluster_similarities[most_similar_cluster]["papers"]
        similarities = cluster_similarities[most_similar_cluster]["similarities"]

        paper_similarity_pairs = list(zip(similar_cluster_papers.iterrows(), similarities))
        paper_similarity_pairs.sort(key=lambda item: item[1], reverse=True)

        max_papers = min(50, len(paper_similarity_pairs))
        top_papers = []
        for index, ((_, paper), sim) in enumerate(paper_similarity_pairs[:max_papers]):
            authors = paper.get("authors", "Unknown Authors")
            if isinstance(authors, str):
                try:
                    authors = eval(authors) if authors.startswith("[") else [authors]
                except Exception:
                    authors = [authors]
            elif not isinstance(authors, list):
                authors = []

            authors_list = [str(a) for a in authors[:3] if a and str(a) != "nan"] or ["Unknown Authors"]
            pdf_url_val = paper.get("pdf_url", "")
            arxiv_id = ""
            try:
                if pdf_url_val and "arxiv.org" in pdf_url_val:
                    arxiv_id = pdf_url_val.split("/")[-1].replace(".pdf", "")
                    arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
            except Exception:
                arxiv_id = ""

            top_papers.append({
                "rank": int(index + 1),
                "title": str(paper.get("title", "Untitled")),
                "similarity": float(sim),
                "authors": authors_list,
                "published": paper["published"].strftime("%Y-%m-%d")
                    if hasattr(paper.get("published"), "strftime")
                    else str(paper.get("published", "Unknown")),
                "pdf_url": pdf_url_val,
                "abstract": "Click to load abstract...",
                "arxiv_id": arxiv_id,
            })

        state.progress.send(session_id, "similar", f"Found {len(top_papers)} related papers", completed=True, progress=72)
        time.sleep(1)

        # ── Step 6: Visualizations ──────────────────────────────────────────
        state.progress.send(session_id, "visualizations", "Building visualizations...", progress=73)
        wordclouds = {}
        saved_topics = topic_model.load_saved_cluster_topics()
        processed_topics = {}

        def _get_topic_name_only_pdf(cluster_id, cluster_papers_local):
            topic = saved_topics.get(str(cluster_id)) or processed_topics.get(str(cluster_id))
            if topic:
                return topic
            lda_model, _ = topic_model.apply_topic_modeling_to_cluster(cluster_papers_local, num_topics=3)
            topic = topic_model.generate_cluster_topic_name(lda_model)
            topic_model.save_cluster_topic(cluster_id, topic)
            processed_topics[str(cluster_id)] = topic
            return topic

        def _get_existing_wordcloud_only_pdf(cluster_id):
            return visualisation.generate_wordcloud_base64(None, cluster_id)

        cluster_papers_main = df[df["cluster"] == most_similar_cluster]
        wc_main = _get_existing_wordcloud_only_pdf(most_similar_cluster)
        if not wc_main:
            lda_model, _ = topic_model.apply_topic_modeling_to_cluster(cluster_papers_main, num_topics=5)
            if lda_model:
                wc_main = visualisation.generate_wordcloud_base64(lda_model, most_similar_cluster)
        if wc_main:
            wordclouds[str(most_similar_cluster)] = wc_main

        for cluster_id in sorted(df["cluster"].unique()):
            if cluster_id == most_similar_cluster:
                continue
            existing_wc = _get_existing_wordcloud_only_pdf(cluster_id)
            if existing_wc:
                wordclouds[str(cluster_id)] = existing_wc

        # ── Step 7: Finalize ────────────────────────────────────────────────
        cluster_data = []
        cluster_topics = {}
        for cluster_id, c_info in cluster_similarities.items():
            cluster_papers_for_topic = df[df["cluster"] == cluster_id]
            topic_name = _get_topic_name_only_pdf(cluster_id, cluster_papers_for_topic)
            cluster_topics[str(cluster_id)] = topic_name
            cluster_data.append({
                "cluster_id": int(cluster_id),
                "size": int(c_info["num_papers"]),
                "similarity": float(c_info["mean_similarity"]),
                "is_assigned": cluster_id == most_similar_cluster,
                "topic_name": topic_name,
            })

        result = {
            "success": True,
            "paper_title": str(new_paper_data.get("title", "Untitled")),
            "assigned_cluster": int(most_similar_cluster),
            "cluster_similarity": float(cluster_similarities[most_similar_cluster]["mean_similarity"]),
            "top_similar_papers": top_papers,
            "wordclouds": wordclouds,
            "total_clusters": int(kmeans.n_clusters),
            "authors": ["Unknown Authors"],
            "published": "Unknown",
            "cluster_data": cluster_data,
            "cluster_topics": cluster_topics,
            "arxiv_id": None,
            "pdf_url": pdf_access_url,
        }

        result = convert_numpy_types(result)
        state.progress.send(session_id, "visualizations", "Visualizations ready", completed=True, progress=90)
        time.sleep(1)
        state.progress.send(session_id, "finalize", "Wrapping up...", progress=91)

        processing_time = time.time() - start_time
        print(f"⚡ PDF Analysis completed in {processing_time:.2f} seconds!")

        state.progress.send(session_id, "finalize", "All done!", completed=True, progress=100)
        state.progress.send(session_id, "complete", "Ready to display results", completed=True)
        return result

    except Exception as exc:
        print(f"Error in analyze_pdf_upload: {exc}")
        return {"error": "Something went wrong while processing the PDF. Please try again."}


@router.post("/upload-pdf")
def upload_pdf_only(
    pdf_file: UploadFile = File(...),
):
    """Lightweight PDF upload — stores file and returns a pdf_url and title.

    Unlike /analyze-pdf this does NOT run clustering or embedding analysis.
    Used by the Compare Papers tab so users can upload PDFs quickly.
    """
    try:
        if not pdf_file or pdf_file.filename == "":
            return {"success": False, "error": "No file selected"}
        if not pdf_file.filename.lower().endswith(".pdf"):
            return {"success": False, "error": "Please upload a PDF file"}

        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", pdf_file.filename)
        temp_basename = f"upload_{int(time.time())}_{safe_name}"
        content = pdf_file.file.read()

        # Save to DB
        db = get_db_session()
        try:
            db.add(PdfCache(filename=temp_basename, pdf_data=content, source_type="upload"))
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

        # Write temp file
        os.makedirs("temp_uploads", exist_ok=True)
        temp_filename = os.path.join("temp_uploads", temp_basename)
        with open(temp_filename, "wb") as f:
            f.write(content)

        pdf_url = f"/api/temp-pdf/{temp_basename}"
        title = pdf_file.filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")

        return {"success": True, "pdf_url": pdf_url, "title": title}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@router.post("/arxiv-info")
def arxiv_info(
    request: Request,
    paper_url: str = Form(""),
):
    """Fetch paper metadata from arXiv without running full analysis."""
    state = request.app.state.app_state
    api_handler = state.api_handler

    if not paper_url:
        return {"error": "Please provide a paper URL or ID"}

    paper = api_handler.fetch_new_paper(paper_url)
    if not paper:
        return {"error": "Could not find paper. Please check the ID/URL."}

    clean_id = paper_url.split("/")[-1].replace(".pdf", "")
    clean_id = re.sub(r"v\d+$", "", clean_id)

    authors = [str(a) for a in paper.authors[:5]] if paper.authors else ["Unknown"]

    return {
        "success": True,
        "papers": [{
            "rank": 1,
            "title": paper.title,
            "abstract": paper.summary,
            "authors": authors,
            "published": str(paper.published.date()) if paper.published else "Unknown",
            "arxiv_id": clean_id,
            "pdf_url": str(paper.pdf_url) if paper.pdf_url else "",
        }],
        "total_results": 1,
        "search_info": "Paper found on arXiv",
    }


@router.post("/pdf-info")
def pdf_info(
    request: Request,
    pdf_file: UploadFile = File(...),
):
    """Upload a PDF and extract basic metadata without running full analysis."""
    state = request.app.state.app_state
    preprocessing = state.preprocessing

    if not pdf_file or pdf_file.filename == "":
        return {"error": "No file selected"}
    if not pdf_file.filename.lower().endswith(".pdf"):
        return {"error": "Please upload a PDF file"}

    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", pdf_file.filename)
    temp_basename = f"upload_{int(time.time())}_{safe_name}"
    content = pdf_file.file.read()

    # Save to DB
    db = get_db_session()
    try:
        db.add(PdfCache(filename=temp_basename, pdf_data=content, source_type="upload"))
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()

    # Write temp file for text extraction
    os.makedirs("temp_uploads", exist_ok=True)
    temp_filename = os.path.join("temp_uploads", temp_basename)
    with open(temp_filename, "wb") as f:
        f.write(content)

    pdf_access_url = f"/api/temp-pdf/{temp_basename}"

    # Extract title and abstract from the PDF text
    raw_text = preprocessing.extract_text_pypdf(temp_filename)
    title = pdf_file.filename.replace(".pdf", "")
    abstract = ""

    if raw_text:
        lines = [ln.strip() for ln in raw_text.strip().split("\n") if ln.strip()]
        # First substantial line is likely the title
        for line in lines[:5]:
            if len(line) > 10:
                title = line
                break

        # Look for abstract section
        text_lower = raw_text.lower()
        abs_start = text_lower.find("abstract")
        if abs_start != -1:
            after_abs = raw_text[abs_start + len("abstract"):].strip()
            # Find end (Introduction / 1. / Keywords)
            for end_marker in ["introduction", "\n1.", "\n1 ", "keywords"]:
                end_pos = after_abs.lower().find(end_marker)
                if end_pos > 50:
                    abstract = after_abs[:end_pos].strip()
                    break
            if not abstract:
                abstract = after_abs[:1000].strip()
        else:
            # No abstract heading – take the first ~500 chars
            abstract = raw_text[:500].strip()

    return {
        "success": True,
        "papers": [{
            "rank": 1,
            "title": title,
            "abstract": abstract,
            "authors": ["Uploaded Paper"],
            "published": "Unknown",
            "arxiv_id": "",
            "pdf_url": pdf_access_url,
        }],
        "total_results": 1,
        "search_info": f"Uploaded: {pdf_file.filename}",
    }
