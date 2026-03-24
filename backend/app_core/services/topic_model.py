"""Topic modelling helpers built around Gensim LDA."""
from __future__ import annotations

import json
import os
from collections import Counter
from typing import Dict

import pandas as pd
from gensim import corpora, models

from app_core.database import get_db_session
from app_core.models import ClusterTopic


class TopicModel:
    """Per-cluster LDA computation and naming."""

    # Mapping of keywords to generic category labels
    GENERIC_CATEGORIES = {
        "clinical": "Medical", "patient": "Medical", "health": "Medical",
        "disease": "Medical", "medical": "Medical", "diagnosis": "Medical",
        "treatment": "Medical", "drug": "Medical", "biomedical": "Medical",
        "llm": "Language Models", "language": "Language Models",
        "transformer": "Language Models", "gpt": "Language Models",
        "bert": "Language Models", "token": "Language Models",
        "prompt": "Language Models", "generation": "Language Models",
        "agent": "AI Agents", "tool": "AI Agents", "planning": "AI Agents",
        "reasoning": "AI Agents",
        "image": "Computer Vision", "visual": "Computer Vision",
        "multimodal": "Computer Vision", "video": "Computer Vision",
        "object": "Computer Vision", "detection": "Computer Vision",
        "text": "NLP", "sentiment": "NLP", "classification": "NLP",
        "summarization": "NLP", "extraction": "NLP", "question": "NLP",
        "topic": "NLP", "document": "NLP", "corpus": "NLP",
        "dataset": "Data & Benchmarks", "benchmark": "Data & Benchmarks",
        "evaluation": "Data & Benchmarks", "metric": "Data & Benchmarks",
        "attack": "AI Safety", "adversarial": "AI Safety",
        "safety": "AI Safety", "robustness": "AI Safety",
        "bias": "AI Safety", "fairness": "AI Safety", "toxic": "AI Safety",
        "human": "Human-AI Interaction", "feedback": "Human-AI Interaction",
        "alignment": "Human-AI Interaction", "preference": "Human-AI Interaction",
        "annotation": "Human-AI Interaction",
        "layer": "Model Architecture", "attention": "Model Architecture",
        "embedding": "Model Architecture", "neural": "Model Architecture",
        "network": "Model Architecture", "architecture": "Model Architecture",
        "graph": "Graph & Network", "node": "Graph & Network",
        "knowledge": "Knowledge Systems", "retrieval": "Knowledge Systems",
        "information": "Knowledge Systems",
        "code": "Code & Software", "program": "Code & Software",
        "software": "Code & Software",
        "speech": "Speech & Audio", "audio": "Speech & Audio",
        "robot": "Robotics", "reinforcement": "Reinforcement Learning",
        "reward": "Reinforcement Learning", "policy": "Reinforcement Learning",
        "diffusion": "Generative Models", "generative": "Generative Models",
        "gan": "Generative Models", "synthesis": "Generative Models",
    }

    def __init__(self, preprocessing):
        self.preprocessing = preprocessing

    def _infer_generic_category(self, topic_name: str) -> str:
        """Infer a generic category from topic keywords."""
        words = topic_name.lower().replace("&", " ").split()
        # Count votes for each category
        votes: dict[str, int] = {}
        for word in words:
            cat = self.GENERIC_CATEGORIES.get(word)
            if cat:
                votes[cat] = votes.get(cat, 0) + 1
        if votes:
            return max(votes, key=votes.get)
        return "General AI"

    def generate_cluster_topic_name(self, lda_model) -> str:
        if lda_model is None:
            return "Mixed Topics (General AI)"

        topic_words = []
        for topic_id in range(lda_model.num_topics):
            topic = lda_model.show_topic(topic_id, topn=3)
            topic_words.extend([word for word, _ in topic])

        word_counts = Counter(topic_words)
        top_words = [word for word, _ in word_counts.most_common(3)]

        if len(top_words) >= 2:
            base_name = f"{top_words[0].title()} & {top_words[1].title()}"
        elif len(top_words) == 1:
            base_name = f"{top_words[0].title()} Research"
        else:
            base_name = "Mixed Topics"

        generic = self._infer_generic_category(base_name)
        return f"{base_name} ({generic})"

    def apply_topic_modeling_to_cluster(self, cluster_papers: pd.DataFrame, num_topics: int = 5):
        if "full_text" in cluster_papers.columns:
            texts = cluster_papers["full_text"].fillna("").tolist()
        elif "text" in cluster_papers.columns:
            texts = cluster_papers["text"].fillna("").tolist()
        elif "cleaned_text" in cluster_papers.columns:
            texts = cluster_papers["cleaned_text"].fillna("").tolist()
        else:
            texts = cluster_papers["title"].fillna("").tolist()
            print("⚠ Using titles only (no full text found).")

        cluster_texts = [self.preprocessing.preprocess_for_lda_simple(doc) for doc in texts]
        cluster_texts = [text for text in cluster_texts if len(text) > 0]

        if not cluster_texts:
            return None, None

        dictionary = corpora.Dictionary(cluster_texts)
        dictionary.filter_extremes(no_below=2, no_above=0.9)
        corpus = [dictionary.doc2bow(text) for text in cluster_texts]

        if not corpus or all(len(doc) == 0 for doc in corpus):
            return None, None

        effective_topics = min(num_topics, len(cluster_texts))
        if effective_topics < 2:
            effective_topics = 2

        lda_model = models.LdaModel(
            corpus,
            num_topics=effective_topics,
            id2word=dictionary,
            passes=25,
            alpha="auto",
            eta="auto",
            random_state=42,
        )

        return lda_model, dictionary

    def load_saved_cluster_topics(self, analysis_type: str = "main") -> Dict[str, str]:
        """Load cluster topics from PostgreSQL."""
        db = get_db_session()
        try:
            rows = db.query(ClusterTopic).filter_by(analysis_type=analysis_type).all()
            return {str(row.cluster_id): row.topic_name for row in rows}
        except Exception as exc:
            print(f"⚠️ Error loading saved cluster topics: {exc}")
            return {}
        finally:
            db.close()

    def save_all_cluster_topics(self, mapping: Dict[str, str], analysis_type: str = "main") -> None:
        """Save all cluster topics to PostgreSQL (upsert)."""
        db = get_db_session()
        try:
            for cid_str, topic_name in mapping.items():
                cid = int(cid_str)
                existing = db.query(ClusterTopic).filter_by(
                    cluster_id=cid, analysis_type=analysis_type
                ).first()
                if existing:
                    existing.topic_name = topic_name
                else:
                    db.add(ClusterTopic(
                        cluster_id=cid,
                        topic_name=topic_name,
                        analysis_type=analysis_type,
                    ))
            db.commit()
        except Exception as exc:
            db.rollback()
            print(f"⚠️ Error saving cluster topics: {exc}")
        finally:
            db.close()

    def save_cluster_topic(self, cluster_id: int, topic_name: str, analysis_type: str = "main") -> None:
        """Save a single cluster topic to PostgreSQL (upsert)."""
        cluster_id = int(cluster_id)  # ensure native int (numpy.int32 breaks psycopg2)
        db = get_db_session()
        try:
            existing = db.query(ClusterTopic).filter_by(
                cluster_id=cluster_id, analysis_type=analysis_type
            ).first()
            if existing:
                existing.topic_name = topic_name
            else:
                db.add(ClusterTopic(
                    cluster_id=cluster_id,
                    topic_name=topic_name,
                    analysis_type=analysis_type,
                ))
            db.commit()
        except Exception as exc:
            db.rollback()
            print(f"⚠️ Error saving cluster topic: {exc}")
        finally:
            db.close()
