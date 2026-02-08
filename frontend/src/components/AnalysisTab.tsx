'use client';

import { useState, useCallback } from 'react';
import type { StatusData, AnalysisResult, SearchResult, Paper } from '@/lib/types';
import { apiFormPost } from '@/lib/api';
import KeywordSearch from './KeywordSearch';
import PdfUpload from './PdfUpload';
import ArxivAnalyze from './ArxivAnalyze';
import AnalysisResults from './AnalysisResults';
import ProgressTracker from './ProgressTracker';
import PaperSummaryModal from './PaperSummaryModal';
import PaperQAModal from './PaperQAModal';

type InputMode = 'keywords' | 'upload' | 'arxiv';

export default function AnalysisTab({ status }: { status: StatusData | null }) {
  const [mode, setMode] = useState<InputMode>('keywords');
  const [searchResult, setSearchResult] = useState<SearchResult | null>(null);
  const [analysisResult, setAnalysisResult] = useState<AnalysisResult | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [summarizePaper, setSummarizePaper] = useState<Paper | null>(null);
  const [qaPaper, setQaPaper] = useState<Paper | null>(null);

  const isReady = status?.status === 'ready';

  const handleAnalysisStart = (sid: string) => {
    setSessionId(sid);
    setIsProcessing(true);
    setAnalysisResult(null);
  };

  const handleAnalysisComplete = (result: AnalysisResult) => {
    setAnalysisResult(result);
    setIsProcessing(false);
    setSessionId(null);
  };

  const handleReset = () => {
    setSearchResult(null);
    setAnalysisResult(null);
    setSessionId(null);
    setIsProcessing(false);
  };

  // Analyze any paper by its ArXiv ID — used from search results and similar papers
  const handleAnalyzePaper = useCallback(async (arxivId: string) => {
    if (!arxivId || isProcessing) return;
    const sid = `arxiv_${Date.now()}_${Math.random().toString(36).substring(2, 8)}`;
    handleAnalysisStart(sid);
    setSearchResult(null);

    try {
      const res = await apiFormPost<AnalysisResult>('/analyze', {
        paper_url: arxivId,
        session_id: sid,
      });
      handleAnalysisComplete(res);
    } catch (err: any) {
      handleAnalysisComplete({ error: err.message } as AnalysisResult);
    }
  }, [isProcessing]);

  if (analysisResult?.success) {
    return <AnalysisResults result={analysisResult} onBack={handleReset} onAnalyzePaper={handleAnalyzePaper} />;
  }

  return (
    <div>
      {/* Input Mode Tabs */}
      <div className="sub-tabs" style={{ marginBottom: '1.5rem' }}>
        <button className={`sub-tab ${mode === 'keywords' ? 'active' : ''}`} onClick={() => setMode('keywords')}>
          🔍 Keywords
        </button>
        <button className={`sub-tab ${mode === 'upload' ? 'active' : ''}`} onClick={() => setMode('upload')}>
          📤 Upload PDF
        </button>
        <button className={`sub-tab ${mode === 'arxiv' ? 'active' : ''}`} onClick={() => setMode('arxiv')}>
          🔗 ArXiv URL / ID
        </button>
      </div>

      {/* Input Forms */}
      <div className="card" style={{ marginBottom: '1.5rem' }}>
        {mode === 'keywords' && (
          <KeywordSearch
            disabled={!isReady || isProcessing}
            onResult={setSearchResult}
            onAnalyze={(url) => { setMode('arxiv'); }}
          />
        )}
        {mode === 'upload' && (
          <PdfUpload
            disabled={!isReady || isProcessing}
            onStart={handleAnalysisStart}
            onComplete={handleAnalysisComplete}
          />
        )}
        {mode === 'arxiv' && (
          <ArxivAnalyze
            disabled={!isReady || isProcessing}
            onStart={handleAnalysisStart}
            onComplete={handleAnalysisComplete}
          />
        )}
      </div>

      {/* Progress Tracker */}
      {isProcessing && sessionId && (
        <ProgressTracker sessionId={sessionId} />
      )}

      {/* Search Results */}
      {searchResult?.papers && searchResult.papers.length > 0 && !isProcessing && (
        <div className="card">
          <h3 className="card-title">
            Search Results — {searchResult.total_results} papers found
          </h3>
          {searchResult.papers.map((paper) => (
            <div key={paper.rank} className="paper-item">
              <div className="paper-title">{paper.title}</div>
              <div className="paper-meta">
                {paper.authors.join(', ')} · {paper.published}
              </div>
              <p style={{ fontSize: '.85rem', color: 'var(--text-muted)', margin: '.5rem 0' }}>
                {paper.abstract}
              </p>
              <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap' }}>
                {paper.arxiv_id && (
                  <a
                    href={`https://arxiv.org/abs/${paper.arxiv_id}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-secondary"
                    style={{ fontSize: '.8rem', padding: '.4rem .8rem' }}
                  >
                    📄 ArXiv
                  </a>
                )}
                {paper.pdf_url && (
                  <a
                    href={paper.pdf_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-secondary"
                    style={{ fontSize: '.8rem', padding: '.4rem .8rem' }}
                  >
                    📥 PDF
                  </a>
                )}
                {paper.arxiv_id && (
                  <button
                    className="btn btn-action-analyze"
                    onClick={() => handleAnalyzePaper(paper.arxiv_id)}
                    disabled={isProcessing}
                  >
                    🔬 Analyze
                  </button>
                )}
                {(paper.arxiv_id || paper.pdf_url) && (
                  <button
                    className="btn btn-action-summarize"
                    onClick={() => setSummarizePaper(paper)}
                  >
                    📝 Summarize
                  </button>
                )}
                {(paper.arxiv_id || paper.pdf_url) && (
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
        </div>
      )}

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

      {/* Search Error */}
      {searchResult?.error && (
        <div className="card" style={{ borderColor: 'var(--error)' }}>
          <p style={{ color: 'var(--error)' }}>{searchResult.error}</p>
        </div>
      )}

      {/* Analysis Error */}
      {analysisResult?.error && (
        <div className="card" style={{ borderColor: 'var(--error)' }}>
          <p style={{ color: 'var(--error)' }}>{analysisResult.error}</p>
          <button className="btn btn-secondary" style={{ marginTop: '.75rem' }} onClick={handleReset}>
            Try Again
          </button>
        </div>
      )}
    </div>
  );
}
