"""Section summarisation utilities powered by the Groq API."""
from __future__ import annotations

import io
import os
import re
import random
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

import arxiv
import fitz  # PyMuPDF
import requests

from app_core.database import get_db_session
from app_core.models import SummaryCache


REQUESTS_PER_MINUTE = 30
TOKENS_PER_MINUTE = 6000
MAX_TOKENS_PER_REQUEST = 200
SECONDS_PER_REQUEST = 60 / REQUESTS_PER_MINUTE
SAFE_DELAY = SECONDS_PER_REQUEST + 0.5
BURST_DELAY = 4.0
MAX_INPUT_CHARS = 3000
MAX_RETRIES = 8
CACHE_TTL_HOURS = 12
MAX_CHUNKS_PER_SECTION = 8
CHUNK_SELECTION_STRATEGY = "spread"

SECTION_KEYWORDS = [
    "abstract",
    "introduction",
    "related work",
    "background",
    "preliminaries",
    "method",
    "methods",
    "methodology",
    "approach",
    "model",
    "architecture",
    "experiments",
    "experiment",
    "evaluation",
    "results",
    "analysis",
    "discussion",
    "conclusion",
    "conclusions",
    "future work",
    "limitations",
    "references",
    "bibliography",
    "appendix",
    "appendices",
]

SUMMARY_PREFACE_PATTERN = re.compile(
    r"^(?:[\"“”']\s*)?(?:here\s+is|here['’]s)\s+(?:a\s+)?(?:\d+\s*(?:-\s*\d+)?\s+sentence\s+)?summary(?:\s+of\s+[^:]+)?\s*:\s*",
    re.IGNORECASE,
)

SUMMARY_PREFACE_LINE_PATTERN = re.compile(
    r"^(?:[\"“”']\s*)?(?:here\s+(?:is|are)|here['’]s|this\s+is|below\s+(?:is|are)|summary|overview|in\s+summary)\b.*?:\s*$",
    re.IGNORECASE,
)


class RateLimitTracker:
    """Track recent requests to stay under Groq API limits."""

    def __init__(self, requests_per_minute: int, tokens_per_minute: int):
        self.requests_per_minute = requests_per_minute
        self.tokens_per_minute = tokens_per_minute
        self.requests_this_minute: List[datetime] = []
        self.tokens_this_minute = 0
        self.last_reset = datetime.now()
        self._lock = threading.Lock()

    def can_make_request(self, estimated_tokens: int) -> Tuple[bool, float]:
        with self._lock:
            now = datetime.now()
            if now - self.last_reset >= timedelta(minutes=1):
                self.requests_this_minute = []
                self.tokens_this_minute = 0
                self.last_reset = now

            minute_ago = now - timedelta(minutes=1)
            self.requests_this_minute = [req_time for req_time in self.requests_this_minute if req_time > minute_ago]

            if len(self.requests_this_minute) >= self.requests_per_minute:
                oldest_request = min(self.requests_this_minute)
                wait_time = 61 - (now - oldest_request).total_seconds()
                return False, max(wait_time, 1.0)

            if self.tokens_this_minute + estimated_tokens > self.tokens_per_minute:
                wait_time = 61 - (now - self.last_reset).total_seconds()
                return False, max(wait_time, 1.0)

            return True, SAFE_DELAY

    def record_request(self, tokens_used: int) -> None:
        with self._lock:
            now = datetime.now()
            self.requests_this_minute.append(now)
            self.tokens_this_minute += tokens_used


def normalize_heading(line: str) -> str:
    line = re.sub(r"^\s*\d+(\.\d+)*\s+", "", line.strip())
    line = re.sub(r"\s+", " ", line)
    return line.strip()


def is_major_heading(line: str) -> bool:
    raw = line.strip()
    if not raw or len(raw) > 80:
        return False

    first_char = raw.lstrip()[0]
    if not (first_char.isupper() or first_char.isdigit()):
        return False

    if raw.endswith("."):
        return False

    normalized = normalize_heading(raw)
    if not normalized:
        return False

    words = normalized.split()
    if not (1 <= len(words) <= 4):
        return False

    letters = [char for char in normalized if char.isalpha()]
    if len(letters) < 4:
        return False

    lower_norm = normalized.lower()

    if any(keyword in lower_norm for keyword in SECTION_KEYWORDS):
        return True

    if re.match(r"^\d+(\.\d+)*\s+[A-Z][A-Za-z]+", raw):
        return True

    return False


def extract_sections_strict(text: str) -> List[Tuple[str, str]]:
    lines = text.splitlines()
    heading_positions: List[Tuple[int, str]] = []

    for index, line in enumerate(lines):
        if is_major_heading(line):
            heading_positions.append((index, normalize_heading(line)))

    if not heading_positions:
        return [("Full Document", text)]

    sections: List[Tuple[str, str]] = []
    first_heading_pos = heading_positions[0][0]
    if first_heading_pos > 10:
        front_matter = "\n".join(lines[:first_heading_pos]).strip()
        if len(front_matter) > 200:
            sections.append(("Front Matter", front_matter))

    for idx, (pos, title) in enumerate(heading_positions):
        end_pos = heading_positions[idx + 1][0] if idx + 1 < len(heading_positions) else len(lines)
        section_lines = lines[pos + 1 : end_pos]
        content = "\n".join(section_lines).strip()
        if len(content) < 150:
            continue
        sections.append((title, content))

    return sections


def map_to_canonical_strict(title: str) -> str:
    lower_title = title.lower()
    if "abstract" in lower_title:
        return "Abstract"
    if "introduction" in lower_title:
        return "Introduction"
    if "related work" in lower_title or "background" in lower_title or "preliminaries" in lower_title:
        return "Background & Related Work"
    if any(word in lower_title for word in ["method", "approach", "algorithm", "model", "architecture"]):
        return "Methodology"
    if any(word in lower_title for word in ["experiment", "experiments", "evaluation", "results", "analysis"]):
        return "Experiments & Results"
    if any(word in lower_title for word in ["discussion", "conclusion", "conclusions", "future work", "limitations"]):
        return "Discussion & Conclusion"
    if "reference" in lower_title or "bibliography" in lower_title:
        return "References"
    if "appendix" in lower_title or "appendices" in lower_title:
        return "Appendix"
    return "Other"


def filter_method_content(content: str) -> str:
    paragraphs = content.split("\n\n")
    filtered_paragraphs: List[str] = []

    method_keywords = [
        "architecture",
        "model",
        "layer",
        "attention",
        "embedding",
        "encoder",
        "decoder",
        "mechanism",
        "computation",
        "algorithm",
        "approach",
        "design",
        "structure",
        "dimension",
        "parameter",
        "component",
        "implementation",
        "equation",
        "formula",
        "self-attention",
        "multi-head",
        "position",
        "linear",
        "transformation",
    ]

    results_keywords = [
        "bleu",
        "score",
        "achieves",
        "outperforms",
        "compared",
        "baseline",
        "dataset",
        "evaluation",
        "test",
        "training time",
        "cost",
        "performance",
        "state-of-the-art",
        "surpassing",
        "better than",
        "improvement",
        "wmt",
        "translation task",
    ]

    for paragraph in paragraphs:
        lowered = paragraph.lower()
        method_score = sum(1 for keyword in method_keywords if keyword in lowered)
        results_score = sum(1 for keyword in results_keywords if keyword in lowered)

        if method_score > results_score and len(paragraph) > 50:
            filtered_paragraphs.append(paragraph)
        elif method_score > 0 and results_score == 0 and len(paragraph) > 100:
            filtered_paragraphs.append(paragraph)

    filtered_content = "\n\n".join(filtered_paragraphs)
    if len(filtered_content) < len(content) * 0.4:
        filtered_paragraphs = []
        for paragraph in paragraphs:
            lowered = paragraph.lower()
            results_score = sum(1 for keyword in results_keywords if keyword in lowered)
            if results_score == 0 and len(paragraph) > 100:
                filtered_paragraphs.append(paragraph)
        filtered_content = "\n\n".join(filtered_paragraphs)

    return filtered_content if filtered_content else content


def filter_results_content(content: str) -> str:
    paragraphs = content.split("\n\n")
    filtered_paragraphs: List[str] = []

    results_keywords = [
        "bleu",
        "accuracy",
        "f1",
        "score",
        "performance",
        "dataset",
        "benchmark",
        "achieves",
        "outperforms",
        "compared",
        "baseline",
        "state-of-the-art",
        "table",
        "figure",
        "evaluation",
        "test",
        "validation",
        "metric",
        "wmt",
        "translation",
        "parsing",
        "task",
        "training time",
        "efficiency",
        "surpassing",
        "better",
        "improvement",
        "english-german",
        "english-french",
    ]

    method_keywords = [
        "attention mechanism",
        "dot product",
        "softmax",
        "matrix multiplication",
        "architecture",
        "layer",
        "embedding",
        "dimension",
        "parameter",
        "formulation",
        "equation",
        "computation",
        "algorithm",
        "implementation",
        "encoder",
        "decoder",
        "multi-head",
        "self-attention",
        "positional",
    ]

    for paragraph in paragraphs:
        lowered = paragraph.lower()
        results_score = sum(1 for keyword in results_keywords if keyword in lowered)
        method_score = sum(1 for keyword in method_keywords if keyword in lowered)

        if results_score > method_score or results_score >= 2:
            filtered_paragraphs.append(paragraph)
        elif method_score == 0 and len(paragraph) > 100:
            filtered_paragraphs.append(paragraph)

    filtered_content = "\n\n".join(filtered_paragraphs)
    if len(filtered_content) < len(content) * 0.3:
        return content
    return filtered_content


def process_paper_sections_strict(text: str) -> List[Tuple[str, str]]:
    raw_sections = extract_sections_strict(text)
    canonical_sections: Dict[str, str] = {}

    for title, content in raw_sections:
        canonical = map_to_canonical_strict(title)
        if canonical in canonical_sections:
            canonical_sections[canonical] += f"\n\n--- {title} ---\n{content}"
        else:
            canonical_sections[canonical] = content

    desired_order = [
        "Abstract",
        "Introduction",
        "Background & Related Work",
        "Methodology",
        "Experiments & Results",
        "Discussion & Conclusion",
    ]

    final_sections: List[Tuple[str, str]] = []
    for section_name in desired_order:
        if section_name not in canonical_sections:
            continue
        content = canonical_sections[section_name].strip()
        if section_name == "Methodology":
            content = filter_method_content(content)
        elif section_name == "Experiments & Results":
            content = filter_results_content(content)
        if len(content) > 300:
            final_sections.append((section_name, content))

    return final_sections


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def create_section_specific_prompt_strict(title: str, content: str) -> List[Dict[str, str]]:
    max_content_chars = MAX_INPUT_CHARS - 700
    if len(content) > max_content_chars:
        content = content[:max_content_chars] + "..."

    lower_title = title.lower()
    if "abstract" in lower_title:
        system = (
            "You are an expert at summarizing research paper abstracts. "
            "Focus ONLY on: problem statement, proposed solution, significance. "
            "Do NOT mention specific performance numbers or experimental results."
        )
        user = (
            "Summarize this abstract in exactly 2-3 sentences covering:\n"
            "1. What problem does this paper solve?\n"
            "2. What is the proposed approach/method?\n"
            "3. What is the significance of this work?\n\n"
            "IGNORE: Specific BLEU scores, training times, or dataset results\n\n"
            "FORMAT: Respond as 2-3 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Abstract:\n{content}"
        )
    elif "introduction" in lower_title:
        system = (
            "You are an expert at summarizing research paper introductions. "
            "Focus on: motivation, problem context, gaps in existing work, contributions. "
            "Do NOT mention specific experimental results or performance metrics."
        )
        user = (
            "Summarize this introduction in exactly 3-4 sentences covering:\n"
            "1. What motivates this research?\n"
            "2. What problems exist with current approaches?\n"
            "3. What are this paper's main contributions?\n"
            "4. How does it differ from existing work?\n\n"
            "IGNORE: Specific numbers, BLEU scores, or experimental outcomes\n\n"
            "FORMAT: Respond as 3-4 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Introduction:\n{content}"
        )
    elif "background" in lower_title or "related work" in lower_title:
        system = (
            "You are an expert at summarizing background and related work sections. "
            "Focus on: domain context, historical approaches, prior methods, and their limitations. "
            "Avoid experimental results or implementation specifics."
        )
        user = (
            "Summarize this background/related work section in exactly 3-4 sentences covering:\n"
            "1. What broader context or domain does this work belong to?\n"
            "2. What major prior approaches or research directions exist?\n"
            "3. What limitations or gaps remain in existing work?\n"
            "4. How does this paper position itself relative to prior methods?\n\n"
            "IGNORE: Performance numbers, dataset results, implementation details, formulas\n\n"
            "FORMAT: Respond as 3-4 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Background / Related Work:\n{content}"
        )
    elif "method" in lower_title:
        system = (
            "You are an expert at summarizing research methodologies. "
            "Focus ONLY on: technical approach, architecture, algorithms, innovations. "
            "COMPLETELY IGNORE: performance results, BLEU scores, experimental outcomes, training costs."
        )
        user = (
            "Summarize this methodology in exactly 3-4 sentences covering:\n"
            "1. What is the core technical approach or architecture?\n"
            "2. What are the key components and how do they work?\n"
            "3. What makes this approach technically innovative?\n"
            "4. How does the method differ architecturally from existing approaches?\n\n"
            "STRICTLY IGNORE: Any mention of BLEU scores, performance comparisons, training time, experimental results, or dataset outcomes\n\n"
            "FORMAT: Respond as 3-4 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Methodology:\n{content}"
        )
    elif "experiment" in lower_title or "result" in lower_title:
        system = (
            "You are an expert at summarizing experimental results from research papers. "
            "Focus ONLY on: datasets, metrics, numerical results, comparisons, performance. "
            "IGNORE: technical implementation details, mathematical formulations, architecture."
        )
        user = (
            "Summarize these experimental results in exactly 3-4 sentences covering:\n"
            "1. What datasets/benchmarks were used for evaluation?\n"
            "2. What were the key performance metrics and numerical results?\n"
            "3. How did it compare to baseline/previous methods?\n"
            "4. What practical benefits were demonstrated (speed, efficiency, etc.)?\n\n"
            "FOCUS ON: Numbers, scores, dataset names, comparisons, performance gains\n"
            "IGNORE: Technical details, formulas, implementation specifics\n\n"
            "FORMAT: Respond as 3-4 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Results:\n{content}"
        )
    elif "discussion" in lower_title or "conclusion" in lower_title:
        system = (
            "You are an expert at summarizing research conclusions and discussions. "
            "Focus on: key findings, implications, limitations, future directions."
        )
        user = (
            "Summarize this conclusion/discussion in exactly 2-3 sentences covering:\n"
            "1. What are the main findings and their implications?\n"
            "2. What are the acknowledged limitations?\n"
            "3. What future research directions are suggested?\n\n"
            "FORMAT: Respond as 2-3 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Conclusion/Discussion:\n{content}"
        )
    else:
        system = "You summarize scientific text concisely."
        user = (
            "Summarize this section in 2-3 concise bullet points, each starting with '- '. No paragraph text.\n\n"
            f"Section:\n{content}"
        )

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def smart_chunk_content(content: str, max_chars: int = MAX_INPUT_CHARS) -> List[str]:
    if len(content) <= max_chars:
        return [content]

    paragraphs = [paragraph.strip() for paragraph in content.split("\n\n") if paragraph.strip()]
    chunks: List[str] = []
    current = ""

    for paragraph in paragraphs:
        if len(current) + len(paragraph) + 2 <= max_chars:
            current = f"{current}\n\n{paragraph}" if current else paragraph
        else:
            if current:
                chunks.append(current)
            if len(paragraph) <= max_chars:
                current = paragraph
            else:
                sentences = paragraph.split(". ")
                temp_chunk = ""
                for sentence in sentences:
                    addition = f". {sentence}" if temp_chunk else sentence
                    if len(temp_chunk) + len(addition) + 2 <= max_chars:
                        temp_chunk += addition
                    else:
                        if temp_chunk:
                            chunks.append(temp_chunk)
                        temp_chunk = sentence
                current = temp_chunk

    if current:
        chunks.append(current)

    return chunks


def select_chunks_for_summarization(
    chunks: List[str],
    max_chunks: int = MAX_CHUNKS_PER_SECTION,
    strategy: str = CHUNK_SELECTION_STRATEGY,
) -> List[Tuple[int, str]]:
    total = len(chunks)
    if total <= max_chunks:
        return list(enumerate(chunks))

    if strategy == "head":
        indices = list(range(max_chunks))
    elif strategy == "tail":
        indices = list(range(total - max_chunks, total))
    elif strategy == "random":
        indices = sorted(random.sample(range(total), max_chunks))
    else:  # spread
        step = total / float(max_chunks)
        indices = []
        for idx in range(max_chunks):
            candidate = int(idx * step)
            if candidate >= total:
                candidate = total - 1
            indices.append(candidate)
        indices = sorted(set(indices))
        while len(indices) < max_chunks:
            for candidate in range(total):
                if candidate not in indices:
                    indices.append(candidate)
                if len(indices) == max_chunks:
                    break
        indices = sorted(indices[:max_chunks])

    return [(index, chunks[index]) for index in indices]


class Summarizer:
    """High-level orchestrator for extracting and summarising paper sections."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        endpoint: str = "https://api.groq.com/openai/v1/chat/completions",
    ) -> None:
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.model = model or os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
        self.endpoint = endpoint or os.getenv("GROQ_URL", endpoint)
        self.rate_limiter = RateLimitTracker(REQUESTS_PER_MINUTE, TOKENS_PER_MINUTE)
        self._cache: Dict[str, Tuple[datetime, Dict[str, object]]] = {}
        self._cache_ttl = timedelta(hours=CACHE_TTL_HOURS)
        self._lock = threading.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.model and self.endpoint)

    def summarize_sections(
        self,
        arxiv_id: Optional[str] = None,
        pdf_url: Optional[str] = None,
        title: Optional[str] = None,
        existing_sections: Optional[List[Dict[str, object]]] = None,
        progress_callback: Optional[Callable[[str, str, bool, Optional[float], Optional[Dict[str, object]]], None]] = None,
    ) -> Dict[str, object]:
        def report(
            step: str,
            message: str,
            completed: bool = False,
            progress: Optional[float] = None,
            extra: Optional[Dict[str, object]] = None,
        ) -> None:
            if progress_callback:
                progress_callback(step, message, completed, progress, extra)

        if not self.is_configured:
            report("summary", "Section summarisation is not configured.", True, 0.0)
            return {"success": False, "message": "Groq API key or model is not configured."}

        cache_key = arxiv_id or pdf_url
        if not cache_key:
            report("summary", "An ArXiv ID or PDF URL is required for summarisation.", True, 0.0)
            return {"success": False, "message": "An ArXiv ID or PDF URL is required."}

        # Check DB cache first
        db = get_db_session()
        try:
            db_cached = db.query(SummaryCache).filter_by(cache_key=cache_key).first()
            if db_cached and datetime.now() < db_cached.expires_at:
                cached_payload = dict(db_cached.summary_result)
                cached_payload["success"] = True
                cached_payload["cached"] = True
                sections = cached_payload.get("sections", [])
                total_sections = len(sections)
                for index, section in enumerate(sections, start=1):
                    section_index = int(section.get("index", index)) if isinstance(section, dict) else index
                    report(
                        "summary",
                        f"Loaded cached summary for section {section_index}/{total_sections}: {section.get('title', 'Untitled')}",
                        index == total_sections,
                        100.0 if total_sections else None,
                        {
                            "section": {
                                "index": section_index,
                                "title": section.get("title"),
                                "summary": section.get("summary", ""),
                            }
                        },
                    )
                return cached_payload
            elif db_cached:
                # Expired
                db.delete(db_cached)
                db.commit()
        except Exception as exc:
            print(f"⚠️ Error checking DB summary cache: {exc}")
        finally:
            db.close()

        # Fall back to in-memory cache
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached and datetime.now() - cached[0] < self._cache_ttl:
                cached_payload = dict(cached[1])
                cached_payload["success"] = True
                cached_payload["cached"] = True
                sections = cached_payload.get("sections", [])
                total_sections = len(sections)
                for index, section in enumerate(sections, start=1):
                    section_index = int(section.get("index", index)) if isinstance(section, dict) else index
                    report(
                        "summary",
                        f"Loaded cached summary for section {section_index}/{total_sections}: {section.get('title', 'Untitled')}",
                        index == total_sections,
                        100.0 if total_sections else None,
                        {
                            "section": {
                                "index": section_index,
                                "title": section.get("title"),
                                "summary": section.get("summary", ""),
                            }
                        },
                    )
                return cached_payload

        try:
            paper_title, final_arxiv_id, pdf_url = self._resolve_paper_metadata(arxiv_id, pdf_url, title)
            report("summary", "Resolved paper metadata.", False, 5.0)
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ Metadata resolution error: {exc}")
            report("summary", "Could not find the paper. Please check the URL or arXiv ID and try again.", True, 0.0)
            return {"success": False, "message": "Could not find the paper. Please check the URL or arXiv ID and try again."}

        try:
            pdf_stream = self._download_pdf(pdf_url)
            report("summary", "Downloaded PDF.", False, 10.0)
            raw_text = self._extract_pdf_text(pdf_stream)
            report("summary", "Extracted text from PDF.", False, 15.0)
            cleaned_text = self._clean_text(raw_text)
            report("summary", "Prepared text for section detection.", False, 18.0)
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ PDF processing error: {exc}")
            report("summary", "Failed to download or read the PDF. The file may be unavailable or corrupted.", True, 0.0)
            return {"success": False, "message": "Failed to download or read the PDF. The file may be unavailable or corrupted."}

        sections = process_paper_sections_strict(cleaned_text)
        if not sections:
            # Fallback: summarise the full document as a single section
            report("summary", "Could not detect standard sections. Summarising the full document...", False, 20.0)
            sections = [("Full Document", cleaned_text)]

        reclaimed_sections: Dict[int, Dict[str, str]] = {}
        if existing_sections:
            for entry in existing_sections:
                try:
                    idx = int(entry.get("index"))
                except Exception:  # noqa: BLE001
                    continue
                summary_text = self._clean_summary_output(str(entry.get("summary", "")))
                if idx <= 0 or not summary_text:
                    continue
                reclaimed_sections[idx] = {
                    "title": entry.get("title", ""),
                    "summary": summary_text,
                }

        summaries: List[Dict[str, object]] = []
        total_sections = len(sections)
        base_progress = 20.0
        per_section = 80.0 / total_sections if total_sections else 80.0
        report("summary", f"Detected {total_sections} sections. Starting summarisation...", False, base_progress)

        for section_index, (section_title, section_content) in enumerate(sections, start=1):
            if section_index in reclaimed_sections:
                reused_summary = reclaimed_sections[section_index]["summary"]
                summaries.append({"title": section_title, "summary": reused_summary, "index": section_index})
                report(
                    "summary",
                    f"Reusing summary for section {section_index}/{total_sections}: {section_title}",
                    False,
                    base_progress + per_section * section_index,
                    {"section": {"index": section_index, "title": section_title, "summary": reused_summary}},
                )
                continue

            current_progress = base_progress + per_section * (section_index - 1)
            report(
                "summary",
                f"Summarising section {section_index}/{total_sections}: {section_title}",
                False,
                current_progress,
            )
            summary_result = self._summarize_section(section_title, section_content)
            if summary_result["success"] and summary_result.get("summary"):
                section_summary = summary_result["summary"]
                summaries.append({"title": section_title, "summary": section_summary, "index": section_index})
                report(
                    "summary",
                    f"Completed section {section_index}/{total_sections}: {section_title}",
                    False,
                    base_progress + per_section * section_index,
                    {"section": {"index": section_index, "title": section_title, "summary": section_summary}},
                )
            else:
                # If any section fails, continue but record minimal info
                failure_reason = summary_result.get("message", "")
                print(f"⚠️ Section summary failed ({section_title}): {failure_reason}")
                friendly_msg = "This section could not be summarised at this time. Try again later."
                summaries.append(
                    {
                        "title": section_title,
                        "summary": friendly_msg,
                        "index": section_index,
                    }
                )
                report(
                    "summary",
                    f"Failed to summarise section {section_index}/{total_sections}: {section_title}",
                    False,
                    base_progress + per_section * section_index,
                    {
                        "section": {
                            "index": section_index,
                            "title": section_title,
                            "summary": friendly_msg,
                        }
                    },
                )

        payload: Dict[str, object] = {
            "success": True,
            "paper_title": paper_title,
            "arxiv_id": final_arxiv_id,
            "sections": summaries,
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "cache_key": cache_key,
        }

        with self._lock:
            self._cache[cache_key] = (datetime.now(), payload)

        # Persist to DB
        db = get_db_session()
        try:
            existing = db.query(SummaryCache).filter_by(cache_key=cache_key).first()
            if existing:
                existing.summary_result = payload
                existing.expires_at = datetime.now() + self._cache_ttl
            else:
                db.add(SummaryCache(
                    cache_key=cache_key,
                    summary_result=payload,
                    expires_at=datetime.now() + self._cache_ttl,
                ))
            db.commit()
        except Exception as exc:
            db.rollback()
            print(f"⚠️ Error writing summary to DB cache: {exc}")
        finally:
            db.close()

        report("summary", "Section summarisation complete.", True, 100.0)
        return payload

    def _resolve_paper_metadata(
        self,
        arxiv_id: Optional[str],
        pdf_url: Optional[str],
        title: Optional[str]
    ) -> Tuple[str, Optional[str], str]:
        clean_id = None
        if arxiv_id:
            clean_id = arxiv_id.split("/")[-1]
            clean_id = clean_id.replace(".pdf", "")
            clean_id = re.sub(r"v\d+$", "", clean_id)

        if not pdf_url:
            if not clean_id:
                raise ValueError("ArXiv ID is required when no PDF URL is provided.")
            search = arxiv.Search(id_list=[clean_id])
            results = list(search.results())
            if not results:
                raise ValueError(f"No ArXiv paper found for ID {clean_id}.")
            paper = results[0]
            resolved_url = str(paper.pdf_url)
            # Ensure HTTPS for arxiv URLs
            if resolved_url.startswith("http://arxiv.org"):
                resolved_url = resolved_url.replace("http://", "https://", 1)
            print(f"📄 Resolved ArXiv paper: {paper.title} -> {resolved_url}")
            return paper.title, clean_id, resolved_url

        # Ensure pdf_url is a plain string
        resolved_url = str(pdf_url)
        # Ensure HTTPS for arxiv URLs
        if resolved_url.startswith("http://arxiv.org"):
            resolved_url = resolved_url.replace("http://", "https://", 1)
        resolved_title = title or "Unknown Title"
        print(f"📄 Using provided PDF URL: {resolved_url}")
        return resolved_title, clean_id, resolved_url

    def _download_pdf(self, url: str) -> io.BytesIO:
        # If the URL is a local file path, read it directly from disk
        if os.path.isabs(url) and os.path.exists(url):
            print(f"📂 Reading PDF from local path: {url}")
            with open(url, "rb") as f:
                return io.BytesIO(f.read())

        print(f"🌐 Downloading PDF from URL: {url}")
        response = requests.get(str(url), timeout=45)
        response.raise_for_status()
        return io.BytesIO(response.content)

    def _extract_pdf_text(self, pdf_stream: io.BytesIO) -> str:
        with fitz.open(stream=pdf_stream, filetype="pdf") as doc:
            pages = [page.get_text("text") for page in doc]
        return "\n".join(pages)

    def _clean_text(self, text: str) -> str:
        cleaned = re.sub(r"\r", "\n", text)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        cleaned = re.sub(r"[ \t]+$", "", cleaned, flags=re.MULTILINE)
        return cleaned

    def _clean_summary_output(self, text: str) -> str:
        if not text:
            return ""

        cleaned = text.strip()
        cleaned = (
            cleaned.replace("’", "'")
            .replace("“", '"')
            .replace("”", '"')
            .replace("–", "-")
        )
        cleaned = SUMMARY_PREFACE_PATTERN.sub("", cleaned).strip()

        lines = [line.strip() for line in cleaned.splitlines()]
        while lines and not lines[0]:
            lines.pop(0)

        while lines and SUMMARY_PREFACE_LINE_PATTERN.match(lines[0]):
            lines.pop(0)
            while lines and not lines[0]:
                lines.pop(0)

        cleaned = "\n".join(lines).strip()
        cleaned = re.sub(r"^(?:summary|overview|in summary)\s*:\s*", "", cleaned, flags=re.IGNORECASE).strip()
        return cleaned

    def _summarize_section(self, title: str, content: str) -> Dict[str, object]:
        chunks = smart_chunk_content(content)
        summaries: List[str] = []

        if len(chunks) == 1:
            prompt = create_section_specific_prompt_strict(title, chunks[0])
            return self._call_groq_api(prompt, title)

        selected_chunks = select_chunks_for_summarization(chunks)
        successful_responses: List[Dict[str, object]] = []
        for original_index, chunk in selected_chunks:
            prompt = create_section_specific_prompt_strict(f"{title} (part {original_index + 1})", chunk)
            result = self._call_groq_api(prompt, f"{title} chunk {original_index + 1}")
            if result["success"] and result.get("summary"):
                summaries.append(result["summary"])
                successful_responses.append(result)

        if not summaries:
            return {"success": False, "message": "All chunk requests failed."}

        if len(summaries) == 1:
            return successful_responses[0]

        combined = "\n\n".join(f"- {summary}" for summary in summaries)
        combine_prompt = [
            {
                "role": "system",
                "content": (
                    "You are summarizing a section of a scientific paper based on partial summaries. "
                    "Merge the partial summaries into one coherent description without adding new information."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Section title: {title}\n\n"
                    "Here are partial summaries of different parts of this section:\n\n"
                    f"{combined}\n\n"
                    "Write a precise 4-6 bullet point summary that best represents the entire section. Each bullet should start with '- '."
                ),
            },
        ]
        return self._call_groq_api(combine_prompt, f"{title} (combined)")

    def _call_groq_api(self, messages: List[Dict[str, str]], section_name: str) -> Dict[str, object]:
        total_text = " ".join(message["content"] for message in messages)
        estimated_input_tokens = estimate_tokens(total_text)
        estimated_total_tokens = estimated_input_tokens + MAX_TOKENS_PER_REQUEST

        for attempt in range(MAX_RETRIES):
            can_proceed, wait_time = self.rate_limiter.can_make_request(estimated_total_tokens)
            if not can_proceed:
                time.sleep(wait_time)
                continue

            if attempt == 0:
                time.sleep(SAFE_DELAY)

            try:
                response = requests.post(
                    self.endpoint,
                    json={
                        "model": self.model,
                        "messages": messages,
                        "max_tokens": MAX_TOKENS_PER_REQUEST,
                        "temperature": 0.3,
                        "top_p": 0.9,
                    },
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    timeout=45,
                )

                if response.status_code == 200:
                    result = response.json()
                    choice = result["choices"][0]
                    raw_content = choice["message"]["content"]

                    # If the LLM ran out of tokens, trim to the last
                    # complete sentence so we never return a half-sentence.
                    if choice.get("finish_reason") == "length" and raw_content:
                        raw_content = raw_content.rstrip()
                        if raw_content and raw_content[-1] not in ".?!":
                            last_end = max(
                                raw_content.rfind(". "),
                                raw_content.rfind(".\n"),
                                raw_content.rfind("? "),
                                raw_content.rfind("! "),
                            )
                            if last_end != -1:
                                raw_content = raw_content[: last_end + 1]

                    content = self._clean_summary_output(raw_content)
                    self.rate_limiter.record_request(estimated_total_tokens)
                    return {"success": True, "summary": content}

                if response.status_code == 429:
                    backoff_delay = BURST_DELAY * (2 ** attempt)
                    time.sleep(backoff_delay)
                    continue

                if response.status_code in {500, 502, 503, 504}:
                    time.sleep(2.0 * (attempt + 1))
                    continue

                error_text = response.text[:150] if response.text else "No details"
                print(f"⚠️ Groq API error {response.status_code}: {error_text}")
                return {
                    "success": False,
                    "message": "The summarisation service is temporarily unavailable. Please try again.",
                }

            except requests.exceptions.Timeout:
                if attempt == MAX_RETRIES - 1:
                    return {"success": False, "message": "Request timed out"}
                time.sleep(3.0 * (attempt + 1))
            except requests.exceptions.RequestException as exc:  # noqa: BLE001
                print(f"⚠️ Network error during summarisation: {exc}")
                if attempt == MAX_RETRIES - 1:
                    return {"success": False, "message": "Network error while contacting the summarisation service. Please check your connection and try again."}
                time.sleep(2.0 * (attempt + 1))
            except Exception as exc:  # noqa: BLE001
                print(f"⚠️ Unexpected summarisation error: {exc}")
                return {"success": False, "message": "An unexpected error occurred during summarisation. Please try again."}

        return {"success": False, "message": "Maximum retries exceeded"}
