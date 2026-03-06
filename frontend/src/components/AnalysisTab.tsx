'use client';

import { useState, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import type { StatusData, AnalysisResult, SearchResult, Paper } from '@/lib/types';
import { apiFormPost } from '@/lib/api';
import KeywordSearch from './KeywordSearch';
import PdfUpload from './PdfUpload';
import ArxivAnalyze from './ArxivAnalyze';
import QuerySearch from './QuerySearch';
import AnalysisResults from './AnalysisResults';
import ProgressTracker from './ProgressTracker';
import PaperSummaryModal from './PaperSummaryModal';
import PaperQAModal from './PaperQAModal';

type InputMode = 'keywords' | 'query' | 'upload' | 'arxiv';

const fadeSlide = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -8 },
  transition: { duration: 0.25, ease: [0.25, 0.46, 0.45, 0.94] as const },
};

const stagger = {
  animate: { transition: { staggerChildren: 0.06 } },
};

const paperItem = {
  initial: { opacity: 0, y: 16 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.3, ease: [0.25, 0.46, 0.45, 0.94] as const } },
};

export default function AnalysisTab({ status }: { status: StatusData | null }) {
  const [mode, setMode] = useState<InputMode>('keywords');
  const [searchResult, setSearchResult] = useState<SearchResult | null>(null);
  const [analysisResult, setAnalysisResult] = useState<AnalysisResult | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [analysisMode, setAnalysisMode] = useState<'arxiv' | 'pdf'>('arxiv');
  const [isProcessing, setIsProcessing] = useState(false);
  const [summarizePaper, setSummarizePaper] = useState<Paper | null>(null);
  const [qaPaper, setQaPaper] = useState<Paper | null>(null);

  const isReady = status?.status === 'ready';

  const handleAnalysisStart = (sid: string, aMode: 'arxiv' | 'pdf' = 'arxiv') => {
    setSessionId(sid);
    setAnalysisMode(aMode);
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
      {/* Page Header */}
      <motion.div
        className="page-header"
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: [0.25, 0.46, 0.45, 0.94] }}
      >
        <h1 className="page-title">Paper Analysis</h1>
        <p className="page-subtitle">Search by keyword, describe what you need in plain English, upload a PDF, or enter an ArXiv ID</p>
      </motion.div>

      {/* Input Mode Cards */}
      <motion.div
        className="input-mode-grid"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, delay: 0.1 }}
      >
        <button className={`input-mode-card ${mode === 'keywords' ? 'active' : ''}`} onClick={() => setMode('keywords')}>
          <div className="input-mode-icon-wrap search">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
            </svg>
          </div>
          <div className="input-mode-info">
            <div className="input-mode-label">Keyword Search</div>
            <div className="input-mode-desc">Search papers by topic</div>
          </div>
        </button>
        <button className={`input-mode-card ${mode === 'query' ? 'active' : ''}`} onClick={() => setMode('query')}>
          <div className="input-mode-icon-wrap" style={{ background: 'color-mix(in srgb, var(--accent) 12%, transparent)', color: 'var(--accent)' }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
            </svg>
          </div>
          <div className="input-mode-info">
            <div className="input-mode-label">AI Query</div>
            <div className="input-mode-desc">Search in plain English</div>
          </div>
        </button>
        <button className={`input-mode-card ${mode === 'upload' ? 'active' : ''}`} onClick={() => setMode('upload')}>
          <div className="input-mode-icon-wrap upload">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>
            </svg>
          </div>
          <div className="input-mode-info">
            <div className="input-mode-label">Upload PDF</div>
            <div className="input-mode-desc">Analyze your own paper</div>
          </div>
        </button>
        <button className={`input-mode-card ${mode === 'arxiv' ? 'active' : ''}`} onClick={() => setMode('arxiv')}>
          <div className="input-mode-icon-wrap arxiv">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
              <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
            </svg>
          </div>
          <div className="input-mode-info">
            <div className="input-mode-label">ArXiv ID</div>
            <div className="input-mode-desc">Enter a paper identifier</div>
          </div>
        </button>
      </motion.div>

      {/* Input Forms */}
      <motion.div
        className="card"
        style={{ marginBottom: '1.5rem' }}
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, delay: 0.15 }}
      >
        <AnimatePresence mode="wait">
          {mode === 'keywords' && (
            <motion.div key="keywords" {...fadeSlide}>
              <KeywordSearch
                disabled={!isReady || isProcessing}
                onResult={setSearchResult}
                onAnalyze={(url) => { setMode('arxiv'); }}
              />
            </motion.div>
          )}
          {mode === 'query' && (
            <motion.div key="query" {...fadeSlide}>
              <QuerySearch
                disabled={!isReady || isProcessing}
                onResult={setSearchResult}
              />
            </motion.div>
          )}
          {mode === 'upload' && (
            <motion.div key="upload" {...fadeSlide}>
              <PdfUpload
                disabled={!isReady || isProcessing}
                onStart={(sid) => handleAnalysisStart(sid, 'pdf')}
                onComplete={handleAnalysisComplete}
              />
            </motion.div>
          )}
          {mode === 'arxiv' && (
            <motion.div key="arxiv" {...fadeSlide}>
              <ArxivAnalyze
                disabled={!isReady || isProcessing}
                onStart={handleAnalysisStart}
                onComplete={handleAnalysisComplete}
              />
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>

      {/* Progress Tracker */}
      <AnimatePresence>
        {isProcessing && sessionId && (
          <motion.div
            initial={{ opacity: 0, y: 16, height: 0 }}
            animate={{ opacity: 1, y: 0, height: 'auto' }}
            exit={{ opacity: 0, y: -8, height: 0 }}
            transition={{ duration: 0.3 }}
          >
            <ProgressTracker sessionId={sessionId} mode={analysisMode} />
          </motion.div>
        )}
      </AnimatePresence>

      {/* Search Results */}
      {searchResult?.papers && searchResult.papers.length > 0 && !isProcessing && (
        <motion.div
          className="card"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
        >
          <h3 className="card-title">
            {searchResult.search_info ?? `${searchResult.total_results} papers found`}
          </h3>
          <motion.div variants={stagger} initial="initial" animate="animate">
            {searchResult.papers.map((paper) => (
              <motion.div key={paper.rank} className="paper-item" variants={paperItem}>
                <div className="paper-title">{paper.title}</div>
                <div className="paper-meta">
                  {paper.authors.join(', ')} · {paper.published}
                </div>
                <p style={{ fontSize: '.85rem', color: 'var(--text-muted)', margin: '.5rem 0', lineHeight: '1.5' }}>
                  {paper.abstract}
                </p>
                <div className="paper-actions">
                  {paper.arxiv_id && (
                    <button
                      className="btn-action-analyze"
                      onClick={() => handleAnalyzePaper(paper.arxiv_id)}
                      disabled={isProcessing}
                    >
                      Analyze
                    </button>
                  )}
                  {(paper.arxiv_id || paper.pdf_url) && (
                    <button
                      className="btn-action-summarize"
                      onClick={() => setSummarizePaper(paper)}
                    >
                      Summarize
                    </button>
                  )}
                  {(paper.arxiv_id || paper.pdf_url) && (
                    <button
                      className="btn-action-qa"
                      onClick={() => setQaPaper(paper)}
                    >
                      Ask
                    </button>
                  )}
                  {paper.arxiv_id && (
                    <a
                      href={`https://arxiv.org/abs/${paper.arxiv_id}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-secondary"
                      style={{ fontSize: '.8rem', padding: '.4rem .75rem' }}
                    >
                      View on ArXiv ↗
                    </a>
                  )}
                </div>
              </motion.div>
            ))}
          </motion.div>
        </motion.div>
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
