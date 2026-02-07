"""Text extraction and preprocessing helpers."""
from __future__ import annotations

import re
from typing import Dict, Tuple

import PyPDF2
from nltk.corpus import stopwords
from nltk.tokenize import word_tokenize


class Preprocessing:
    """Collection of lightweight preprocessing utilities used across the app."""

    def __init__(self, nlp_model):
        self.nlp = nlp_model

    def extract_text_pypdf(self, pdf_path: str) -> str:
        """Extract raw text content from a PDF using PyPDF2."""
        try:
            with open(pdf_path, "rb") as handle:
                reader = PyPDF2.PdfReader(handle)
                text = ""
                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"
                return text
        except Exception as exc:  # noqa: BLE001
            print(f"Error extracting text from PDF: {exc}")
            return ""

    def advanced_preprocessing_simple(self, text: str) -> str:
        """Apply simple whitespace and character normalisation."""
        normalised = re.sub(r"\s+", " ", text)
        normalised = re.sub(r"[^a-zA-Z0-9\s]", "", normalised)
        return normalised.strip().lower()

    def create_semantic_chunks_simple(self, text: str, max_tokens: int = 400):
        """Split text into roughly even sized chunks."""
        words = text.split()
        chunks = []
        current_chunk = []
        current_length = 0
        for word in words:
            current_chunk.append(word)
            current_length += len(word) + 1
            if current_length > max_tokens:
                chunks.append(" ".join(current_chunk[:-1]))
                current_chunk = [word]
                current_length = len(word) + 1
        if current_chunk:
            chunks.append(" ".join(current_chunk))
        return chunks

    def preserve_scientific_terms_simple(self, text: str) -> Tuple[str, Dict[str, str]]:
        return text, {}

    def restore_scientific_terms_simple(self, text: str, term_mapping: Dict[str, str]) -> str:
        return text

    def preprocess_for_lda_simple(self, text: str):
        stop_words = set(stopwords.words("english"))
        text, term_mapping = self.preserve_scientific_terms_simple(str(text))
        tokens = word_tokenize(text.lower())
        tokens = [word for word in tokens if word.isalpha() and len(word) > 2 and word not in stop_words]
        doc = self.nlp(" ".join(tokens))
        tokens = [token.lemma_ for token in doc if token.is_alpha and not token.is_stop]
        tokens_text = " ".join(tokens)
        tokens_text = self.restore_scientific_terms_simple(tokens_text, term_mapping)
        return tokens_text.split()
