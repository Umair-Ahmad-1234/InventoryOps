import React, { useEffect, useState } from 'react';
import { Database, Layers, RefreshCw, ShieldCheck, Zap } from 'lucide-react';
import { getInsightsCollections, getInsightsExplain } from '../api';
import { Empty, PageHeading, StatusPill, Table } from '../components/Common';

export default function DbInsightsPage() {
  const [collectionsData, setCollectionsData] = useState(null);
  const [explainData, setExplainData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadInsights = () => {
    setLoading(true);
    setError('');
    Promise.all([getInsightsCollections(), getInsightsExplain()])
      .then(([c, e]) => {
        setCollectionsData(c.data);
        setExplainData(e.data);
      })
      .catch((err) => setError(err?.response?.data?.detail || 'Failed to load database insights'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadInsights();
  }, []);

  const summary = collectionsData?.summary;

  return (
    <>
      <PageHeading
        title="Database Insights"
        subtitle="MongoDB database summary, query execution status, and collection explorer"
        action={
          <button className="secondary" onClick={loadInsights}>
            <RefreshCw size={15} /> Refresh
          </button>
        }
      />

      {error && <div className="error-box">{error}</div>}

      {/* 1. Summary */}
      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-icon tint-0">
            <Database size={20} />
          </div>
          <div className="stat-label">Database</div>
          <div className="stat-value">{collectionsData?.databaseName || '—'}</div>
          <div className="stat-foot">
            {summary ? `MongoDB ${summary.serverVersion} · ${summary.status}` : 'Loading status…'}
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-1">
            <Layers size={20} />
          </div>
          <div className="stat-label">Collections</div>
          <div className="stat-value">{summary?.totalCollections ?? '—'}</div>
          <div className="stat-foot">Active domain collections</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-2">
            <Zap size={20} />
          </div>
          <div className="stat-label">Total Documents</div>
          <div className="stat-value">{summary?.totalDocuments ?? '—'}</div>
          <div className="stat-foot">Across all collections</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-3">
            <ShieldCheck size={20} />
          </div>
          <div className="stat-label">Indexes &amp; Validation</div>
          <div className="stat-value">{summary?.totalIndexes ?? '—'}</div>
          <div className="stat-foot">
            {summary
              ? `${summary.validatedCollections}/${summary.totalCollections} collections schema-validated`
              : 'Checking indexes…'}
          </div>
        </div>
      </div>

      {/* 2. Execution Status */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Execution Status</h3>
            <p>Query execution statistics from explain(&quot;executionStats&quot;) comparing indexed vs collection-scan plans</p>
          </div>
          <span className="pill info">Live Execution Stats</span>
        </div>
        {loading ? (
          <Empty text="Collecting query execution statistics…" />
        ) : explainData?.benchmarks?.length ? (
          <>
            {explainData.note && <p className="muted-note">{explainData.note}</p>}
            <div className="dashboard-grid">
              {explainData.benchmarks.map((b) => (
                <div className="sub-card" key={b.name}>
                  <h4>{b.name}</h4>
                  <p className="muted-note">
                    Collection: <b>{b.collection}</b> ({b.collectionDocs} docs) · Query:{' '}
                    <code>{JSON.stringify(b.query)}</code>
                  </p>
                  <Table
                    headers={['Metric', 'Indexed Query', 'Non-Indexed ($natural)']}
                    rows={[
                      [
                        'Scan Stage',
                        <StatusPill status={b.indexed.scanStage} />,
                        <StatusPill status={b.nonIndexed.scanStage} />,
                      ],
                      ['Index Used', b.indexed.indexUsed || 'None', b.nonIndexed.indexUsed || 'None'],
                      ['Docs Examined', b.indexed.totalDocsExamined, b.nonIndexed.totalDocsExamined],
                      ['Keys Examined', b.indexed.totalKeysExamined, b.nonIndexed.totalKeysExamined],
                      ['Docs Returned', b.indexed.nReturned, b.nonIndexed.nReturned],
                      [
                        'Execution Time (ms)',
                        `${b.indexed.executionTimeMillis} ms`,
                        `${b.nonIndexed.executionTimeMillis} ms`,
                      ],
                    ]}
                  />
                </div>
              ))}
            </div>
          </>
        ) : (
          <Empty text="Unable to load execution status." />
        )}
      </div>

      {/* 3. Collection Explorer */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Collection Explorer</h3>
            <p>Live document counts, index details, and schema validation status across all collections</p>
          </div>
          <span className="pill success">Live Metadata</span>
        </div>
        {loading ? (
          <Empty text="Inspecting MongoDB collections…" />
        ) : collectionsData?.collections?.length ? (
          <Table
            headers={[
              'Collection',
              'Documents',
              'Indexes',
              'Index Specifications',
              'Schema Validation',
              'Required Fields',
            ]}
            rows={collectionsData.collections.map((c) => [
              <b>{c.name}</b>,
              c.documentCount,
              c.indexCount,
              <span className="wrap-cell">
                {c.indexes
                  .map(
                    (idx) =>
                      `${idx.name}${idx.unique ? ' [unique]' : ''}${idx.sparse ? ' [sparse]' : ''}`
                  )
                  .join(', ')}
              </span>,
              <StatusPill
                status={c.validationEnabled ? `${c.validationLevel} / ${c.validationAction}` : 'off'}
              />,
              <span className="wrap-cell">{(c.requiredFields || []).join(', ') || '—'}</span>,
            ])}
          />
        ) : (
          <Empty text="Unable to inspect collections." />
        )}
      </div>
    </>
  );
}
