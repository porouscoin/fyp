"""SQLAlchemy ORM models for PostgreSQL + pgvector storage."""
from __future__ import annotations

from sqlalchemy import (
    Column,
    Integer,
    Text,
    DateTime,
    LargeBinary,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector

from .database import Base


class Paper(Base):
    """Core papers table – replaces papers_enhanced.pkl / papers_trends.pkl."""

    __tablename__ = "papers"

    id = Column(Integer, primary_key=True, index=True)
    arxiv_id = Column(Text, nullable=True)
    title = Column(Text, nullable=False)
    authors = Column(JSONB, default=list)
    published = Column(DateTime(timezone=True), nullable=True)
    pdf_url = Column(Text, nullable=True)
    cleaned_text = Column(Text, nullable=True)
    preprocessing_info = Column(JSONB, nullable=True)
    embedding = Column(Vector(384), nullable=True)       # all-MiniLM-L6-v2 → 384 dims
    cluster_id = Column(Integer, nullable=True)
    source = Column(Text, nullable=False, default="main")  # 'main' | 'trends'
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("arxiv_id", "source"),)


class PaperVenue(Base):
    """Venue extraction results – replaces papers_venues.pkl."""

    __tablename__ = "paper_venues"

    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=True)
    year = Column(Integer, nullable=True)
    venue = Column(Text, nullable=True)


class ClusterTopic(Base):
    """Cluster → topic name mapping – replaces cluster_topics.json files."""

    __tablename__ = "cluster_topics"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(Integer, nullable=False)
    topic_name = Column(Text, nullable=False)
    analysis_type = Column(Text, nullable=False, default="main")  # 'main' | 'trends'

    __table_args__ = (UniqueConstraint("cluster_id", "analysis_type"),)


class WordcloudCache(Base):
    """Cached wordcloud PNG bytes – replaces static/wordclouds/*.png files."""

    __tablename__ = "wordcloud_cache"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(Integer, nullable=False)
    analysis_type = Column(Text, nullable=False, default="main")  # 'main' | 'trends'
    image_data = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("cluster_id", "analysis_type"),)


class SummaryCache(Base):
    """Cached section summaries – replaces in-memory Summarizer._cache dict."""

    __tablename__ = "summary_cache"

    id = Column(Integer, primary_key=True)
    cache_key = Column(Text, unique=True, nullable=False)
    summary_result = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)


class ChunkCache(Base):
    """Cached paper chunks for QA – replaces in-memory PaperQA._chunk_cache."""

    __tablename__ = "chunk_cache"

    id = Column(Integer, primary_key=True)
    paper_key = Column(Text, unique=True, nullable=False)
    chunks = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)


class QAChunkEmbedding(Base):
    """Chunk embeddings for semantic RAG retrieval (bge-base-en-v1.5 → 768 dims)."""

    __tablename__ = "qa_chunk_embeddings"

    id = Column(Integer, primary_key=True)
    paper_key = Column(Text, nullable=False, index=True)   # arxiv_id or pdf_url
    chunk_index = Column(Integer, nullable=False)
    chunk_text = Column(Text, nullable=False)
    page = Column(Integer, nullable=False)
    embedding = Column(Vector(768), nullable=False)         # BAAI/bge-base-en-v1.5
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PdfCache(Base):
    """Cached PDF binary data – replaces pdfs/ and temp_uploads/ directories."""

    __tablename__ = "pdf_cache"

    id = Column(Integer, primary_key=True)
    filename = Column(Text, unique=True, nullable=False)
    pdf_data = Column(LargeBinary, nullable=False)
    source_type = Column(Text, nullable=False)  # 'prepare' | 'live' | 'upload' | 'proxy'
    created_at = Column(DateTime(timezone=True), server_default=func.now())
