'use client';

import { useState, useCallback } from 'react';
import { motion } from 'framer-motion';
import type { AnalysisResult, Paper } from '@/lib/types';
import { apiJsonPost } from '@/lib/api';
import PaperList from './PaperList';
import ClusterPanel from './ClusterPanel';
import NetworkGraph from './NetworkGraph';
import WordcloudModal from './WordcloudModal';
import SummaryPanel from './SummaryPanel';
import PaperSummaryModal from './PaperSummaryModal';
import PaperQAModal from './PaperQAModal';

export default function AnalysisResults({
  result,
  onBack,
  onAnalyzePaper,
}: {
  result: AnalysisResult;
  onBack: () => void;
  onAnalyzePaper?: (arxivId: string) => void;
}) {
  const [activeSection, setActiveSection] = useState<'papers' | 'clusters' | 'graph' | 'summary'>('papers');
  const [wordcloudModal, setWordcloudModal] = useState<{ clusterId: string; base64: string } | null>(null);
  const [wordclouds, setWordclouds] = useState(result.wordclouds);
  const [showMainSummary, setShowMainSummary] = useState(false);
  const [showMainQA, setShowMainQA] = useState(false);

  // Background load remaining wordclouds
  const loadMore = useCallback(async () => {
    try {
      const res = await apiJsonPost<{ wordclouds: Record<string, string> }>('/load-wordclouds', {
        assigned_cluster: result.assigned_cluster,
      });
      if (res.wordclouds) {
        setWordclouds((prev) => ({ ...prev, ...res.wordclouds }));
      }
    } catch { /* ignore */ }
  }, [result.assigned_cluster]);

  return (
    <div>
      {/* Back button */}
      <motion.button
        className="btn btn-secondary"
        onClick={onBack}
        style={{ marginBottom: '1.5rem' }}
        initial={{ opacity: 0, x: -12 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ duration: 0.3 }}
        whileHover={{ x: -3 }}
      >
        ← Back to Search
      </motion.button>

      {/* Paper Info */}
      <motion.div
        className="card"
        style={{ marginBottom: '1.5rem' }}
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, delay: 0.05 }}
      >
        <h2 style={{ fontSize: '1.5rem', fontWeight: 700, marginBottom: '.5rem', lineHeight: 1.3 }}>{result.paper_title}</h2>
        <div className="paper-meta" style={{ marginBottom: '1rem' }}>
          {result.authors.join(', ')} · {result.published}
          {result.arxiv_id && (
            <>
              {' · '}
              <a href={`https://arxiv.org/abs/${result.arxiv_id}`} target="_blank" rel="noopener noreferrer">
                ArXiv: {result.arxiv_id}
              </a>
            </>
          )}
        </div>
        <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
          <span className="cluster-chip assigned">
            {result.cluster_topics[String(result.assigned_cluster)] || `Cluster ${result.assigned_cluster}`}
          </span>
          <span className="similarity-badge">
            {(result.cluster_similarity * 100).toFixed(0)}% match
          </span>
          <span className="cluster-chip">
            {result.top_similar_papers.length} similar papers
          </span>
        </div>
        <div className="paper-actions">
          {(result.arxiv_id || result.pdf_url) && (
            <button
              className="btn-action-summarize"
              onClick={() => setShowMainSummary(true)}
            >
              Summarize
            </button>
          )}
          {(result.arxiv_id || result.pdf_url) && (
            <button
              className="btn-action-qa"
              onClick={() => setShowMainQA(true)}
            >
              Ask Questions
            </button>
          )}
        </div>
      </motion.div>

      {/* Section Navigation */}
      <motion.div
        className="section-nav"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, delay: 0.15 }}
      >
        <button className={`section-nav-btn ${activeSection === 'papers' ? 'active' : ''}`} onClick={() => setActiveSection('papers')}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
          <span>Similar Papers</span>
        </button>
        <button className={`section-nav-btn ${activeSection === 'clusters' ? 'active' : ''}`} onClick={() => { setActiveSection('clusters'); loadMore(); }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="3"/><circle cx="19" cy="5" r="2"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><circle cx="5" cy="19" r="2"/></svg>
          <span>Clusters</span>
        </button>
        <button className={`section-nav-btn ${activeSection === 'graph' ? 'active' : ''}`} onClick={() => setActiveSection('graph')}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>
          <span>Network</span>
        </button>
        <button className={`section-nav-btn ${activeSection === 'summary' ? 'active' : ''}`} onClick={() => setActiveSection('summary')}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><line x1="17" y1="10" x2="3" y2="10"/><line x1="21" y1="6" x2="3" y2="6"/><line x1="21" y1="14" x2="3" y2="14"/><line x1="17" y1="18" x2="3" y2="18"/></svg>
          <span>Summary</span>
        </button>
      </motion.div>

      {/* Content */}
      {activeSection === 'papers' && (
        <PaperList
          papers={result.top_similar_papers}
          onAnalyzePaper={onAnalyzePaper}
          showActions={true}
        />
      )}
      {activeSection === 'clusters' && (
        <ClusterPanel
          clusterData={result.cluster_data}
          clusterTopics={result.cluster_topics}
          wordclouds={wordclouds}
          assignedCluster={result.assigned_cluster}
          onWordcloudClick={(cid, b64) => setWordcloudModal({ clusterId: cid, base64: b64 })}
        />
      )}
      {activeSection === 'graph' && (
        <NetworkGraph
          clusterData={result.cluster_data}
          paperTitle={result.paper_title}
          clusterTopics={result.cluster_topics}
          assignedCluster={result.assigned_cluster}
          wordclouds={wordclouds}
          onWordcloudClick={(cid, b64) => setWordcloudModal({ clusterId: cid, base64: b64 })}
        />
      )}
      {activeSection === 'summary' && (
        <SummaryPanel arxivId={result.arxiv_id} pdfUrl={result.pdf_url} title={result.paper_title} />
      )}

      {/* Wordcloud Modal */}
      {wordcloudModal && (
        <WordcloudModal
          clusterId={wordcloudModal.clusterId}
          base64={wordcloudModal.base64}
          topicName={result.cluster_topics[wordcloudModal.clusterId] || `Cluster ${wordcloudModal.clusterId}`}
          onClose={() => setWordcloudModal(null)}
        />
      )}

      {/* Main Paper Summary Modal */}
      {showMainSummary && (
        <PaperSummaryModal
          arxivId={result.arxiv_id}
          pdfUrl={result.pdf_url}
          title={result.paper_title}
          onClose={() => setShowMainSummary(false)}
        />
      )}

      {/* Main Paper Q&A Modal */}
      {showMainQA && (
        <PaperQAModal
          arxivId={result.arxiv_id || null}
          pdfUrl={result.pdf_url || null}
          title={result.paper_title}
          onClose={() => setShowMainQA(false)}
        />
      )}
    </div>
  );
}
