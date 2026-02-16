'use client';

import { useState, useEffect } from 'react';
import { apiFetch } from '@/lib/api';
import type { StatusData } from '@/lib/types';
import StatusBar from '@/components/StatusBar';
import AnalysisTab from '@/components/AnalysisTab';
import TrendsTab from '@/components/TrendsTab';

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<'analysis' | 'trends'>('analysis');
  const [status, setStatus] = useState<StatusData | null>(null);

  useEffect(() => {
    apiFetch<StatusData>('/status')
      .then(setStatus)
      .catch(() => setStatus({ status: 'error', message: 'Backend unreachable' }));
  }, []);

  const statusDot = !status ? 'loading' : status.status === 'ready' ? 'ready' : status.status === 'error' ? 'error' : 'loading';
  const statusText = !status 
    ? 'Connecting...' 
    : status.status === 'ready' 
      ? `${status.papers_loaded?.toLocaleString()} papers` 
      : 'Offline';

  return (
    <>
      {/* Top Navigation Bar */}
      <nav className="top-navbar">
        <div className="navbar-brand">
          <div className="navbar-logo">🔬</div>
          <span className="navbar-title">resembl</span>
        </div>
        
        <div className="navbar-links">
          <button
            className={`navbar-link ${activeTab === 'analysis' ? 'active' : ''}`}
            onClick={() => setActiveTab('analysis')}
          >
            Paper Analysis
          </button>
          <button
            className={`navbar-link ${activeTab === 'trends' ? 'active' : ''}`}
            onClick={() => setActiveTab('trends')}
          >
            Research Trends
          </button>
        </div>

        <div className="navbar-status">
          <span className={`status-dot ${statusDot}`} />
          <span>{statusText}</span>
        </div>
      </nav>

      <StatusBar status={status} />

      <main className="container">
        {activeTab === 'analysis' && <AnalysisTab status={status} />}
        {activeTab === 'trends' && <TrendsTab />}
      </main>
    </>
  );
}
