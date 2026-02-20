"""
Summary Evaluation Script
=========================
For each section of a paper (Abstract, Introduction, Method, etc.):
  - Reference  = the actual extracted section text from the PDF
  - Hypothesis = the generated bullet-point summary of that section

Metrics: ROUGE-1/2/L  |  BLEU-1-4  |  BERTScore (distilBERT)

Usage:
    python evaluate_summaries.py                        # 3 papers from CSV
    python evaluate_summaries.py --papers 5             # 5 papers from CSV
    python evaluate_summaries.py --arxiv 1706.03762     # single paper
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import textwrap
from typing import Dict, List, Optional, Tuple

import pandas as pd

# ── auto-install evaluation deps if missing ──────────────────────────────────
def _ensure(packages: List[str]) -> None:
    import importlib
    for pkg in packages:
        mod = pkg.split("[")[0].replace("-", "_")
        if importlib.util.find_spec(mod) is None:
            print(f"[setup] Installing {pkg} ...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", pkg, "-q"])

_ensure(["rouge-score", "bert-score", "nltk"])

import nltk
from nltk.translate.bleu_score import sentence_bleu, SmoothingFunction
nltk.download("punkt",     quiet=True)
nltk.download("punkt_tab", quiet=True)

from rouge_score import rouge_scorer
from bert_score import score as bert_score_fn

# ── project imports ───────────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))
from dotenv import load_dotenv
load_dotenv()

from app_core.services.summarizer import (
    Summarizer,
    process_paper_sections_strict,
)

# ── console colours ───────────────────────────────────────────────────────────
BOLD   = "\033[1m"
CYAN   = "\033[96m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
RESET  = "\033[0m"
SEP    = "─" * 72

# BERTScore uses DistilBERT which has a 512-token limit (~2000 chars).
# Truncate the reference section text so it fits cleanly.
MAX_REF_CHARS = 1800

ARXIV_ID_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)


# ── helpers ───────────────────────────────────────────────────────────────────
def extract_arxiv_id(pdf_url: str) -> Optional[str]:
    m = ARXIV_ID_RE.search(pdf_url)
    if m:
        return re.sub(r"v\d+$", "", m.group(1))
    return None


def bullets_to_plain(summary: str) -> str:
    """Strip bullet markers and join lines into one flat string."""
    lines = [l.lstrip("-*\u2022 ").strip() for l in summary.splitlines() if l.strip()]
    return " ".join(lines)


def truncate_ref(text: str) -> str:
    """Truncate reference to BERTScore token limit."""
    return text[:MAX_REF_CHARS] if len(text) > MAX_REF_CHARS else text


# ── metrics ───────────────────────────────────────────────────────────────────
def compute_rouge(reference: str, hypothesis: str) -> Dict[str, float]:
    scorer = rouge_scorer.RougeScorer(["rouge1", "rouge2", "rougeL"], use_stemmer=True)
    scores = scorer.score(reference, hypothesis)
    return {k: round(v.fmeasure, 4) for k, v in scores.items()}


def compute_bleu(reference: str, hypothesis: str) -> Dict[str, float]:
    from nltk.tokenize import word_tokenize
    ref_tokens = word_tokenize(reference.lower())
    hyp_tokens = word_tokenize(hypothesis.lower())
    smooth = SmoothingFunction().method1
    results = {}
    for n in (1, 2, 3, 4):
        weights = tuple(1.0 / n if i < n else 0.0 for i in range(4))
        results[f"bleu-{n}"] = round(
            sentence_bleu([ref_tokens], hyp_tokens, weights=weights, smoothing_function=smooth), 4
        )
    return results


def compute_bertscore(reference: str, hypothesis: str) -> Dict[str, float]:
    P, R, F = bert_score_fn(
        [hypothesis], [truncate_ref(reference)],
        lang="en",
        model_type="distilbert-base-uncased",
        verbose=False,
    )
    return {
        "bertscore_P":  round(P.mean().item(), 4),
        "bertscore_R":  round(R.mean().item(), 4),
        "bertscore_F1": round(F.mean().item(), 4),
    }


# ── display ───────────────────────────────────────────────────────────────────
def colour_score(value: float, low: float = 0.10, mid: float = 0.25) -> str:
    if value >= mid:
        return f"{GREEN}{value:.4f}{RESET}"
    if value >= low:
        return f"{YELLOW}{value:.4f}{RESET}"
    return f"{RED}{value:.4f}{RESET}"


def print_section_results(
    section_title: str,
    rouge: Dict[str, float],
    bleu:  Dict[str, float],
    bert:  Dict[str, float],
    ref_chars: int,
    hyp_chars: int,
) -> None:
    print(f"\n  {BOLD}{CYAN}[ {section_title} ]{RESET}  "
          f"(ref {ref_chars} chars → summary {hyp_chars} chars, "
          f"compression {hyp_chars/ref_chars*100:.1f}%)")

    print(f"    {BOLD}ROUGE (F1){RESET}")
    for k, v in rouge.items():
        bar = "█" * int(v * 40)
        print(f"      {k.upper():<10}  {colour_score(v)}   {bar}")

    print(f"    {BOLD}BLEU{RESET}")
    for k, v in bleu.items():
        bar = "█" * int(v * 40)
        print(f"      {k.upper():<10}  {colour_score(v)}   {bar}")

    print(f"    {BOLD}BERTScore{RESET}")
    for k, v in bert.items():
        bar = "█" * int(v * 40)
        print(f"      {k:<16}  {colour_score(v, low=0.80, mid=0.88)}   {bar}")


def print_paper_aggregate(
    title: str, arxiv_id: str,
    s_rouges: List[Dict], s_bleus: List[Dict], s_berts: List[Dict],
) -> None:
    import statistics
    def avg(lst, key): return round(statistics.mean(d[key] for d in lst), 4)

    print(f"\n{SEP}")
    print(f"{BOLD}PAPER AVERAGE — {RESET}{textwrap.shorten(title, 55)}  ({arxiv_id})")
    print(f"  {len(s_rouges)} sections evaluated")
    print(SEP)

    print(f"\n  {BOLD}ROUGE (F1){RESET}")
    for k in ["rouge1", "rouge2", "rougeL"]:
        v = avg(s_rouges, k)
        bar = "█" * int(v * 40)
        print(f"    {k.upper():<10}  {colour_score(v)}   {bar}")

    print(f"\n  {BOLD}BLEU{RESET}")
    for k in ["bleu-1", "bleu-2", "bleu-3", "bleu-4"]:
        v = avg(s_bleus, k)
        bar = "█" * int(v * 40)
        print(f"    {k.upper():<10}  {colour_score(v)}   {bar}")

    print(f"\n  {BOLD}BERTScore (distilBERT){RESET}")
    for k in ["bertscore_P", "bertscore_R", "bertscore_F1"]:
        v = avg(s_berts, k)
        bar = "█" * int(v * 40)
        print(f"    {k:<16}  {colour_score(v, low=0.80, mid=0.88)}   {bar}")
    print()


def print_grand_aggregate(
    grand_rouge: List[Dict], grand_bleu: List[Dict], grand_bert: List[Dict],
    n_papers: int,
) -> None:
    import statistics
    def avg(lst, key): return round(statistics.mean(d[key] for d in lst), 4)

    print(f"\n{'='*72}")
    print(f"{BOLD}{CYAN}GRAND AVERAGE — {n_papers} papers, {len(grand_rouge)} total sections{RESET}")
    print(f"{'='*72}")

    print(f"\n  {BOLD}ROUGE (F1){RESET}")
    for k in ["rouge1", "rouge2", "rougeL"]:
        v = avg(grand_rouge, k)
        print(f"    {k.upper():<10}  {colour_score(v)}")

    print(f"\n  {BOLD}BLEU{RESET}")
    for k in ["bleu-1", "bleu-2", "bleu-3", "bleu-4"]:
        v = avg(grand_bleu, k)
        print(f"    {k.upper():<10}  {colour_score(v)}")

    print(f"\n  {BOLD}BERTScore{RESET}")
    for k in ["bertscore_P", "bertscore_R", "bertscore_F1"]:
        v = avg(grand_bert, k)
        print(f"    {k:<16}  {colour_score(v, low=0.80, mid=0.88)}")
    print()


# ── core: evaluate one paper section-by-section ───────────────────────────────
def evaluate_paper(
    summarizer: Summarizer,
    arxiv_id: str,
    pdf_url: Optional[str],
    title: str,
) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    """Returns (s_rouges, s_bleus, s_berts) — one entry per evaluated section."""

    # 1. resolve metadata + download + extract text
    print("  → Resolving metadata & downloading PDF ...")
    try:
        _, _, resolved_pdf_url = summarizer._resolve_paper_metadata(arxiv_id, pdf_url, title)
    except Exception as exc:
        print(f"  {RED}[error]{RESET} Metadata: {exc}")
        return [], [], []

    try:
        pdf_stream   = summarizer._download_pdf(resolved_pdf_url)
        raw_text     = summarizer._extract_pdf_text(pdf_stream)
        cleaned_text = summarizer._clean_text(raw_text)
    except Exception as exc:
        print(f"  {RED}[error]{RESET} PDF: {exc}")
        return [], [], []

    # 2. split into sections  →  [(section_title, raw_section_text), ...]
    sections: List[Tuple[str, str]] = process_paper_sections_strict(cleaned_text)
    if not sections:
        print(f"  {YELLOW}[skip]{RESET} No sections detected.")
        return [], [], []

    print(f"  → {len(sections)} sections: {', '.join(t for t, _ in sections)}")

    s_rouges, s_bleus, s_berts = [], [], []

    for sec_title, sec_raw_text in sections:
        print(f"  → Summarising '{sec_title}' ...")

        # 3. generate summary via LLM
        result = summarizer._summarize_section(sec_title, sec_raw_text)
        if not result.get("success") or not result.get("summary"):
            print(f"    {YELLOW}[skip]{RESET} No output for '{sec_title}'.")
            continue

        hypothesis = bullets_to_plain(
            summarizer._clean_summary_output(str(result["summary"]))
        )
        reference = sec_raw_text.strip()

        if not hypothesis or not reference:
            continue

        # 4. compute metrics
        rouge = compute_rouge(reference, hypothesis)
        bleu  = compute_bleu(reference, hypothesis)
        bert  = compute_bertscore(reference, hypothesis)

        s_rouges.append(rouge)
        s_bleus.append(bleu)
        s_berts.append(bert)

        print_section_results(
            sec_title, rouge, bleu, bert,
            ref_chars=len(reference),
            hyp_chars=len(hypothesis),
        )

    return s_rouges, s_bleus, s_berts


# ── main ──────────────────────────────────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate: section summary vs. actual section text"
    )
    parser.add_argument("--papers", type=int, default=3,
                        help="Number of papers from CSV (default: 3)")
    parser.add_argument("--arxiv",  type=str, default=None,
                        help="Evaluate a single arXiv ID")
    args = parser.parse_args()

    summarizer = Summarizer()
    if not summarizer.is_configured:
        print(f"{RED}[error]{RESET} GROQ_API_KEY not set in backend/.env")
        sys.exit(1)

    # build list of papers to evaluate
    papers: List[dict] = []
    if args.arxiv:
        papers.append({"arxiv_id": args.arxiv, "title": args.arxiv, "pdf_url": None})
    else:
        csv_path = os.path.join(os.path.dirname(__file__), "papers_enhanced.csv")
        df = pd.read_csv(csv_path)
        for _, row in df.dropna(subset=["pdf_url"]).head(args.papers * 3).iterrows():
            aid = extract_arxiv_id(str(row.get("pdf_url", "")))
            if aid:
                papers.append({
                    "arxiv_id": aid,
                    "title":    str(row.get("title", aid)),
                    "pdf_url":  str(row["pdf_url"]),
                })
            if len(papers) >= args.papers:
                break

    if not papers:
        print(f"{RED}[error]{RESET} No valid papers found.")
        sys.exit(1)

    print(f"\n{BOLD}Summary Evaluation{RESET}")
    print(f"Reference  : actual extracted section text from PDF")
    print(f"Hypothesis : generated LLM bullet-point summary")
    print(f"Metrics    : ROUGE-1/2/L  •  BLEU-1–4  •  BERTScore (distilBERT)")
    print(f"Papers     : {len(papers)}\n")

    grand_rouge, grand_bleu, grand_bert = [], [], []
    evaluated = 0

    for i, paper in enumerate(papers, start=1):
        arxiv_id = paper["arxiv_id"]
        title    = paper["title"]
        pdf_url  = paper.get("pdf_url") or None

        print(f"\n[{i}/{len(papers)}] {textwrap.shorten(title, 70)}  ({arxiv_id})")

        s_rouges, s_bleus, s_berts = evaluate_paper(
            summarizer, arxiv_id, pdf_url, title
        )

        if not s_rouges:
            print(f"  {YELLOW}[skip]{RESET} No sections evaluated.\n")
            continue

        evaluated += 1
        grand_rouge.extend(s_rouges)
        grand_bleu.extend(s_bleus)
        grand_bert.extend(s_berts)

        print_paper_aggregate(title, arxiv_id, s_rouges, s_bleus, s_berts)

    if evaluated > 1 and grand_rouge:
        print_grand_aggregate(grand_rouge, grand_bleu, grand_bert, evaluated)

    print(f"{BOLD}Done.{RESET}\n")


if __name__ == "__main__":
    main()
