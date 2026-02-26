"""One-time migration: load existing pickle / CSV / JSON / PNG files into PostgreSQL.

Run from the backend directory:
    python migrate_to_db.py
"""
from __future__ import annotations

import json
import os
import re
import sys

import numpy as np
import pandas as pd

# Ensure the backend directory is on sys.path
sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

from app_core.database import init_db, get_db_session
from app_core.models import (
    Paper,
    PaperVenue,
    ClusterTopic,
    WordcloudCache,
    PdfCache,
)


def _safe_list(val):
    """Coerce *val* to a plain Python list (handles numpy arrays, strings, etc.)."""
    if val is None:
        return []
    if isinstance(val, np.ndarray):
        return val.tolist()
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            parsed = eval(val)  # noqa: S307 – data is trusted
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
        return [val]
    return []


def _safe_json(val):
    """Coerce a value into something JSON-serialisable."""
    if val is None:
        return None
    if isinstance(val, dict):
        return val
    if isinstance(val, np.ndarray):
        return val.tolist()
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return val
    return val


def _sanitize_text(val):
    """Remove NUL bytes and other problematic characters from text."""
    if val is None or not isinstance(val, str):
        return val
    return val.replace("\x00", "")


def migrate_papers(db, pkl_path: str, source: str):
    """Import a pickle DataFrame into the papers table."""
    if not os.path.exists(pkl_path):
        print(f"⏭️  Skipping {pkl_path} (not found)")
        return 0

    df = pd.read_pickle(pkl_path)
    count = 0
    for _, row in df.iterrows():
        embedding_val = row.get("embedding")
        emb_list = None
        if embedding_val is not None:
            arr = np.asarray(embedding_val, dtype=np.float32)
            emb_list = arr.tolist()

        # Try to extract arxiv_id from pdf_url
        arxiv_id = None
        pdf_url = row.get("pdf_url")
        if pdf_url and isinstance(pdf_url, str) and "arxiv.org" in pdf_url:
            arxiv_id = pdf_url.split("/")[-1].replace(".pdf", "")
            arxiv_id = re.sub(r"v\d+$", "", arxiv_id)

        # Check for duplicate arxiv_id
        if arxiv_id:
            existing = db.query(Paper).filter_by(arxiv_id=arxiv_id, source=source).first()
            if existing:
                continue

        paper = Paper(
            arxiv_id=arxiv_id,
            title=_sanitize_text(str(row.get("title", "Untitled"))),
            authors=_safe_list(row.get("authors")),
            published=row.get("published") if pd.notna(row.get("published")) else None,
            pdf_url=str(pdf_url) if pdf_url else None,
            cleaned_text=_sanitize_text(str(row.get("cleaned_text", ""))) if pd.notna(row.get("cleaned_text")) else None,
            preprocessing_info=_safe_json(row.get("preprocessing_info")),
            embedding=emb_list,
            source=source,
        )
        db.add(paper)
        count += 1

        if count % 100 == 0:
            db.flush()
            print(f"   … {count} papers flushed")

    db.commit()
    return count


def migrate_cluster_topics(db):
    """Import cluster_topics.json files into the cluster_topics table."""
    mappings = [
        ("main", os.path.join("static", "wordclouds", "cluster_topics.json")),
        ("trends", os.path.join("static", "wordclouds", "trends", "trends_cluster_topics.json")),
    ]
    total = 0
    for analysis_type, path in mappings:
        if not os.path.exists(path):
            print(f"⏭️  Skipping {path} (not found)")
            continue
        with open(path, "r", encoding="utf-8") as f:
            topics = json.load(f)
        for cid, name in topics.items():
            existing = (
                db.query(ClusterTopic)
                .filter_by(cluster_id=int(cid), analysis_type=analysis_type)
                .first()
            )
            if existing:
                existing.topic_name = name
            else:
                db.add(ClusterTopic(cluster_id=int(cid), topic_name=name, analysis_type=analysis_type))
            total += 1
        db.commit()
        print(f"✅ Migrated {len(topics)} cluster topics ({analysis_type}) from {path}")
    return total


def migrate_wordclouds(db):
    """Import wordcloud PNG files into the wordcloud_cache table."""
    dirs = [
        ("main", os.path.join("static", "wordclouds")),
        ("trends", os.path.join("static", "wordclouds", "trends")),
    ]
    total = 0
    for analysis_type, directory in dirs:
        if not os.path.exists(directory):
            continue
        for fname in os.listdir(directory):
            if not fname.endswith("_wordcloud.png"):
                continue
            # Extract cluster id: cluster_{id}_wordcloud.png or trends_cluster_{id}_wordcloud.png
            match = re.search(r"cluster_(\d+)_wordcloud\.png$", fname)
            if not match:
                continue
            cid = int(match.group(1))
            filepath = os.path.join(directory, fname)
            with open(filepath, "rb") as f:
                img_bytes = f.read()
            existing = (
                db.query(WordcloudCache)
                .filter_by(cluster_id=cid, analysis_type=analysis_type)
                .first()
            )
            if existing:
                existing.image_data = img_bytes
            else:
                db.add(WordcloudCache(cluster_id=cid, analysis_type=analysis_type, image_data=img_bytes))
            total += 1
        db.commit()
        print(f"✅ Migrated wordclouds ({analysis_type}) from {directory}")
    return total


def migrate_venues(db):
    """Import papers_venues.pkl into the paper_venues table."""
    path = "papers_venues.pkl"
    if not os.path.exists(path):
        print(f"⏭️  Skipping {path} (not found)")
        return 0

    vdf = pd.read_pickle(path)
    count = 0
    for _, row in vdf.iterrows():
        pv = PaperVenue(
            paper_id=int(row["id"]) if "id" in row and pd.notna(row.get("id")) else None,
            year=int(row["year"]) if pd.notna(row.get("year")) else None,
            venue=str(row.get("venue", "Unknown")),
        )
        db.add(pv)
        count += 1
    db.commit()
    return count


def migrate_pdfs(db):
    """Import downloaded PDFs from pdfs/ and temp_uploads/ into pdf_cache."""
    dirs = [
        ("pdfs", "prepare"),
        ("temp_uploads", "proxy"),
    ]
    total = 0
    for directory, source_type in dirs:
        if not os.path.exists(directory):
            continue
        for fname in os.listdir(directory):
            if not fname.lower().endswith(".pdf"):
                continue
            filepath = os.path.join(directory, fname)
            existing = db.query(PdfCache).filter_by(filename=fname).first()
            if existing:
                continue
            with open(filepath, "rb") as f:
                data = f.read()
            db.add(PdfCache(filename=fname, pdf_data=data, source_type=source_type))
            total += 1
            if total % 20 == 0:
                db.flush()
                print(f"   … {total} PDFs flushed")
        db.commit()
    return total


def main():
    print("=" * 60)
    print("  resembl – Migration to PostgreSQL + pgvector")
    print("=" * 60)

    print("\n🔧 Initialising database schema …")
    init_db()

    db = get_db_session()
    try:
        print("\n📄 Migrating papers_enhanced.pkl …")
        n = migrate_papers(db, "papers_enhanced.pkl", source="main")
        print(f"   → {n} main papers inserted")

        print("\n📄 Migrating papers_trends.pkl …")
        n = migrate_papers(db, "papers_trends.pkl", source="trends")
        print(f"   → {n} trends papers inserted")

        print("\n🏷️  Migrating cluster topics …")
        n = migrate_cluster_topics(db)
        print(f"   → {n} cluster topic records")

        print("\n🎨 Migrating wordcloud images …")
        n = migrate_wordclouds(db)
        print(f"   → {n} wordcloud images cached")

        print("\n📍 Migrating venue data …")
        n = migrate_venues(db)
        print(f"   → {n} venue records inserted")

        print("\n📎 Migrating PDF files …")
        n = migrate_pdfs(db)
        print(f"   → {n} PDFs cached")

        # Create the IVFFlat index for vector similarity search
        print("\n📐 Creating pgvector IVFFlat index …")
        from sqlalchemy import text
        paper_count = db.query(Paper).count()
        if paper_count > 0:
            # IVFFlat requires lists <= sqrt(n_rows); use sensible default
            n_lists = max(1, min(100, int(paper_count ** 0.5)))
            db.execute(text("DROP INDEX IF EXISTS papers_embedding_idx"))
            db.execute(
                text(
                    f"CREATE INDEX papers_embedding_idx ON papers "
                    f"USING ivfflat (embedding vector_cosine_ops) WITH (lists = {n_lists})"
                )
            )
            db.commit()
            print(f"   → IVFFlat index created with {n_lists} lists on {paper_count} papers")
        else:
            print("   → No papers to index")

        print("\n" + "=" * 60)
        print("  🎉  Migration complete!")
        print("=" * 60)
    finally:
        db.close()


if __name__ == "__main__":
    main()
