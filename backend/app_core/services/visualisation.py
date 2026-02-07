"""Visualisation helpers such as cached word clouds."""
from __future__ import annotations

import base64
import io
import os
from collections import Counter

import matplotlib.pyplot as plt
from wordcloud import WordCloud


class Visualisation:
    """Create and cache word clouds for cluster topics."""

    def generate_wordcloud_base64(self, lda_model, cluster_id: int):
        wordcloud_dir = os.path.join("static", "wordclouds")
        os.makedirs(wordcloud_dir, exist_ok=True)

        filename = f"cluster_{cluster_id}_wordcloud.png"
        filepath = os.path.join(wordcloud_dir, filename)

        if os.path.exists(filepath):
            try:
                print(f"📂 Loading existing wordcloud for cluster {cluster_id} from {filepath}")
                with open(filepath, "rb") as handle:
                    img_data = handle.read()
                    return base64.b64encode(img_data).decode("utf-8")
            except Exception as exc:  # noqa: BLE001
                print(f"⚠️ Error loading existing wordcloud: {exc}. Regenerating...")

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

        plt.savefig(filepath, format="png", bbox_inches="tight", dpi=100)

        buffer = io.BytesIO()
        plt.savefig(buffer, format="png", bbox_inches="tight", dpi=100)
        plt.close()

        buffer.seek(0)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    def clear_wordcloud_cache(self) -> None:
        wordcloud_dir = os.path.join("static", "wordclouds")
        if os.path.exists(wordcloud_dir):
            for filename in os.listdir(wordcloud_dir):
                if filename.endswith(".png"):
                    filepath = os.path.join(wordcloud_dir, filename)
                    try:
                        os.remove(filepath)
                        print(f"🗑️ Removed cached wordcloud: {filename}")
                    except Exception as exc:  # noqa: BLE001
                        print(f"⚠️ Error removing {filename}: {exc}")
            print("🔄 Wordcloud cache cleared")
        else:
            print("📁 No wordcloud cache directory found")
