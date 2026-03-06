"""Utilities for interacting with the arXiv API."""
from __future__ import annotations

import re
import time
from typing import List, Optional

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

    def search_papers_by_keywords(
        self,
        keywords: str,
        max_results: int = 20,
        date_from: Optional[int] = None,
        date_to: Optional[int] = None,
        sort_by: str = "relevance",
        category: Optional[str] = None,
    ):
        """Perform a resilient keyword search with fallback strategies."""
        try:
            max_results = min(max_results, 50)
            client = arxiv.Client()
            strategies = []

            cleaned_keywords = self.clean_search_query(keywords)

            sort_criterion = (
                arxiv.SortCriterion.SubmittedDate
                if sort_by == "date"
                else arxiv.SortCriterion.Relevance
            )

            # Build optional filter suffixes
            date_filter = ""
            if date_from or date_to:
                yr_from = int(date_from) if date_from else 2000
                yr_to   = int(date_to)   if date_to   else 2100
                date_filter = f" AND submittedDate:[{yr_from}01010000 TO {yr_to}12312359]"

            cat_filter = f" AND cat:{category}" if category else ""
            suffix = date_filter + cat_filter

            # Exact-phrase strategies first — best for full-title queries
            phrase = cleaned_keywords.strip('"')  # avoid double-quoting
            if ' ' in phrase:  # only useful for multi-word inputs
                strategies.append(("title_exact", f'ti:"{phrase}"' + suffix))
                strategies.append(("all_exact",   f'all:"{phrase}"' + suffix))

            strategies.append(("cleaned", cleaned_keywords + suffix))

            simplified_query = self.simplify_search_query(keywords)
            strategies.append(("simplified", simplified_query + suffix))

            # If filters are set, also try without them as final fallback
            if suffix:
                strategies.append(("no_filter", cleaned_keywords))

            key_terms = self.extract_key_terms(keywords)
            if len(key_terms) >= 2:
                strategies.append(("key_terms_AND", " AND ".join(key_terms[:3]) + suffix))
                strategies.append(("key_terms_OR", " OR ".join(key_terms[:4])))
            if key_terms:
                strategies.append(("single_term", key_terms[0]))

            for strategy_name, query in strategies:
                if not query.strip():
                    continue

                try:
                    print(f"🔍 Trying {strategy_name} strategy with query: '{query}'")
                    batch_size = min(max_results, 25)
                    search = arxiv.Search(query=query, max_results=batch_size, sort_by=sort_criterion)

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

    def search_papers_by_query_params(
        self,
        keywords: str,
        date_from: Optional[int] = None,
        date_to: Optional[int] = None,
        sort_by: str = "relevance",
        max_results: int = 20,
    ):
        """Search arXiv with optional date range filtering.

        Builds an arXiv query string combining keywords with a submittedDate
        range when year bounds are provided.  Falls back to keywords-only if
        the date-filtered search returns nothing.
        """
        try:
            max_results = min(max_results, 50)
            client = arxiv.Client()

            sort_criterion = (
                arxiv.SortCriterion.SubmittedDate
                if sort_by == "date"
                else arxiv.SortCriterion.Relevance
            )

            clean_kw = self.clean_search_query(keywords)

            # Build date filter suffix if years provided
            date_filter = ""
            if date_from or date_to:
                yr_from = int(date_from) if date_from else 2000
                yr_to   = int(date_to)   if date_to   else 2100
                date_filter = f" AND submittedDate:[{yr_from}01010000 TO {yr_to}12312359]"

            queries_to_try = []

            # Exact-phrase strategies first
            phrase = clean_kw.strip('"')
            if ' ' in phrase:
                if date_filter:
                    queries_to_try.append(("title_exact_date", f'ti:"{phrase}"' + date_filter))
                queries_to_try.append(("title_exact", f'ti:"{phrase}"'))
                if date_filter:
                    queries_to_try.append(("all_exact_date", f'all:"{phrase}"' + date_filter))
                queries_to_try.append(("all_exact", f'all:"{phrase}"'))

            if date_filter:
                queries_to_try.append(("date_filtered", clean_kw + date_filter))
            queries_to_try.append(("keywords_only", clean_kw))

            # Fallback to simplified keywords too
            simplified = self.simplify_search_query(keywords)
            if simplified != clean_kw:
                if date_filter:
                    queries_to_try.append(("simplified_date", simplified + date_filter))
                queries_to_try.append(("simplified", simplified))

            for strategy_name, query in queries_to_try:
                if not query.strip():
                    continue
                try:
                    print(f"🔍 [query] {strategy_name}: {query!r}")
                    search = arxiv.Search(
                        query=query,
                        max_results=min(max_results, 25),
                        sort_by=sort_criterion,
                    )
                    papers = []
                    for i, paper in enumerate(client.results(search)):
                        if i >= max_results:
                            break
                        papers.append(paper)
                        if i > 0 and i % 10 == 0:
                            time.sleep(0.1)
                    if papers:
                        print(f"✅ [query] {strategy_name} returned {len(papers)} papers")
                        return papers
                    print(f"❌ [query] {strategy_name} returned no papers")
                except Exception as err:  # noqa: BLE001
                    print(f"❌ [query] {strategy_name} failed: {err}")
                    continue

            print("❌ [query] All strategies failed")
            return []
        except Exception as exc:  # noqa: BLE001
            print(f"❌ [query] Critical error: {exc}")
            return []
