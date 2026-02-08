'use client';

import { useState, useCallback } from 'react';
import { apiJsonPost } from '@/lib/api';
import type { Paper } from '@/lib/types';
import PaperSummaryModal from './PaperSummaryModal';
import PaperQAModal from './PaperQAModal';

const PAGE_SIZE = 10;

interface Props {
  papers: Paper[];
  onAnalyzePaper?: (arxivId: string) => void;
  showActions?: boolean;
}

export default function PaperList({ papers, onAnalyzePaper, showActions = true }: Props) {
  const [page, setPage] = useState(0);
  const [abstracts, setAbstracts] = useState<Record<string, string>>({});
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [summarizePaper, setSummarizePaper] = useState<Paper | null>(null);
  const [qaPaper, setQaPaper] = useState<Paper | null>(null);

  const totalPages = Math.ceil(papers.length / PAGE_SIZE);
  const visible = papers.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  const loadAbstract = useCallback(async (arxivId: string) => {
    if (abstracts[arxivId]) {
      setExpandedId(expandedId === arxivId ? null : arxivId);
      return;
    }
    setExpandedId(arxivId);
    try {
      const res = await apiJsonPost<{ success: boolean; abstract: string }>('/load-abstract', { arxiv_id: arxivId });
      setAbstracts((prev) => ({ ...prev, [arxivId]: res.abstract || 'Abstract not available.' }));
    } catch {
      setAbstracts((prev) => ({ ...prev, [arxivId]: 'Failed to load abstract.' }));
    }
  }, [abstracts, expandedId]);

  return (
    <div className="card">
      <h3 className="card-title">📑 Similar Papers ({papers.length})</h3>

      {visible.map((paper) => (
        <div key={paper.rank} className="paper-item">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
            <div style={{ flex: 1 }}>
              <div className="paper-title">
                <span style={{ color: 'var(--text-muted)', marginRight: '.5rem' }}>#{paper.rank}</span>
                {paper.title}
              </div>
              <div className="paper-meta">
                {paper.authors.join(', ')} · {paper.published}
              </div>
            </div>
            {paper.similarity !== undefined && (
              <span className="similarity-badge">{(paper.similarity * 100).toFixed(1)}%</span>
            )}
          </div>

          {/* Abstract */}
          {paper.arxiv_id && (
            <button
              className="btn btn-secondary"
              style={{ fontSize: '.8rem', padding: '.3rem .6rem', marginTop: '.5rem' }}
              onClick={() => loadAbstract(paper.arxiv_id)}
            >
              {expandedId === paper.arxiv_id ? '▲ Hide Abstract' : '▼ Show Abstract'}
            </button>
          )}
          {expandedId === paper.arxiv_id && abstracts[paper.arxiv_id] && (
            <p style={{ fontSize: '.85rem', color: 'var(--text-muted)', marginTop: '.5rem', lineHeight: 1.5 }}>
              {abstracts[paper.arxiv_id]}
            </p>
          )}

          {/* Links + Action Buttons */}
          <div style={{ display: 'flex', gap: '.5rem', marginTop: '.5rem', flexWrap: 'wrap' }}>
            {paper.arxiv_id && (
              <a href={`https://arxiv.org/abs/${paper.arxiv_id}`} target="_blank" rel="noopener noreferrer"
                className="btn btn-secondary" style={{ fontSize: '.75rem', padding: '.25rem .5rem' }}>
                ArXiv
              </a>
            )}
            {paper.pdf_url && (
              <a href={paper.pdf_url} target="_blank" rel="noopener noreferrer"
                className="btn btn-secondary" style={{ fontSize: '.75rem', padding: '.25rem .5rem' }}>
                PDF
              </a>
            )}
            {showActions && paper.arxiv_id && onAnalyzePaper && (
              <button
                className="btn btn-action-analyze"
                onClick={() => onAnalyzePaper(paper.arxiv_id)}
              >
                🔬 Analyze
              </button>
            )}
            {showActions && (paper.arxiv_id || paper.pdf_url) && (
              <button
                className="btn btn-action-summarize"
                onClick={() => setSummarizePaper(paper)}
              >
                📝 Summarize
              </button>
            )}
            {showActions && (paper.arxiv_id || paper.pdf_url) && (
              <button
                className="btn btn-action-qa"
                onClick={() => setQaPaper(paper)}
              >
                💬 Ask
              </button>
            )}
          </div>
        </div>
      ))}

      {/* Paper Summary Modal */}
      {summarizePaper && (
        <PaperSummaryModal
          arxivId={summarizePaper.arxiv_id || null}
          pdfUrl={summarizePaper.pdf_url || null}
          title={summarizePaper.title}
          onClose={() => setSummarizePaper(null)}
        />
      )}

      {/* Paper Q&A Modal */}
      {qaPaper && (
        <PaperQAModal
          arxivId={qaPaper.arxiv_id || null}
          pdfUrl={qaPaper.pdf_url || null}
          title={qaPaper.title}
          onClose={() => setQaPaper(null)}
        />
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="pagination">
          <button className="page-btn" onClick={() => setPage(0)} disabled={page === 0}>«</button>
          <button className="page-btn" onClick={() => setPage(page - 1)} disabled={page === 0}>‹</button>
          {Array.from({ length: totalPages }, (_, i) => (
            <button key={i} className={`page-btn ${i === page ? 'active' : ''}`} onClick={() => setPage(i)}>
              {i + 1}
            </button>
          )).slice(Math.max(0, page - 2), page + 3)}
          <button className="page-btn" onClick={() => setPage(page + 1)} disabled={page >= totalPages - 1}>›</button>
          <button className="page-btn" onClick={() => setPage(totalPages - 1)} disabled={page >= totalPages - 1}>»</button>
        </div>
      )}
    </div>
  );
}
