'use client';

import { useState, useEffect, useCallback } from 'react';
import { apiFetch } from '@/lib/api';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler,
} from 'chart.js';
import { Line } from 'react-chartjs-2';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend, Filler);

/* ─── helpers ─── */
function formatInsightText(text: string) {
  return text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
}

function heatmapColor(value: number) {
  if (value === 0) return { bg: 'rgba(148,163,184,.05)', text: 'var(--text-light)' };
  if (value < 10) return { bg: 'rgba(8,145,178,.08)', text: 'var(--text-muted)' };
  if (value < 20) return { bg: 'rgba(8,145,178,.15)', text: 'var(--primary)' };
  if (value < 30) return { bg: 'rgba(8,145,178,.25)', text: 'var(--primary)' };
  if (value < 40) return { bg: 'rgba(8,145,178,.40)', text: '#fff' };
  if (value < 50) return { bg: 'rgba(8,145,178,.55)', text: '#fff' };
  if (value < 60) return { bg: 'rgba(8,145,178,.70)', text: '#fff' };
  return { bg: 'rgba(8,145,178,.85)', text: '#fff' };
}

const BAR_COLORS = ['#0891b2', '#0e7490', '#155e75', '#164e63', '#083344', '#0d9488', '#059669'];

/* ─── component ─── */
export default function TrendsTab() {
  const [subTab, setSubTab] = useState<'trends' | 'momentum' | 'venues'>('trends');

  // core state
  const [loading, setLoading] = useState(true);
  const [trendsAvailable, setTrendsAvailable] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [summary, setSummary] = useState<any>(null);
  const [chartData, setChartData] = useState<any>(null);
  const [wordclouds, setWordclouds] = useState<Record<string, string>>({});
  const [clusterLabels, setClusterLabels] = useState<Record<string, string>>({});
  const [wordcloudModal, setWordcloudModal] = useState<{ clusterId: string; label: string } | null>(null);

  // momentum
  const [momentumLoading, setMomentumLoading] = useState(false);
  const [momentum, setMomentum] = useState<any>(null);
  const [momentumError, setMomentumError] = useState('');

  // venues
  const [venueStatus, setVenueStatus] = useState<any>(null);
  const [venueData, setVenueData] = useState<any>(null);
  const [venueTopicAnalysis, setVenueTopicAnalysis] = useState<any>(null);
  const [venuesLoading, setVenuesLoading] = useState(false);
  const [venuesError, setVenuesError] = useState('');
  const [extracting, setExtracting] = useState(false);
  const [extractionProgress, setExtractionProgress] = useState({ progress: 0, total: 0 });
  const [venueTopicLoading, setVenueTopicLoading] = useState(false);

  /* ─── Load initial trends data ─── */
  useEffect(() => {
    (async () => {
      try {
        const status = await apiFetch<any>('/trends/status');
        if (!status.available) {
          setTrendsAvailable(false);
          setErrorMsg(status.reason || 'Trends data not available');
          setLoading(false);
          return;
        }
        setTrendsAvailable(true);

        const [chartRes, summaryRes, wcRes] = await Promise.all([
          apiFetch<any>('/trends/data'),
          apiFetch<any>('/trends/summary'),
          apiFetch<any>('/trends/wordclouds'),
        ]);

        if (summaryRes.success) setSummary(summaryRes.summary);
        if (chartRes.success) setChartData(chartRes.chart_data);
        if (wcRes.success) {
          setWordclouds(wcRes.wordclouds || {});
          setClusterLabels(wcRes.cluster_labels || {});
        }
      } catch {
        setTrendsAvailable(false);
        setErrorMsg('Failed to load trends data');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  /* ─── Load momentum on tab switch ─── */
  useEffect(() => {
    if (subTab !== 'momentum' || momentum) return;
    setMomentumLoading(true);
    setMomentumError('');
    apiFetch<any>('/trends/topic-momentum')
      .then((r) => { if (r.success) setMomentum(r.data); else setMomentumError(r.error || 'No data'); })
      .catch(() => setMomentumError('Failed to load momentum data'))
      .finally(() => setMomentumLoading(false));
  }, [subTab, momentum]);

  /* ─── Load venue status on tab switch ─── */
  useEffect(() => {
    if (subTab !== 'venues' || venueStatus) return;
    setVenuesLoading(true);
    apiFetch<any>('/trends/venues/status')
      .then((s) => {
        setVenueStatus(s);
        if (s.is_extracting) {
          setExtracting(true);
          setExtractionProgress({ progress: s.progress || 0, total: s.total || 0 });
          pollExtraction();
        }
      })
      .catch(() => setVenuesError('Failed to check venue status'))
      .finally(() => setVenuesLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subTab]);

  /* ─── Load venue data when available ─── */
  const loadVenueData = useCallback(async () => {
    setVenuesLoading(true);
    setVenuesError('');
    try {
      const res = await apiFetch<any>('/trends/venues/data');
      if (res.success) setVenueData(res.data);
      else setVenuesError(res.error || 'No venue data');
    } catch {
      setVenuesError('Failed to load venue data');
    } finally {
      setVenuesLoading(false);
    }
  }, []);

  const loadVenueTopicAnalysis = useCallback(async () => {
    setVenueTopicLoading(true);
    try {
      const res = await apiFetch<any>('/trends/venues/topic-analysis');
      if (res.success) setVenueTopicAnalysis(res.data);
    } catch { /* ignore */ }
    finally { setVenueTopicLoading(false); }
  }, []);

  useEffect(() => {
    if (venueStatus?.available && !venueData) {
      loadVenueData().then(() => loadVenueTopicAnalysis());
    }
  }, [venueStatus, venueData, loadVenueData, loadVenueTopicAnalysis]);

  /* ─── Venue extraction ─── */
  const pollExtraction = useCallback(() => {
    const interval = setInterval(async () => {
      try {
        const s = await apiFetch<any>('/trends/venues/status');
        setExtractionProgress({ progress: s.progress || 0, total: s.total || 0 });
        if (s.available && !s.is_extracting) {
          clearInterval(interval);
          setExtracting(false);
          setVenueStatus(s);
        }
      } catch { /* retry */ }
    }, 2000);
    return () => clearInterval(interval);
  }, []);

  const startExtraction = async () => {
    setExtracting(true);
    try {
      const res = await apiFetch<any>('/trends/venues/extract', { method: 'POST' });
      if (res.already_exists) {
        setVenueStatus({ available: true });
        setExtracting(false);
        return;
      }
      pollExtraction();
    } catch {
      setExtracting(false);
      setVenuesError('Failed to start extraction');
    }
  };

  /* ─── Shared light-theme chart options ─── */
  const darkChartOptions = (yLabel: string) => ({
    responsive: true,
    maintainAspectRatio: true,
    plugins: {
      legend: {
        position: 'bottom' as const,
        labels: {
          padding: 20,
          usePointStyle: true,
          color: '#64748b',
          font: { size: 11 },
        },
      },
      tooltip: {
        mode: 'index' as const,
        intersect: false,
        backgroundColor: 'rgba(15, 23, 42, .95)',
        titleFont: { size: 14 },
        bodyFont: { size: 13 },
        padding: 12,
        cornerRadius: 8,
        callbacks: {
          label: (ctx: any) => {
            let label = ctx.dataset.label || '';
            if (label) label += ': ';
            if (ctx.parsed.y !== null) label += ctx.parsed.y + ' papers';
            return label;
          },
        },
      },
    },
    scales: {
      x: {
        title: { display: true, text: 'Year', color: '#64748b', font: { size: 13, weight: 'bold' as const } },
        ticks: { color: '#64748b' },
        grid: { display: false },
      },
      y: {
        title: { display: true, text: yLabel, color: '#64748b', font: { size: 13, weight: 'bold' as const } },
        beginAtZero: true,
        ticks: { color: '#64748b' },
        grid: { color: 'rgba(148,163,184,.15)' },
      },
    },
    interaction: { mode: 'nearest' as const, axis: 'x' as const, intersect: false },
  });

  /* ════════════════════════════════════════
     RENDER
  ════════════════════════════════════════ */

  if (loading) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: '3rem' }}>
        <span className="spinner" style={{ margin: '0 auto' }} />
        <p style={{ marginTop: '1rem', color: 'var(--text-muted)' }}>Loading trends data...</p>
      </div>
    );
  }

  if (!trendsAvailable) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: '3rem' }}>
        <p style={{ fontSize: '2rem', marginBottom: '1rem' }}><span className="material-symbols-outlined" style={{ fontSize: '2rem' }}>bar_chart</span></p>
        <p style={{ color: 'var(--text-muted)' }}>
          {errorMsg || 'Trends data not available. Run prepare_data.py to generate papers_trends.pkl.'}
        </p>
      </div>
    );
  }

  const venueStats = venueData?.venue_stats;
  const topVenues = venueStats?.top_venues;

  return (
    <div>
      {/* Page Header */}
      <div className="page-header">
        <h1 className="page-title">Research Trends</h1>
        <p className="page-subtitle">Explore publication patterns and research momentum across topics</p>
      </div>

      {/* ── Stats Bar ── */}
      {summary && (
        <div className="grid-3" style={{ marginBottom: '1.5rem' }}>
          <div className="stat-card">
            <div className="stat-value">cs.CL</div>
            <div className="stat-label">Domain</div>
          </div>
          <div className="stat-card">
            <div className="stat-value">{summary.num_clusters}</div>
            <div className="stat-label">Research Clusters</div>
          </div>
          <div className="stat-card">
            <div className="stat-value">{summary.year_range}</div>
            <div className="stat-label">Year Range</div>
          </div>
        </div>
      )}

      {/* ── Sub-tabs ── */}
      <div className="sub-tabs">
        <button className={`sub-tab ${subTab === 'trends' ? 'active' : ''}`} onClick={() => setSubTab('trends')}>
          Trends
        </button>
        <button className={`sub-tab ${subTab === 'momentum' ? 'active' : ''}`} onClick={() => setSubTab('momentum')}>
          Momentum
        </button>
        <button className={`sub-tab ${subTab === 'venues' ? 'active' : ''}`} onClick={() => setSubTab('venues')}>
          Venues
        </button>
      </div>

      {/* ════════════════════════════════════
           PUBLICATION TRENDS TAB
      ════════════════════════════════════ */}
      {subTab === 'trends' && (
        <div>
          {/* Chart */}
          {chartData && (
            <div className="card" style={{ marginBottom: '1.5rem' }}>
              <h3 className="card-title">Publications per Year by Cluster</h3>
              <Line
                data={{
                  labels: chartData.labels || [],
                  datasets: (chartData.datasets || []).map((ds: any) => ({
                    ...ds,
                    tension: 0.3,
                    pointRadius: 3,
                  })),
                }}
                options={darkChartOptions('Number of Publications')}
              />
            </div>
          )}

          {/* Cluster topic overview cards */}
          {summary?.cluster_stats && summary.cluster_stats.length > 0 && (
            <div>
              <h3 className="card-title" style={{ marginBottom: '1rem' }}>Cluster Overview</h3>
              <div className="trends-cluster-grid">
                {summary.cluster_stats.map((cs: any) => (
                  <div
                    key={cs.cluster_id}
                    className="trends-cluster-card"
                    onClick={() =>
                      wordclouds[String(cs.cluster_id)] &&
                      setWordcloudModal({ clusterId: String(cs.cluster_id), label: cs.label })
                    }
                    style={{ cursor: wordclouds[String(cs.cluster_id)] ? 'pointer' : 'default' }}
                  >
                    <div className="trends-cluster-header">
                      <span className="trends-cluster-label">{cs.label}</span>
                      <span className="trends-cluster-count">{cs.paper_count} papers</span>
                    </div>
                    <div className="trends-cluster-years">{cs.year_range}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Wordcloud modal */}
          {wordcloudModal && wordclouds[wordcloudModal.clusterId] && (
            <div
              className="modal-overlay"
              onClick={(e) => { if (e.target === e.currentTarget) setWordcloudModal(null); }}
            >
              <div className="modal-content" style={{ maxWidth: '750px' }}>
                <button className="modal-close" onClick={() => setWordcloudModal(null)}>×</button>
                <h2 style={{ fontSize: '1.2rem', fontWeight: 700, marginBottom: '1rem' }}>
                  Trends Cluster: {wordcloudModal.label}
                </h2>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.3fr', gap: '1.5rem', alignItems: 'start' }}>
                  <div>
                    <p style={{ marginBottom: '.5rem', color: 'var(--text-muted)' }}>
                      <strong style={{ color: 'var(--text)' }}>Cluster ID:</strong> {wordcloudModal.clusterId}
                    </p>
                    <p style={{ color: 'var(--text-muted)' }}>
                      <strong style={{ color: 'var(--text)' }}>Topic:</strong> {wordcloudModal.label}
                    </p>
                  </div>
                  <div style={{ textAlign: 'center' }}>
                    <img
                      src={`data:image/png;base64,${wordclouds[wordcloudModal.clusterId]}`}
                      alt="Wordcloud"
                      style={{ maxWidth: '100%', borderRadius: 'var(--radius-sm)', boxShadow: '0 10px 25px rgba(0,0,0,.4)' }}
                    />
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ════════════════════════════════════
           TOPIC MOMENTUM TAB
      ════════════════════════════════════ */}
      {subTab === 'momentum' && (
        <div>
          {momentumLoading && (
            <div className="card" style={{ textAlign: 'center', padding: '3rem' }}>
              <span className="spinner" style={{ margin: '0 auto' }} />
              <p style={{ marginTop: '1rem', color: 'var(--text-muted)' }}>Loading topic momentum data...</p>
            </div>
          )}

          {momentumError && !momentumLoading && (
            <div className="card" style={{ textAlign: 'center', padding: '2rem' }}>
              <p style={{ color: 'var(--error)' }}><span className="material-symbols-outlined" style={{ verticalAlign: 'middle' }}>warning</span> {momentumError}</p>
            </div>
          )}

          {momentum && !momentumLoading && (
            <div>
              {/* Momentum chart */}
              {momentum.chart_data && (
                <div className="card" style={{ marginBottom: '1.5rem' }}>
                  <h3 className="card-title">5-Year Topic Forecast</h3>
                  <Line
                    data={{
                      labels: momentum.chart_data.labels || [],
                      datasets: (momentum.chart_data.datasets || []).map((ds: any) => ({
                        ...ds,
                        tension: 0.3,
                        pointRadius: ds.borderDash ? 0 : 3,
                      })),
                    }}
                    options={{
                      ...darkChartOptions('Number of Publications'),
                      plugins: {
                        ...darkChartOptions('Number of Publications').plugins,
                        legend: {
                          ...darkChartOptions('Number of Publications').plugins.legend,
                          labels: {
                            ...darkChartOptions('Number of Publications').plugins.legend.labels,
                            filter: (item: any) => !item.text?.includes('(Forecast)'),
                          },
                        },
                      },
                    }}
                  />
                  {/* Custom legend for historical vs forecast */}
                  <div className="momentum-legend">
                    <div className="momentum-legend-item">
                      <div className="momentum-legend-line solid" />
                      <span>Historical Data</span>
                    </div>
                    <div className="momentum-legend-item">
                      <div className="momentum-legend-line dashed" />
                      <span>5-Year Forecast</span>
                    </div>
                  </div>
                </div>
              )}

              {/* Momentum insight cards */}
              {momentum.insights && momentum.insights.length > 0 && (
                <div>
                  <h3 className="card-title" style={{ marginBottom: '1rem' }}>
                    Momentum Highlights
                  </h3>
                  <div className="momentum-grid">
                    {momentum.insights.map((ins: any, i: number) => {
                      const trendClass =
                        ins.trend_direction === 'rising'
                          ? 'rising'
                          : ins.trend_direction === 'declining'
                          ? 'declining'
                          : 'stable';
                      const growthSign = ins.growth_percentage >= 0 ? '+' : '';
                      const growthClass = ins.growth_percentage >= 0 ? 'positive' : 'negative';

                      return (
                        <div key={i} className={`momentum-card ${trendClass}`}>
                          <div className="momentum-card-header">
                            <span className="momentum-card-title">{ins.label}</span>
                            <span className="momentum-card-trend">{ins.trend_icon}</span>
                          </div>
                          <div className="momentum-card-stats">
                            <div className="momentum-stat">
                              <div className="momentum-stat-label">Growth Rate</div>
                              <div className={`momentum-stat-value ${growthClass}`}>
                                {growthSign}{ins.slope?.toFixed(1)}/yr
                              </div>
                            </div>
                            <div className="momentum-stat">
                              <div className="momentum-stat-label">Historical Total</div>
                              <div className="momentum-stat-value">{ins.total_historical}</div>
                            </div>
                            <div className="momentum-stat">
                              <div className="momentum-stat-label">5yr Forecast</div>
                              <div className="momentum-stat-value">{ins.total_predicted_5yr}</div>
                            </div>
                            <div className="momentum-stat">
                              <div className="momentum-stat-label">Model Fit (R²)</div>
                              <div className="momentum-stat-value">
                                {(ins.r_squared * 100).toFixed(1)}%
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ════════════════════════════════════
           PUBLICATION VENUES TAB
      ════════════════════════════════════ */}
      {subTab === 'venues' && (
        <div>
          {/* Loading */}
          {venuesLoading && !extracting && (
            <div className="card" style={{ textAlign: 'center', padding: '3rem' }}>
              <span className="spinner" style={{ margin: '0 auto' }} />
              <p style={{ marginTop: '1rem', color: 'var(--text-muted)' }}>Loading venue data...</p>
            </div>
          )}

          {/* Error */}
          {venuesError && (
            <div className="card" style={{ textAlign: 'center', padding: '2rem', marginBottom: '1rem' }}>
              <p style={{ color: 'var(--error)' }}><span className="material-symbols-outlined" style={{ verticalAlign: 'middle' }}>warning</span> {venuesError}</p>
            </div>
          )}

          {/* Extraction prompt */}
          {venueStatus && !venueStatus.available && !extracting && !venuesLoading && (
            <div className="card">
              <div style={{ textAlign: 'center', padding: '2rem' }}>
                <div style={{ width: 64, height: 64, margin: '0 auto .75rem', background: 'var(--surface-alt)', borderRadius: 'var(--radius)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  <svg width="28" height="28" fill="none" stroke="var(--primary)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
                </div>
                <h3 style={{ marginBottom: '.5rem' }}>Venue Data Not Available</h3>
                <p style={{ color: 'var(--text-muted)', marginBottom: '1.5rem', maxWidth: '500px', margin: '0 auto 1.5rem' }}>
                  Publication venue information hasn&apos;t been extracted yet. This process will analyze each paper
                  to identify its publication venue.
                </p>
                <button className="btn btn-primary" onClick={startExtraction}>
                  Extract Venues
                </button>
              </div>
            </div>
          )}

          {/* Extraction in progress */}
          {extracting && (
            <div className="card" style={{ textAlign: 'center', padding: '2rem' }}>
              <span className="spinner" style={{ margin: '0 auto' }} />
              <p style={{ marginTop: '1rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
                Extracting venue data...
              </p>
              <div className="progress-bar" style={{ marginBottom: '.5rem' }}>
                <div
                  className="progress-fill"
                  style={{
                    width: `${
                      extractionProgress.total > 0
                        ? (extractionProgress.progress / extractionProgress.total) * 100
                        : 0
                    }%`,
                  }}
                />
              </div>
              <p style={{ fontSize: '.85rem', color: 'var(--text-muted)' }}>
                Processing {extractionProgress.progress} of {extractionProgress.total} papers (
                {extractionProgress.total > 0
                  ? Math.round((extractionProgress.progress / extractionProgress.total) * 100)
                  : 0}
                %)
              </p>
            </div>
          )}

          {/* Venue data loaded */}
          {venueData && !venuesLoading && (
            <div>
              {/* Venue stats — 4 cards */}
              {venueStats && (
                <div className="grid-4" style={{ marginBottom: '1.5rem' }}>
                  <div className="stat-card">
                    <div className="stat-label">Total Papers</div>
                    <div className="stat-value">{venueStats.total_papers}</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Unique Venues</div>
                    <div className="stat-value">{venueStats.unique_venues}</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Known Venues</div>
                    <div className="stat-value">{venueStats.known_venues}</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Unknown</div>
                    <div className="stat-value">{venueStats.unknown_venues}</div>
                  </div>
                </div>
              )}

              {/* Venue chart */}
              {venueData.chart_data && (
                <div className="card" style={{ marginBottom: '1.5rem' }}>
                  <h3 className="card-title">Publications per Year by Venue</h3>
                  <Line
                    data={{
                      labels: venueData.chart_data.labels || [],
                      datasets: (venueData.chart_data.datasets || []).map((ds: any) => ({
                        ...ds,
                        tension: 0.3,
                        pointRadius: 3,
                      })),
                    }}
                    options={darkChartOptions('Number of Publications')}
                  />
                </div>
              )}

              {/* Top venues list */}
              {topVenues && topVenues.length > 0 && (
                <div className="card" style={{ marginBottom: '1.5rem' }}>
                  <h3 className="card-title">Top Publication Venues</h3>
                  <div className="venue-top-list">
                    {topVenues.map((v: any, i: number) => (
                      <div key={i} className="venue-list-item">
                        <span className="venue-rank">{i + 1}.</span>
                        <span className="venue-name-text">{v.venue}</span>
                        <span className="venue-count-badge">{v.count} papers</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* ── Venue-Topic Analysis Section ── */}
              <div className="card" style={{ marginBottom: '1.5rem' }}>
                <h3 className="card-title">Venue-Topic Specialization</h3>
                <p style={{ color: 'var(--text-muted)', fontSize: '.9rem', marginBottom: '1.25rem' }}>
                  Discover which publication venues focus on specific research topics
                </p>

                {venueTopicLoading && (
                  <div style={{ textAlign: 'center', padding: '2rem' }}>
                    <span className="spinner" style={{ margin: '0 auto' }} />
                    <p style={{ marginTop: '1rem', color: 'var(--text-muted)' }}>
                      Analyzing venue-topic relationships...
                    </p>
                  </div>
                )}

                {venueTopicAnalysis && !venueTopicLoading && (
                  <div>
                    {/* Insights */}
                    {venueTopicAnalysis.insights && venueTopicAnalysis.insights.length > 0 && (
                      <div className="venue-topic-insights-grid">
                        {venueTopicAnalysis.insights.map((ins: any, i: number) => (
                          <div key={i} className="venue-topic-insight-card">
                            <div className="insight-header">
                              <span className="insight-icon">{ins.icon}</span>
                              <span className="insight-title">{ins.title}</span>
                            </div>
                            <div
                              className="insight-text"
                              dangerouslySetInnerHTML={{ __html: formatInsightText(ins.text) }}
                            />
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Heatmap */}
                    {venueTopicAnalysis.heatmap &&
                      venueTopicAnalysis.heatmap.matrix &&
                      venueTopicAnalysis.heatmap.matrix.length > 0 && (
                        <div style={{ marginTop: '1.5rem' }}>
                          <h4 style={{ marginBottom: '.75rem', display: 'flex', alignItems: 'center', gap: '.5rem' }}>
                            Topic Distribution Heatmap
                          </h4>
                          <div className="heatmap-scroll">
                            <table className="heatmap-table">
                              <thead>
                                <tr>
                                  <th className="heatmap-venue-header">Venue</th>
                                  {venueTopicAnalysis.heatmap.topics.map((t: string, ti: number) => (
                                    <th key={ti} title={t}>
                                      {t}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {venueTopicAnalysis.heatmap.matrix.map((row: number[], ri: number) => (
                                  <tr key={ri}>
                                    <td
                                      className="heatmap-venue-name"
                                      title={venueTopicAnalysis.heatmap.venues[ri]}
                                    >
                                      {venueTopicAnalysis.heatmap.venues[ri]}
                                    </td>
                                    {row.map((val: number, ci: number) => {
                                      const c = heatmapColor(val);
                                      return (
                                        <td key={ci}>
                                          <span
                                            className="heatmap-cell"
                                            style={{ background: c.bg, color: c.text }}
                                          >
                                            {val > 0 ? `${val.toFixed(0)}%` : '-'}
                                          </span>
                                        </td>
                                      );
                                    })}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                    {/* Venue specialization cards */}
                    {venueTopicAnalysis.venue_topic_data &&
                      venueTopicAnalysis.venue_topic_data.length > 0 && (
                        <div style={{ marginTop: '1.5rem' }}>
                          <h4
                            style={{
                              marginBottom: '.75rem',
                              display: 'flex',
                              alignItems: 'center',
                              gap: '.5rem',
                            }}
                          >
                            Venue Specializations
                          </h4>
                          <div className="venue-cards-grid">
                            {venueTopicAnalysis.venue_topic_data
                              .slice(0, 8)
                              .map((vd: any, i: number) => (
                                <div key={i} className="venue-topic-card">
                                  <div className="vtc-header">
                                    <span className="vtc-name" title={vd.venue}>
                                      {vd.display_name}
                                    </span>
                                    <span className="vtc-count">{vd.total_papers} papers</span>
                                  </div>

                                  {vd.primary_topic && (
                                    <div className="vtc-primary">
                                      <div className="vtc-primary-label">Primary Focus</div>
                                      <div className="vtc-primary-row">
                                        <span className="vtc-primary-topic">
                                          {vd.primary_topic.topic}
                                        </span>
                                        <span className="vtc-primary-pct">
                                          {vd.primary_topic.percentage}%
                                        </span>
                                      </div>
                                    </div>
                                  )}

                                  <div className="vtc-bars">
                                    {vd.topic_breakdown.slice(0, 4).map((tb: any, bi: number) => (
                                      <div key={bi} className="vtc-bar-row">
                                        <span className="vtc-bar-label" title={tb.topic}>
                                          {tb.topic}
                                        </span>
                                        <div className="vtc-bar-wrapper">
                                          <div
                                            className="vtc-bar-fill"
                                            style={{
                                              width: `${tb.percentage}%`,
                                              background: BAR_COLORS[bi % BAR_COLORS.length],
                                            }}
                                          />
                                        </div>
                                        <span className="vtc-bar-val">{tb.percentage}%</span>
                                      </div>
                                    ))}
                                  </div>
                                </div>
                              ))}
                          </div>
                        </div>
                      )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
