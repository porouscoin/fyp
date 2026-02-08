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


def init_app_state() -> AppState:
    """Initialise external models, load embeddings, and return a shared state object."""
    load_dotenv()
    nltk.download("punkt", quiet=True)
    nltk.download("stopwords", quiet=True)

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
        if os.path.exists("papers_enhanced.pkl"):
            df = pd.read_pickle("papers_enhanced.pkl")
            print("✅ Loaded enhanced papers data")

            if "embedding" in df.columns:
                embeddings = np.vstack(df["embedding"].values)
                print(f"📊 Loaded {len(df)} papers with embeddings")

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
            print("❌ No existing papers data found. Please run prepare_data.py first.")
    except Exception as exc:
        print(f"❌ Error loading data: {exc}")

    # Initialize trends service and load trends data
    try:
        trends_service = TrendsService(topic_model, visualisation, preprocessing)
        if os.path.exists("papers_trends.pkl"):
            trends_service.load_trends_data("papers_trends.pkl")
        else:
            print("ℹ️ No papers_trends.pkl found - trends feature disabled")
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
