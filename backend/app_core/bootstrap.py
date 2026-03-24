"""Application bootstrap: initialise models, data, and shared state."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

import nltk
import numpy as np
import pandas as pd
import spacy
from sklearn.cluster import KMeans
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

from .database import init_db, get_db_session
from .models import Paper
from .progress import ProgressManager
from .services.api_handler import APIHandler
from .services.embedding import Embedding
from .services.preprocessing import Preprocessing
from .services.recommendation import Recommendation
from .services.topic_model import TopicModel
from .services.visualisation import Visualisation
from .services.summarizer import Summarizer
from .services.trends import TrendsService
from .services.rag_qa import PaperQA


@dataclass
class AppState:
    df: Optional[pd.DataFrame]
    embeddings: Optional[np.ndarray]
    kmeans: Optional[KMeans]
    api_handler: APIHandler
    preprocessing: Preprocessing
    embedding: Embedding
    topic_model: TopicModel
    visualisation: Visualisation
    recommendation: Recommendation
    progress: ProgressManager
    sentence_model: SentenceTransformer
    nlp: spacy.language.Language
    summarizer: Summarizer
    trends_service: Optional[TrendsService]
    paper_qa: PaperQA


def _load_spacy_model():
    try:
        return spacy.load("en_core_web_sm")
    except OSError:
        print("Installing spaCy English model...")
        os.system("python -m spacy download en_core_web_sm")
        return spacy.load("en_core_web_sm")


def _load_papers_from_db(source: str = "main") -> Optional[pd.DataFrame]:
    """Load papers from PostgreSQL into a DataFrame (replaces pd.read_pickle)."""
    db = get_db_session()
    try:
        papers = db.query(Paper).filter(Paper.source == source).order_by(Paper.id).all()
        if not papers:
            return None
        rows = []
        for p in papers:
            rows.append({
                "id": p.id,
                "arxiv_id": p.arxiv_id,
                "title": p.title,
                "authors": p.authors or [],
                "published": p.published,
                "pdf_url": p.pdf_url,
                "cleaned_text": p.cleaned_text,
                "preprocessing_info": p.preprocessing_info,
                "embedding": np.array(p.embedding, dtype=np.float32) if p.embedding is not None else None,
            })
        df = pd.DataFrame(rows)
        return df
    finally:
        db.close()


def init_app_state() -> AppState:
    """Initialise external models, load embeddings, and return a shared state object."""
    load_dotenv()
    nltk.download("punkt", quiet=True)
    nltk.download("stopwords", quiet=True)

    # Initialise database tables (idempotent)
    init_db()

    nlp = _load_spacy_model()
    sentence_model = SentenceTransformer("all-MiniLM-L6-v2")

    api_handler = APIHandler()
    preprocessing = Preprocessing(nlp)
    embedding = Embedding(model=sentence_model)
    topic_model = TopicModel(preprocessing)
    visualisation = Visualisation()
    recommendation = Recommendation(preprocessing, embedding, api_handler)
    summarizer = Summarizer()
    paper_qa = PaperQA()
    progress = ProgressManager()

    df = None
    embeddings = None
    kmeans = None
    trends_service = None

    try:
        df = _load_papers_from_db(source="main")
        if df is not None and len(df) > 0:
            print("✅ Loaded enhanced papers data from database")

            if "embedding" in df.columns and df["embedding"].notna().any():
                valid_mask = df["embedding"].notna()
                df = df[valid_mask].reset_index(drop=True)
                embeddings = np.vstack(df["embedding"].values)
                print(f"📊 Loaded {len(df)} papers with valid embeddings from database")

                if len(embeddings) >= 3:
                    num_clusters = max(1, min(8, len(embeddings) // 3))
                else:
                    num_clusters = 1

                kmeans = KMeans(n_clusters=num_clusters, random_state=42, n_init=10)
                df["cluster"] = kmeans.fit_predict(embeddings)
                print(f"✅ Created {num_clusters} clusters")
            else:
                print("❌ No embeddings found in data")
        else:
            print("❌ No papers found in database. Please run prepare_data.py or migrate_to_db.py first.")
    except Exception as exc:
        print(f"❌ Error loading data: {exc}")

    # Initialize trends service and load trends data from DB
    try:
        trends_service = TrendsService(topic_model, visualisation, preprocessing)
        trends_service.load_trends_data_from_db()
    except Exception as exc:
        print(f"⚠️ Error initializing trends service: {exc}")
        trends_service = None

    return AppState(
        df=df,
        embeddings=embeddings,
        kmeans=kmeans,
        api_handler=api_handler,
        preprocessing=preprocessing,
        embedding=embedding,
        topic_model=topic_model,
        visualisation=visualisation,
        recommendation=recommendation,
        progress=progress,
        sentence_model=sentence_model,
        nlp=nlp,
        summarizer=summarizer,
        trends_service=trends_service,
        paper_qa=paper_qa,
    )
