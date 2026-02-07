"""Sentence embedding utilities."""
from __future__ import annotations

from typing import Optional

import numpy as np
from sentence_transformers import SentenceTransformer


class Embedding:
    """Wrapper around SentenceTransformer with batching safeguards."""

    def __init__(self, model: Optional[SentenceTransformer] = None, model_name: str = "all-MiniLM-L6-v2"):
        self.model = model or SentenceTransformer(model_name)

    def generate_embedding(self, chunks):
        """Create a single embedding from multiple text chunks."""
        if not chunks:
            chunks = ["empty document"]

        print(f"🔤 Processing {len(chunks)} chunks for embedding")
        batch_size = 16 if len(chunks) > 20 else 32
        collected = []

        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            print(
                "📊 Processing batch"
                f" {start // batch_size + 1}/" f"{(len(chunks) + batch_size - 1) // batch_size}"
            )
            try:
                batch_embeddings = self.model.encode(
                    batch,
                    convert_to_tensor=True,
                    show_progress_bar=False,
                    batch_size=min(8, len(batch)),
                )
                collected.append(batch_embeddings)
            except Exception as exc:  # noqa: BLE001
                print(f"⚠️ Error processing batch {start // batch_size + 1}: {exc}")

        if not collected:
            print("❌ All batches failed, using fallback embedding")
            fallback = self.model.encode(["document processing failed"], convert_to_tensor=True, show_progress_bar=False)
            return fallback.cpu().numpy()[0]

        arrays = []
        for batch_tensor in collected:
            if hasattr(batch_tensor, "cpu"):
                arrays.append(batch_tensor.cpu().numpy())
            else:
                arrays.append(batch_tensor)

        stacked = np.vstack(arrays)
        weights = np.array([1.0 / (index + 1) for index in range(len(stacked))])
        weights = weights / weights.sum()
        weighted = np.average(stacked, axis=0, weights=weights)
        print(f"✅ Generated weighted embedding from {len(stacked)} chunks")
        return weighted
