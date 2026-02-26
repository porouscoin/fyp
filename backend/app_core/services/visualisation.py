"""Visualisation helpers such as cached word clouds."""
from __future__ import annotations

import base64
import io
import os
from collections import Counter

import matplotlib.pyplot as plt
from wordcloud import WordCloud

from app_core.database import get_db_session
from app_core.models import WordcloudCache


class Visualisation:
    """Create and cache word clouds for cluster topics (stored in PostgreSQL)."""

    def generate_wordcloud_base64(self, lda_model, cluster_id: int, analysis_type: str = "main"):
        cluster_id = int(cluster_id)  # ensure native int (numpy.int32 breaks psycopg2)
        # Check DB cache first
        db = get_db_session()
        try:
            cached = db.query(WordcloudCache).filter_by(
                cluster_id=cluster_id, analysis_type=analysis_type
            ).first()
            if cached:
                print(f"📂 Loading existing wordcloud for cluster {cluster_id} from database")
                return base64.b64encode(cached.image_data).decode("utf-8")
        except Exception as exc:
            print(f"⚠️ Error loading existing wordcloud from DB: {exc}")
        finally:
            db.close()

        if lda_model is None:
            return None

        print(f"🎨 Generating new wordcloud for cluster {cluster_id}")

        combined_words = Counter()
        for topic_id in range(lda_model.num_topics):
            topic_words = dict(lda_model.show_topic(topic_id, topn=5))
            for word, weight in topic_words.items():
                combined_words[word] += weight

        total_weight = sum(combined_words.values())
        combined_words = {word: value / total_weight for word, value in combined_words.items()}

        wordcloud = WordCloud(width=800, height=500, background_color="white", colormap="viridis", max_words=100)
        wordcloud = wordcloud.generate_from_frequencies(combined_words)

        plt.figure(figsize=(10, 6))
        plt.imshow(wordcloud, interpolation="bilinear")
        plt.title(f"LDA Combined Word Cloud for Cluster {cluster_id}", fontsize=16, fontweight="bold")
        plt.axis("off")
        plt.tight_layout()

        buffer = io.BytesIO()
        plt.savefig(buffer, format="png", bbox_inches="tight", dpi=100)
        plt.close()

        buffer.seek(0)
        img_bytes = buffer.getvalue()

        # Save to DB
        db = get_db_session()
        try:
            existing = db.query(WordcloudCache).filter_by(
                cluster_id=cluster_id, analysis_type=analysis_type
            ).first()
            if existing:
                existing.image_data = img_bytes
            else:
                db.add(WordcloudCache(
                    cluster_id=cluster_id,
                    analysis_type=analysis_type,
                    image_data=img_bytes,
                ))
            db.commit()
            print(f"💾 Saved wordcloud for cluster {cluster_id} to database")
        except Exception as exc:
            db.rollback()
            print(f"⚠️ Error saving wordcloud to DB: {exc}")
        finally:
            db.close()

        return base64.b64encode(img_bytes).decode("utf-8")

    def clear_wordcloud_cache(self, analysis_type: str = "main") -> None:
        """Delete all cached wordclouds of the given type from the database."""
        db = get_db_session()
        try:
            deleted = db.query(WordcloudCache).filter_by(analysis_type=analysis_type).delete()
            db.commit()
            print(f"🗑️ Removed {deleted} cached wordclouds ({analysis_type}) from database")
        except Exception as exc:
            db.rollback()
            print(f"⚠️ Error clearing wordcloud cache: {exc}")
        finally:
            db.close()
