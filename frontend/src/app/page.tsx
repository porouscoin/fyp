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

  return (
    <>
      <header className="header">
        <h1>🔬 resembl</h1>
        <p>Research Paper Similarity Analysis</p>
      </header>

      <nav className="nav-tabs">
        <button
          className={`nav-tab ${activeTab === 'analysis' ? 'active' : ''}`}
          onClick={() => setActiveTab('analysis')}
        >
          📄 Paper Analysis
        </button>
        <button
          className={`nav-tab ${activeTab === 'trends' ? 'active' : ''}`}
          onClick={() => setActiveTab('trends')}
        >
          📈 Research Trends
        </button>
      </nav>

      <StatusBar status={status} />

      <main className="container">
        {activeTab === 'analysis' && <AnalysisTab status={status} />}
        {activeTab === 'trends' && <TrendsTab />}
      </main>
    </>
  );
}
