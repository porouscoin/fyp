'use client';

import { useState, useCallback } from 'react';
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
      <button className="btn btn-secondary" onClick={onBack} style={{ marginBottom: '1rem' }}>
        ← New Analysis
      </button>

      {/* Paper Info */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <h2 style={{ fontSize: '1.3rem', fontWeight: 700, marginBottom: '.5rem' }}>{result.paper_title}</h2>
        <div className="paper-meta" style={{ marginBottom: '.75rem' }}>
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
        <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', marginBottom: '.75rem' }}>
          <span className="cluster-chip assigned">
            Cluster {result.assigned_cluster} — {result.cluster_topics[String(result.assigned_cluster)] || 'Unknown'}
          </span>
          <span className="similarity-badge">
            Similarity: {(result.cluster_similarity * 100).toFixed(1)}%
          </span>
          <span className="cluster-chip">
            {result.total_clusters} clusters · {result.top_similar_papers.length} similar papers
          </span>
        </div>
        <div style={{ display: 'flex', gap: '.5rem', flexWrap: 'wrap' }}>
          {result.arxiv_id && onAnalyzePaper && (
            <button
              className="btn btn-action-analyze"
              onClick={() => onAnalyzePaper(result.arxiv_id!)}
            >
              🔬 Re-Analyze
            </button>
          )}
          {(result.arxiv_id || result.pdf_url) && (
            <button
              className="btn btn-action-summarize"
              onClick={() => setShowMainSummary(true)}
            >
              📝 Summarize Paper
            </button>
          )}
          {(result.arxiv_id || result.pdf_url) && (
            <button
              className="btn btn-action-qa"
              onClick={() => setShowMainQA(true)}
            >
              💬 Ask Questions
            </button>
          )}
        </div>
      </div>

      {/* Section Tabs */}
      <div className="sub-tabs" style={{ marginBottom: '1rem' }}>
        <button className={`sub-tab ${activeSection === 'papers' ? 'active' : ''}`} onClick={() => setActiveSection('papers')}>
          📑 Similar Papers
        </button>
        <button className={`sub-tab ${activeSection === 'clusters' ? 'active' : ''}`} onClick={() => { setActiveSection('clusters'); loadMore(); }}>
          🔮 Clusters & Wordclouds
        </button>
        <button className={`sub-tab ${activeSection === 'graph' ? 'active' : ''}`} onClick={() => setActiveSection('graph')}>
          🕸️ Network Graph
        </button>
        <button className={`sub-tab ${activeSection === 'summary' ? 'active' : ''}`} onClick={() => setActiveSection('summary')}>
          📝 Summary
        </button>
      </div>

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
