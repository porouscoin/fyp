import os
import re
import requests
import arxiv
import pandas as pd
import numpy as np
from datetime import datetime
from collections import Counter

from pdfminer.high_level import extract_text
from gensim import corpora, models
import nltk
import spacy
from nltk.corpus import stopwords
from nltk.tokenize import sent_tokenize, word_tokenize
from sentence_transformers import SentenceTransformer
from transformers import AutoTokenizer

from sklearn.metrics.pairwise import cosine_similarity
from sklearn.cluster import KMeans
from sklearn.manifold import TSNE
import matplotlib.pyplot as plt
from wordcloud import WordCloud

from dotenv import load_dotenv
load_dotenv()

from app_core.database import init_db, get_db_session
from app_core.models import Paper

# Download required NLTK data
nltk.download("stopwords", quiet=True)
nltk.download("punkt", quiet=True)
nltk.download("wordnet", quiet=True)
nltk.download("averaged_perceptron_tagger", quiet=True)

# Load spaCy model
try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    print("Installing spaCy English model...")
    os.system("python -m spacy download en_core_web_sm")
    nlp = spacy.load("en_core_web_sm")

stop_words = set(stopwords.words("english"))
os.makedirs("pdfs", exist_ok=True)

# Enhanced Text Preprocessing Functions
def remove_pdf_artifacts(text):
    """Remove common PDF extraction artifacts and noise"""
    text = re.sub(r'\b\d+\b\s*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\d+\s*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', '', text)
    text = re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', '', text)
    text = re.sub(r'(Figure|Fig\.?|Table|Tbl\.?)\s*\d+[:\.]?.*?(?=\n|\.|,)', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\(\d+\)', '', text)
    text = re.sub(r'Equation\s*\(\d+\)', '', text, flags=re.IGNORECASE)
    text = re.sub(r'[\\$]+[^\\$]*[\\$]+', '', text)
    text = re.sub(r'\b[a-zA-Z]\s*=\s*[0-9\.]+\b', '', text)
    text = re.sub(r'\[[\d,\s\-]+\]', '', text)
    text = re.sub(r'\([^)]\d{4}[^)]\)', '', text)
    text = re.sub(r'^\s*\d+\.?\s*[A-Z\s]+$', '', text, flags=re.MULTILINE)
    text = re.sub(r'\bREFERENCES?\b.*$', '', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'\bBIBLIOGRAPHY\b.*$', '', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'\bACKNOWLEDGMENTS?\b.*$', '', text, flags=re.IGNORECASE | re.DOTALL)
    return text

def normalize_whitespace(text):
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'[.]{3,}', '...', text)
    text = re.sub(r'[-]{2,}', '--', text)
    text = re.sub(r'([a-z])-\s+([a-z])', r'\1\2', text)
    return text.strip()

def preserve_scientific_terms(text):
    scientific_terms = [
        'NLP', 'ML', 'AI', 'CNN', 'RNN', 'LSTM', 'GRU', 'BERT', 'GPT', 
        'API', 'URL', 'HTTP', 'JSON', 'XML', 'CSV', 'PDF', 'GPU', 'CPU',
        'BLEU', 'ROUGE', 'F1', 'IoU', 'mAP', 'SOTA', 'SVM', 'KNN',
        'LLM', 'CLM', 'MLM', 'QA', 'NER', 'POS', 'ASR', 'TTS'
    ]
    term_mapping = {}
    for i, term in enumerate(scientific_terms):
        if term in text:
            placeholder = f"SCITERM{i}PLACEHOLDER"
            term_mapping[placeholder] = term
            text = text.replace(term, placeholder)
    return text, term_mapping

def restore_scientific_terms(text, term_mapping):
    for placeholder, original_term in term_mapping.items():
        text = text.replace(placeholder, original_term)
    return text

def intelligent_sentence_filtering(sentences):
    filtered_sentences = []
    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence.split()) < 4:
            continue
        words = word_tokenize(sentence.lower())
        non_stop_words = [w for w in words if w not in stop_words and w.isalpha()]
        if len(non_stop_words) / len(words) < 0.3:
            continue
        if re.search(r'[\d\W]{10,}', sentence):
            continue
        generic_patterns = [
            r'in this paper', r'we present', r'we propose', r'this work',
            r'our approach', r'experimental results show', r'we evaluate'
        ]
        if any(re.search(pattern, sentence.lower()) for pattern in generic_patterns):
            if len(sentence.split()) < 8:
                continue
        filtered_sentences.append(sentence)
    return filtered_sentences

def advanced_preprocessing(text):
    text = remove_pdf_artifacts(text)
    text, term_mapping = preserve_scientific_terms(text)
    text = normalize_whitespace(text)
    sentences = sent_tokenize(text)
    sentences = intelligent_sentence_filtering(sentences)
    processed_text = ' '.join(sentences)
    processed_text = restore_scientific_terms(processed_text, term_mapping)
    return processed_text

def create_semantic_chunks(text, max_tokens=400):
    sentences = sent_tokenize(text)
    chunks, current_chunk, current_tokens = [], [], 0
    for sentence in sentences:
        sentence_tokens = len(sentence.split()) * 1.3
        if current_tokens + sentence_tokens > max_tokens and current_chunk:
            chunks.append(' '.join(current_chunk))
            if len(current_chunk) > 1:
                current_chunk = [current_chunk[-1], sentence]
                current_tokens = len(current_chunk[-1].split()) * 1.3 + sentence_tokens
            else:
                current_chunk = [sentence]
                current_tokens = sentence_tokens
        else:
            current_chunk.append(sentence)
            current_tokens += sentence_tokens
    if current_chunk:
        chunks.append(' '.join(current_chunk))
    return chunks

def lemmatize_text(text):
    doc = nlp(text)
    lemmatized_tokens = []
    for token in doc:
        if (token.text.isupper() and len(token.text) > 1) or \
           token.pos_ == 'PROPN' or \
           token.like_num or \
           token.is_alpha is False:
            lemmatized_tokens.append(token.text)
        else:
            lemmatized_tokens.append(token.lemma_.lower())
    return ' '.join(lemmatized_tokens)

def fetch_papers_by_month(query="cat:cs.CL", start_year=2024, end_year=2025, batch_size=50):
    client = arxiv.Client(page_size=batch_size, delay_seconds=3)
    papers = []
    for year in range(start_year, end_year + 1):
        for month in range(1, 13):
            if year == datetime.now().year and month > datetime.now().month:
                break
            start_date = f"{year}{month:02d}010000"
            end_date = f"{year + (month == 12)}{(month % 12) + 1:02d}010000"
            search = arxiv.Search(
                query=f"{query} AND submittedDate:[{start_date} TO {end_date}]",
                sort_by=arxiv.SortCriterion.SubmittedDate,
                max_results=batch_size
            )
            results = list(client.results(search))
            papers.extend(results)
            print(f"📥 {year}-{month:02d}: {len(results)} papers")
    return papers

def preprocess_for_lda(text):
    text, term_mapping = preserve_scientific_terms(text)
    tokens = word_tokenize(text.lower())
    tokens = [w for w in tokens if w.isalpha() and len(w) > 2 and w not in stop_words]
    doc = nlp(' '.join(tokens))
    tokens = [token.lemma_ for token in doc if token.is_alpha and not token.is_stop]
    return tokens

def prepare_data():
    print("🔄 Starting data preparation...")
    
    # Step 1: Fetch papers
    papers = fetch_papers_by_month(start_year=2024, end_year=2025, batch_size=1)
    print(f"\n✅ Total fetched: {len(papers)} papers.")

    # Step 2: Preprocessing
    print("\n🔄 Downloading PDFs and applying enhanced preprocessing...")

    documents, metadata = [], []
    sbert_model = SentenceTransformer("all-MiniLM-L6-v2")

    for i, paper in enumerate(papers, 1):
        try:
            pdf_filename = os.path.join("pdfs", f"paper_{i}.pdf")
            if not os.path.exists(pdf_filename):
                response = requests.get(paper.pdf_url, timeout=30)
                with open(pdf_filename, "wb") as f:
                    f.write(response.content)
            raw_text = extract_text(pdf_filename)
            preprocessed_text = advanced_preprocessing(raw_text)
            documents.append(preprocessed_text)
            metadata.append({
                "id": i,
                "title": paper.title,
                "authors": [a.name for a in paper.authors],
                "published": paper.published,
                "pdf_url": paper.pdf_url,
                "cleaned_text": preprocessed_text
            })
            print(f"[{i}] {paper.title} ✅")
        except Exception as e:
            print(f"[{i}] Failed: {paper.title} ❌ {e}")

    print(f"\n✅ Processed {len(documents)} papers with enhanced preprocessing.")

    # Step 3: LDA
    print("\n🔄 Performing LDA topic modeling...")
    texts = [preprocess_for_lda(doc) for doc in documents]
    dictionary = corpora.Dictionary(texts)
    dictionary.filter_extremes(no_below=3, no_above=0.7)
    corpus = [dictionary.doc2bow(text) for text in texts]

    lda_model = models.LdaModel(
        corpus,
        num_topics=8,
        id2word=dictionary,
        passes=15,
        alpha='auto',
        eta='auto'
    )

    print("\n🔝 Extracted Topics:")
    for idx, topic in lda_model.print_topics(num_words=10):
        print(f"Topic {idx}: {topic}")

    # Step 4: Embeddings
    print("\n🔄 Generating enhanced semantic embeddings...")

    paper_embeddings = []
    chunk_info = []

    for i, text in enumerate(documents):
        chunks = create_semantic_chunks(text, max_tokens=400)
        if not chunks:
            chunks = [text[:2000]]
        chunk_embeds = sbert_model.encode(chunks, convert_to_tensor=True, show_progress_bar=False)
        weights = np.array([1.0 / (j + 1) for j in range(len(chunks))])
        weights = weights / weights.sum()
        weighted_embed = np.average(chunk_embeds.cpu().numpy(), axis=0, weights=weights)
        paper_embeddings.append(weighted_embed)
        chunk_info.append({'paper_id': i, 'num_chunks': len(chunks), 'total_chars': len(text)})
        print(f"[{i+1}] {len(chunks)} chunks, {len(text)} chars processed.")

    embeddings = np.vstack(paper_embeddings)
    print(f"✅ Created {len(embeddings)} enhanced paper embeddings.")

    # Step 5: Save to PostgreSQL
    print("\n🔄 Saving to PostgreSQL database...")
    init_db()
    db = get_db_session()
    try:
        for i, meta in enumerate(metadata):
            arxiv_id = None
            pdf_url = meta.get("pdf_url")
            if pdf_url and isinstance(pdf_url, str) and "arxiv.org" in pdf_url:
                arxiv_id = pdf_url.split("/")[-1].replace(".pdf", "")
                arxiv_id = re.sub(r"v\d+$", "", arxiv_id)

            # Skip if already in DB
            if arxiv_id:
                existing = db.query(Paper).filter_by(arxiv_id=arxiv_id, source="main").first()
                if existing:
                    print(f"  ⏭️  Skipping duplicate: {meta['title'][:60]}")
                    continue

            paper = Paper(
                arxiv_id=arxiv_id,
                title=str(meta["title"]),
                authors=meta["authors"] if isinstance(meta["authors"], list) else [],
                published=meta.get("published"),
                pdf_url=str(pdf_url) if pdf_url else None,
                cleaned_text=str(meta.get("cleaned_text", "")),
                preprocessing_info=chunk_info[i] if i < len(chunk_info) else None,
                embedding=embeddings[i].tolist(),
                source="main",
            )
            db.add(paper)

        db.commit()
        print(f"\n💾 Saved {len(metadata)} papers to PostgreSQL database")
    finally:
        db.close()

    # Also save CSV for backwards compatibility / evaluation script
    df = pd.DataFrame(metadata)
    df["embedding"] = list(embeddings)
    df["preprocessing_info"] = chunk_info
    df.to_csv("papers_enhanced.csv", index=False)
    print("💾 Also saved papers_enhanced.csv for evaluation purposes")
    
    return df, embeddings

if __name__ == "__main__":
    prepare_data()