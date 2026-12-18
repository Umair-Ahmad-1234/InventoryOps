import React, { useEffect, useState } from 'react';
import { Database, ShieldCheck, Zap, RefreshCw, Layers, Play } from 'lucide-react';
import {
  getInsightsAggregations,
  getInsightsCollections,
  getInsightsExplain,
  runInsightsTransactionDemo,
  runInsightsValidationDemo,
  seedDemoData,
} from '../api';
import { Empty, PageHeading, StatusPill, Table } from '../components/Common';

export default function DbInsightsPage() {
  const [collectionsData, setCollectionsData] = useState(null);
  const [aggData, setAggData] = useState(null);
  const [explainData, setExplainData] = useState(null);
  const [validationResult, setValidationResult] = useState(null);
  const [txResult, setTxResult] = useState(null);
  const [seedMsg, setSeedMsg] = useState('');
  const [activeAgg, setActiveAgg] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState('');
  const [error, setError] = useState('');

  const loadInsights = () => {
    setLoading(true);
    setError('');
    Promise.all([
      getInsightsCollections(),
      getInsightsAggregations(),
      getInsightsExplain(),
    ])
      .then(([c, a, e]) => {
        setCollectionsData(c.data);
        setAggData(a.data);
        setExplainData(e.data);
      })
      .catch((err) => setError(err?.response?.data?.detail || 'Failed to load database insights'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadInsights();
  }, []);

  async function handleSeed() {
    setBusyAction('seed');
    setError('');
    setSeedMsg('');
    try {
      const r = await seedDemoData();
      const total = Object.values(r.data.inserted || {}).reduce((a, b) => a + b, 0);
      setSeedMsg(
        total > 0
          ? `Inserted ${total} demo documents across collections (existing data untouched).`
          : 'Demo dataset already exists — no duplicate records inserted.'
      );
      loadInsights();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Demo seed failed');
    } finally {
      setBusyAction('');
    }
  }

  async function handleValidationDemo() {
    setBusyAction('validation');
    setError('');
    try {
      const r = await runInsightsValidationDemo();
      setValidationResult(r.data);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Validation demo failed');
    } finally {
      setBusyAction('');
    }
  }

  async function handleTxDemo(mode) {
    setBusyAction(`tx-${mode}`);
    setError('');
    try {
      const r = await runInsightsTransactionDemo({ mode, qty: 10 });
      setTxResult(r.data);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Transaction demo failed');
    } finally {
      setBusyAction('');
    }
  }

  const rs = collectionsData?.replicaSet;
  const currentAgg = aggData?.demos?.[activeAgg];

  return (
    <>
      <PageHeading
        title="Database Insights"
        subtitle="Live MongoDB Advanced DBMS showcase — collections, indexes, $jsonSchema validation, aggregations, explain() & ACID transactions"
        action={
          <>
            <button
              className="primary"
              onClick={handleSeed}
              disabled={busyAction === 'seed'}
            >
              <Database size={15} /> {busyAction === 'seed' ? 'Seeding…' : 'Load Demo Dataset'}
            </button>
            <button className="secondary" onClick={loadInsights}>
              <RefreshCw size={15} /> Refresh
            </button>
          </>
        }
      />

      {seedMsg && <div className="success-box">{seedMsg}</div>}
      {error && <div className="error-box">{error}</div>}

      {rs && (
        <div className="info-banner" style={{ marginTop: 0, marginBottom: 19 }}>
          <Layers size={19} />
          <div>
            <b>
              MongoDB Database: {collectionsData.databaseName} · Replica Set:{' '}
              {rs.setName || 'Standalone'} · Writable Primary:{' '}
              {rs.isWritablePrimary ? 'Yes' : 'No'} · Multi-Document Transactions:{' '}
              {rs.transactionsSupported ? 'Enabled' : 'Unavailable'}
            </b>
            <p>
              Members:{' '}
              {(rs.members || []).length
                ? rs.members.map((m) => `${m.name} (${m.stateStr})`).join(', ')
                : 'Single instance'}
            </p>
          </div>
        </div>
      )}

      {/* 12.1 Collection Explorer */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>1. Collection Explorer (8 Domain Collections)</h3>
            <p>Live document counts, active indexes, and MongoDB $jsonSchema validation status</p>
          </div>
          <span className="pill info">Live Metadata</span>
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
              '$jsonSchema Validation',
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

      {/* 12.3 Aggregation Demonstrations */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>2. Live Aggregation Pipeline Showcases</h3>
            <p>Predefined safe pipelines demonstrating $group, $lookup, $facet, $expr, and $dateTrunc</p>
          </div>
          <span className="pill info">Read-Only Pipelines</span>
        </div>
        <div className="tab-row">
          {(aggData?.demos || []).map((d, idx) => (
            <button
              key={d.id}
              type="button"
              className={activeAgg === idx ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setActiveAgg(idx)}
            >
              {d.title}
            </button>
          ))}
        </div>
        {currentAgg ? (
          <div className="stack">
            <p className="muted-note">{currentAgg.purpose}</p>
            <div className="chip-row">
              {currentAgg.operators.map((op) => (
                <code className="op-chip" key={op}>
                  {op}
                </code>
              ))}
              <span className="muted-note">({currentAgg.resultCount} matching rows)</span>
            </div>
            {currentAgg.results?.length ? (
              <pre className="json-box">{JSON.stringify(currentAgg.results, null, 2)}</pre>
            ) : (
              <Empty text="No matching records yet — click 'Load Demo Dataset' above to populate sample data." />
            )}
          </div>
        ) : (
          <Empty text="Loading aggregation showcases…" />
        )}
      </div>

      {/* 12.4 Index Performance Benchmark */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>3. Index Performance Benchmark — explain(&quot;executionStats&quot;)</h3>
            <p>Compares live indexed query execution (IXSCAN) against forced collection scan (COLLSCAN)</p>
          </div>
          <Zap size={18} className="muted" />
        </div>
        {explainData?.note && <p className="muted-note">{explainData.note}</p>}
        <div className="dashboard-grid">
          {(explainData?.benchmarks || []).map((b) => (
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
      </div>

      {/* 12.5 Schema Validation Demo & 12.6 Transaction Demo */}
      <div className="dashboard-grid">
        <div className="panel">
          <div className="panel-head">
            <div>
              <h3>4. MongoDB $jsonSchema Validation Demo</h3>
              <p>Runs valid & invalid inserts on an isolated demo collection with warehouseStocks schema</p>
            </div>
            <ShieldCheck size={18} className="muted" />
          </div>
          <button
            className="primary"
            onClick={handleValidationDemo}
            disabled={busyAction === 'validation'}
          >
            <Play size={14} />{' '}
            {busyAction === 'validation' ? 'Running test…' : 'Run Validation Test'}
          </button>

          {validationResult && (
            <div className="stack" style={{ marginTop: 14 }}>
              <div className="success-box">
                <b>Valid document accepted</b> (insertedId: {validationResult.validTest.insertedId}
                , cleaned up automatically)
                <pre className="json-box small">
                  {JSON.stringify(validationResult.validTest.document, null, 2)}
                </pre>
              </div>
              <div className="error-box">
                <b>
                  Invalid document rejected by MongoDB (code{' '}
                  {validationResult.invalidTest.errorCode})
                </b>
                <pre className="json-box small">
                  {JSON.stringify(validationResult.invalidTest.document, null, 2)}
                </pre>
                <div className="muted-note" style={{ color: '#9f2c3a', marginTop: 6 }}>
                  {validationResult.invalidTest.message}
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="panel">
          <div className="panel-head">
            <div>
              <h3>5. ACID Transaction Demo (Commit & Rollback)</h3>
              <p>Executes a real replica-set transaction on an isolated demo pair (rs0)</p>
            </div>
            <span className="pill info">ACID</span>
          </div>
          <div className="actions">
            <button
              className="primary"
              onClick={() => handleTxDemo('commit')}
              disabled={busyAction.startsWith('tx-')}
            >
              <Play size={14} /> Run Commit Demo
            </button>
            <button
              className="secondary"
              onClick={() => handleTxDemo('rollback')}
              disabled={busyAction.startsWith('tx-')}
            >
              <Play size={14} /> Run Rollback Demo
            </button>
          </div>

          {txResult && (
            <div className="stack" style={{ marginTop: 14 }}>
              <div className={txResult.integrityVerified ? 'success-box' : 'error-box'}>
                <b>
                  Mode: {txResult.mode.toUpperCase()} ·{' '}
                  {txResult.committed ? 'COMMITTED' : 'ROLLED BACK'} · Integrity Verified:{' '}
                  {txResult.integrityVerified ? 'YES' : 'NO'}
                </b>
                <p style={{ margin: '6px 0 0' }}>Target: {txResult.target}</p>
              </div>
              <Table
                headers={['Warehouse', 'Before Transaction', 'After Transaction']}
                rows={[
                  [
                    txResult.before.sourceWarehouse,
                    txResult.before.sourceQuantity,
                    txResult.after.sourceQuantity,
                  ],
                  [
                    txResult.before.destinationWarehouse,
                    txResult.before.destinationQuantity,
                    txResult.after.destinationQuantity,
                  ],
                ]}
              />
              <ul className="op-list">
                {(txResult.operationsAttempted || []).map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ul>
              {txResult.errorMessage && (
                <div className="muted-note">Triggered failure: {txResult.errorMessage}</div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 12.7 Database Architecture Explanation */}
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>6. InventoryOps MongoDB Architecture Summary</h3>
            <p>How this system implements the Advanced DBMS proposal</p>
          </div>
        </div>
        <div className="arch-grid">
          <div className="arch-card">
            <h4>8 Domain Collections & Relationships</h4>
            <p>
              Products, Warehouses, Suppliers, WarehouseStocks, PurchaseOrders, SalesOrders,
              StockTransfers, and append-only StockMovements linked via consistent business keys
              (<code>productId</code>, <code>warehouseId</code>, <code>supplierId</code>).
            </p>
          </div>
          <div className="arch-card">
            <h4>Schema Validation & Indexes</h4>
            <p>
              All 8 collections enforce MongoDB <code>$jsonSchema</code> rules (blocking negative
              stock and malformed orders) alongside unique business-key and compound query indexes
              verified via <code>explain(&quot;executionStats&quot;)</code>.
            </p>
          </div>
          <div className="arch-card">
            <h4>Aggregation Pipelines</h4>
            <p>
              Multi-stage pipelines using <code>$lookup</code>, <code>$unwind</code>,{' '}
              <code>$group</code>, <code>$sum</code>, <code>$avg</code>, <code>$dateTrunc</code>,{' '}
              <code>$cond</code>, <code>$expr</code>, and <code>$facet</code> power all reports and
              optimization rules directly in MongoDB.
            </p>
          </div>
          <div className="arch-card">
            <h4>Replication & ACID Transactions</h4>
            <p>
              MongoDB 7 runs as a single-node replica set (<code>rs0</code>) inside Docker to
              enable snapshot-isolated multi-document ACID transactions for Sales, Purchase
              Receiving, and Stock Transfers. Sharding is intentionally omitted for semester scope.
            </p>
          </div>
        </div>
      </div>
    </>
  );
}
