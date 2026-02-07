"""Utilities for interacting with the arXiv API."""
from __future__ import annotations

import re
import time
from typing import List

import arxiv


class APIHandler:
    """Encapsulates all arXiv API access patterns."""

    def clean_search_query(self, keywords: str) -> str:
        """Sanitise an incoming search query for safe submission to arXiv."""
        cleaned = re.sub(r"\s+", " ", keywords.strip())
        cleaned = re.sub(r"[^\w\s\-\+\(\)\[\]\"\':]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned

    def simplify_search_query(self, keywords: str) -> str:
        """Produce a looser variant of the query when the strict one fails."""
        simplified = re.sub(r"[:\,\;]", " ", keywords)
        stop_words = {"on", "the", "and", "or", "but", "in", "at", "to", "for", "of", "with", "by"}
        filtered_words = [word for word in simplified.split() if word.lower() not in stop_words]
        return " ".join(filtered_words)

    def extract_key_terms(self, keywords: str) -> List[str]:
        """Identify the most informative tokens for fallback searches."""
        terms = re.split(r"[:\,\;\-\s]+", keywords)
        stop_words = {
            "the",
            "and",
            "or",
            "but",
            "in",
            "at",
            "to",
            "for",
            "of",
            "with",
            "by",
            "on",
            "a",
            "an",
            "is",
            "are",
            "was",
            "were",
        }
        filtered = [term.strip() for term in terms if term.strip() and len(term.strip()) > 2 and term.lower() not in stop_words]
        filtered.sort(key=len, reverse=True)
        return filtered

    def fetch_new_paper(self, paper_id_or_url: str):
        """Resolve an arXiv identifier (or URL) into a paper record."""
        try:
            if "arxiv.org" in paper_id_or_url:
                paper_id = paper_id_or_url.split("/")[-1].replace(".pdf", "")
                paper_id = re.sub(r"v\d+$", "", paper_id)
            else:
                paper_id = re.sub(r"v\d+$", "", paper_id_or_url)

            client = arxiv.Client()
            search = arxiv.Search(id_list=[paper_id])
            return next(client.results(search))
        except Exception as exc:  # noqa: BLE001
            print(f"Error fetching paper: {exc}")
            return None

    def search_papers_by_keywords(self, keywords: str, max_results: int = 20):
        """Perform a resilient keyword search with fallback strategies."""
        try:
            max_results = min(max_results, 50)
            client = arxiv.Client()
            strategies = []

            cleaned_keywords = self.clean_search_query(keywords)
            strategies.append(("cleaned", cleaned_keywords))

            simplified_query = self.simplify_search_query(keywords)
            strategies.append(("simplified", simplified_query))

            key_terms = self.extract_key_terms(keywords)
            if len(key_terms) >= 2:
                strategies.append(("key_terms_AND", " AND ".join(key_terms[:3])))
                strategies.append(("key_terms_OR", " OR ".join(key_terms[:4])))
            if key_terms:
                strategies.append(("single_term", key_terms[0]))

            for strategy_name, query in strategies:
                if not query.strip():
                    continue

                try:
                    print(f"🔍 Trying {strategy_name} strategy with query: '{query}'")
                    batch_size = min(max_results, 25)
                    search = arxiv.Search(query=query, max_results=batch_size, sort_by=arxiv.SortCriterion.Relevance)

                    papers = []
                    for index, paper in enumerate(client.results(search)):
                        if index >= max_results:
                            break
                        papers.append(paper)
                        if index > 0 and index % 10 == 0:
                            time.sleep(0.1)

                    if papers:
                        print(f"✅ {strategy_name} strategy found {len(papers)} papers")
                        return papers
                    print(f"❌ {strategy_name} strategy returned no papers")
                except Exception as strategy_error:  # noqa: BLE001
                    print(f"❌ {strategy_name} strategy failed: {strategy_error}")
                    continue

            print("❌ All search strategies failed")
            return []
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Critical error in search function: {exc}")
            return []
