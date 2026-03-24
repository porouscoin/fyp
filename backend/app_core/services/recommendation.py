"""Recommend and analyse similar papers."""
from __future__ import annotations

import io
import os
import re
import time
from typing import Dict, Tuple

import numpy as np
import requests
from sklearn.metrics.pairwise import cosine_similarity, euclidean_distances

from app_core.database import get_db_session
from app_core.models import PdfCache


class Recommendation:
    """Encapsulates PDF processing, embedding, and similarity analysis."""

    def __init__(self, preprocessing, embedding, api_handler):
        self.preprocessing = preprocessing
        self.embedding = embedding
        self.api_handler = api_handler

    def _get_or_download_pdf(self, pdf_url: str, cache_key: str) -> bytes:
        """Get PDF bytes from DB cache or download and cache."""
        db = get_db_session()
        try:
            cached = db.query(PdfCache).filter_by(filename=cache_key).first()
            if cached:
                print(f"📂 Loaded PDF from database cache: {cache_key}")
                return cached.pdf_data
        finally:
            db.close()

        print(f"📥 Downloading PDF: {pdf_url}")
        response = requests.get(pdf_url, timeout=45, stream=True)
        content_length = response.headers.get("content-length")
        if content_length and int(content_length) > 50 * 1024 * 1024:
            raise ValueError(f"PDF too large ({int(content_length) / (1024 * 1024):.1f}MB)")

        pdf_bytes = response.content

        if len(pdf_bytes) > 50 * 1024 * 1024:
            raise ValueError(f"Downloaded PDF too large ({len(pdf_bytes) / (1024 * 1024):.1f}MB)")

        # Cache in DB
        db = get_db_session()
        try:
            db.add(PdfCache(filename=cache_key, pdf_data=pdf_bytes, source_type="live"))
            db.commit()
            print(f"💾 Cached PDF in database: {cache_key}")
        except Exception:
            db.rollback()
        finally:
            db.close()

        return pdf_bytes

    def process_new_paper(self, paper, progress_cb=None):
        """Download, clean, and embed a paper fetched from arXiv.

        Args:
            paper: arxiv paper object.
            progress_cb: optional callable(step, message, completed, progress_pct)
        """
        def _cb(step, message, completed, pct):
            if progress_cb:
                progress_cb(step, message, completed, pct)
            if completed:
                time.sleep(1)

        try:
            paper_suffix = paper.entry_id.split("/")[-1]
            cache_key = f"new_paper_{paper_suffix}.pdf"

            _cb("download", "Downloading the paper...", False, 11)
            try:
                pdf_bytes = self._get_or_download_pdf(paper.pdf_url, cache_key)
            except ValueError as ve:
                print(f"⚠️ {ve}, using abstract only")
                _cb("download", "Using summary instead", True, 28)
                _cb("embed", "Understanding the paper...", False, 43)
                result = self._process_paper_abstract_only(paper)
                _cb("embed", "Paper understood", True, 55)
                return result
            _cb("download", "Paper downloaded", True, 28)

            print(f"📄 Extracting text from PDF ({len(pdf_bytes) / (1024 * 1024):.1f}MB)")
            _cb("extract", "Reading the content...", False, 29)

            # Write to temp file for text extraction then remove
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(pdf_bytes)
                tmp_path = tmp.name

            try:
                raw_text = self.preprocessing.extract_text_pypdf(tmp_path)
            finally:
                os.unlink(tmp_path)

            if not raw_text or len(raw_text.strip()) < 500:
                print("⚠️ PDF text extraction failed or insufficient content, using abstract only")
                _cb("extract", "Using summary instead", True, 42)
                _cb("embed", "Understanding the paper...", False, 43)
                result = self._process_paper_abstract_only(paper)
                _cb("embed", "Paper understood", True, 55)
                return result

            if len(raw_text) > 500000:
                print(f"⚠️ Text very large ({len(raw_text) / 1000:.1f}KB), truncating to first 200KB")
                raw_text = raw_text[:200000]

            print(f"🔤 Processing {len(raw_text) / 1000:.1f}KB of text")
            preprocessed_text = self.preprocessing.advanced_preprocessing_simple(raw_text)
            _cb("extract", "Content ready", True, 42)

            max_chunks = 20 if len(preprocessed_text) > 100000 else 50
            chunks = self.preprocessing.create_semantic_chunks_simple(preprocessed_text, max_tokens=800)

            if not chunks:
                chunks = [preprocessed_text[:4000]]
            elif len(chunks) > max_chunks:
                step = len(chunks) // max_chunks
                chunks = chunks[::step][:max_chunks]
                print(f"📊 Reduced to {len(chunks)} representative chunks for efficiency")

            print(f"🧠 Generating embeddings for {len(chunks)} chunks")
            _cb("embed", "Understanding the paper...", False, 43)
            weighted_embed = self.embedding.generate_embedding(chunks)
            _cb("embed", "Paper understood", True, 55)

            return {
                "title": paper.title,
                "authors": [author.name for author in paper.authors],
                "published": paper.published,
                "text": preprocessed_text[:50000],
                "embedding": weighted_embed,
                "pdf_url": paper.pdf_url,
            }
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Error processing paper PDF: {exc}")
            print("🔄 Falling back to abstract-only processing")
            return self._process_paper_abstract_only(paper)

    def _process_paper_abstract_only(self, paper):
        """Fallback path when full PDF processing fails."""
        try:
            print("📝 Processing paper using abstract only (faster method)")
            text_content = f"{paper.title}. {paper.summary if paper.summary else ''}"
            preprocessed_text = self.preprocessing.advanced_preprocessing_simple(text_content)
            chunks = [preprocessed_text] if preprocessed_text else [paper.title]
            print(f"🧠 Generating embedding from abstract ({len(text_content)} chars)")
            weighted_embed = self.embedding.generate_embedding(chunks)

            return {
                "title": paper.title,
                "authors": [author.name for author in paper.authors],
                "published": paper.published,
                "text": preprocessed_text,
                "embedding": weighted_embed,
                "pdf_url": paper.pdf_url,
            }
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Error in abstract-only processing: {exc}")
            return None

    def analyze_paper_cluster_similarity(self, new_paper_data: Dict, df, kmeans) -> Tuple[Dict, int]:
        """Compare a paper embedding with all clusters using a combined metric.

        Uses cosine similarity weighted with an inverse-Euclidean penalty to
        produce a stricter, more discriminative cluster assignment.
        """
        new_embedding = new_paper_data["embedding"].reshape(1, -1)

        cluster_similarities = {}
        for cluster_id in range(kmeans.n_clusters):
            cluster_papers = df[df.cluster == cluster_id]
            if cluster_papers.empty:
                continue
            cluster_embeddings = np.vstack(cluster_papers["embedding"].values)

            # Cosine similarity (higher = more similar, range -1 to 1)
            cos_sims = cosine_similarity(new_embedding, cluster_embeddings)[0]

            # Euclidean distance (lower = more similar)
            euc_dists = euclidean_distances(new_embedding, cluster_embeddings)[0]
            # Convert to a 0-1 similarity: 1/(1+d)
            euc_sims = 1.0 / (1.0 + euc_dists)

            # Combined score: 70% cosine + 30% euclidean-based similarity
            combined_sims = 0.7 * cos_sims + 0.3 * euc_sims

            mean_similarity = float(np.mean(combined_sims))
            max_similarity = float(np.max(combined_sims))
            median_similarity = float(np.median(combined_sims))

            # Cluster-level score: weighted blend of mean and median for robustness
            cluster_score = 0.6 * mean_similarity + 0.4 * median_similarity

            cluster_similarities[cluster_id] = {
                "mean_similarity": mean_similarity,
                "max_similarity": max_similarity,
                "median_similarity": median_similarity,
                "cluster_score": cluster_score,
                "num_papers": len(cluster_papers),
                "papers": cluster_papers,
                "similarities": combined_sims,
            }

        most_similar_cluster = max(
            cluster_similarities.keys(),
            key=lambda cid: cluster_similarities[cid]["cluster_score"],
        )
        return cluster_similarities, most_similar_cluster
