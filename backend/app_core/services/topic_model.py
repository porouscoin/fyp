"""Topic modelling helpers built around Gensim LDA."""
from __future__ import annotations

import json
import os
from collections import Counter
from typing import Dict

import pandas as pd
from gensim import corpora, models


class TopicModel:
    """Per-cluster LDA computation and naming."""

    def __init__(self, preprocessing):
        self.preprocessing = preprocessing

    def generate_cluster_topic_name(self, lda_model) -> str:
        if lda_model is None:
            return "Mixed Topics"

        topic_words = []
        for topic_id in range(lda_model.num_topics):
            topic = lda_model.show_topic(topic_id, topn=3)
            topic_words.extend([word for word, _ in topic])

        word_counts = Counter(topic_words)
        top_words = [word for word, _ in word_counts.most_common(3)]

        if len(top_words) >= 2:
            return f"{top_words[0].title()} & {top_words[1].title()}"
        if len(top_words) == 1:
            return f"{top_words[0].title()} Research"
        return "Mixed Topics"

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

    def _cluster_topics_file_path(self) -> str:
        wordcloud_dir = os.path.join("static", "wordclouds")
        return os.path.join(wordcloud_dir, "cluster_topics.json")

    def load_saved_cluster_topics(self) -> Dict[str, str]:
        path = self._cluster_topics_file_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    return json.load(handle)
            except Exception as exc:  # noqa: BLE001
                print(f"⚠️ Error loading saved cluster topics: {exc}")
                return {}
        return {}

    def save_all_cluster_topics(self, mapping: Dict[str, str]) -> None:
        path = self._cluster_topics_file_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(mapping, handle, ensure_ascii=False, indent=2)
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ Error saving cluster topics: {exc}")

    def save_cluster_topic(self, cluster_id: int, topic_name: str) -> None:
        mapping = self.load_saved_cluster_topics()
        mapping[str(cluster_id)] = topic_name
        self.save_all_cluster_topics(mapping)
