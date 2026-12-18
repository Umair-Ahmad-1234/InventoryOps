import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowLeftRight, Boxes, ClipboardList } from 'lucide-react';
import { getOptimizationSuggestions } from '../api';
import { Empty, PageHeading, StatusPill, Table, fmtCurrency } from '../components/Common';

export default function OptimizationPage() {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    setError('');
    getOptimizationSuggestions()
      .then((r) => setData(r.data))
      .catch((e) => setError(e?.response?.data?.detail || 'Failed to compute optimization suggestions'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const s = data?.summary || {};

  return (
    <>
      <PageHeading
        title="Stock Optimization"
        subtitle="Database-driven transfer and restocking recommendations (user confirmation required before execution)"
        action={
          <button className="secondary" onClick={load}>
            Recalculate
          </button>
        }
      />

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-icon tint-3">
            <AlertTriangle size={20} />
          </div>
          <div className="stat-label">Low-Stock Alerts</div>
          <div className="stat-value">{s.lowStockAlertCount ?? '—'}</div>
          <div className="stat-foot">Available ≤ Reorder Level</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-1">
            <Boxes size={20} />
          </div>
          <div className="stat-label">Surplus Warehouses</div>
          <div className="stat-value">{s.surplusWarehouseCount ?? '—'}</div>
          <div className="stat-foot">Available above safe buffer</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-0">
            <ArrowLeftRight size={20} />
          </div>
          <div className="stat-label">Suggested Transfers</div>
          <div className="stat-value">{s.transferRecommendationCount ?? '—'}</div>
          <div className="stat-foot">Rebalance from surplus</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-2">
            <ClipboardList size={20} />
          </div>
          <div className="stat-label">Suggested Purchases</div>
          <div className="stat-value">{s.purchaseRecommendationCount ?? '—'}</div>
          <div className="stat-foot">Replenish via supplier</div>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {loading ? (
        <div className="panel">
          <Empty text="Evaluating multi-warehouse stock levels…" />
        </div>
      ) : (
        <>
          <div className="panel">
            <div className="panel-head">
              <div>
                <h3>Recommended Inter-Warehouse Transfers</h3>
                <p>Cover shortages using surplus stock in sibling warehouses before ordering new inventory</p>
              </div>
              <span className="pill info">Transfer First</span>
            </div>
            {data?.transferRecommendations?.length ? (
              <Table
                headers={[
                  'Priority',
                  'Product',
                  'From → To',
                  'Suggested Qty',
                  'Reasoning',
                  'Action',
                ]}
                rows={data.transferRecommendations.map((r) => [
                  <StatusPill status={r.priority} />,
                  `${r.productName} (${r.productId})`,
                  `${r.fromWarehouseName} → ${r.toWarehouseName}`,
                  <b>{r.suggestedQty}</b>,
                  <span className="wrap-cell">{r.reason}</span>,
                  <button
                    className="primary small"
                    onClick={() =>
                      navigate(
                        `/transfers?from=${encodeURIComponent(r.fromWarehouseId)}&to=${encodeURIComponent(r.toWarehouseId)}&product=${encodeURIComponent(r.productId)}&qty=${r.suggestedQty}`
                      )
                    }
                  >
                    Create Transfer
                  </button>,
                ])}
              />
            ) : (
              <Empty text="No inter-warehouse transfers recommended right now." />
            )}
          </div>

          <div className="panel">
            <div className="panel-head">
              <div>
                <h3>Recommended Restocking Purchases</h3>
                <p>Products needing supplier procurement because no warehouse holds sufficient surplus</p>
              </div>
              <span className="pill warning">Supplier Restock</span>
            </div>
            {data?.purchaseRecommendations?.length ? (
              <Table
                headers={[
                  'Priority',
                  'Product',
                  'Warehouse',
                  'Suggested Qty',
                  'Suggested Supplier',
                  'Est. Cost',
                  'Reasoning',
                  'Action',
                ]}
                rows={data.purchaseRecommendations.map((r) => [
                  <StatusPill status={r.priority} />,
                  `${r.productName} (${r.productId})`,
                  `${r.warehouseName} (${r.warehouseId})`,
                  <b>{r.suggestedQty}</b>,
                  r.supplierId ? `${r.supplierName} (${r.leadTimeDays}d)` : r.supplierName,
                  fmtCurrency(r.estimatedCost),
                  <span className="wrap-cell">{r.reason}</span>,
                  <button
                    className="secondary small"
                    onClick={() =>
                      navigate(
                        `/purchases?warehouse=${encodeURIComponent(r.warehouseId)}&product=${encodeURIComponent(r.productId)}&qty=${r.suggestedQty}${r.supplierId ? `&supplier=${encodeURIComponent(r.supplierId)}` : ''}`
                      )
                    }
                  >
                    Create PO
                  </button>,
                ])}
              />
            ) : (
              <Empty text="No purchase restocking recommendations right now." />
            )}
          </div>

          <div className="dashboard-grid">
            <div className="panel">
              <div className="panel-head">
                <div>
                  <h3>Low-Stock Watchlist</h3>
                  <p>Warehouse-product combinations at or below reorder level</p>
                </div>
              </div>
              {data?.lowStockAlerts?.length ? (
                <Table
                  headers={['Product', 'Warehouse', 'Available', 'Reorder', 'Deficit', 'Priority']}
                  rows={data.lowStockAlerts.map((a) => [
                    a.productName,
                    a.warehouseId,
                    a.available,
                    a.reorderLevel,
                    a.deficitQty,
                    <StatusPill status={a.priority} />,
                  ])}
                />
              ) : (
                <Empty text="All stocks are healthy." />
              )}
            </div>

            <div className="panel">
              <div className="panel-head">
                <div>
                  <h3>Surplus Warehouses</h3>
                  <p>Warehouses holding stock above their safety buffer</p>
                </div>
              </div>
              {data?.surplusWarehouses?.length ? (
                <Table
                  headers={['Product', 'Warehouse', 'Available', 'Buffer', 'Surplus']}
                  rows={data.surplusWarehouses.map((sRow) => [
                    sRow.productName,
                    sRow.warehouseId,
                    sRow.available,
                    sRow.surplusThreshold,
                    <b>+{sRow.surplusQty}</b>,
                  ])}
                />
              ) : (
                <Empty text="No surplus inventory identified." />
              )}
            </div>
          </div>
        </>
      )}
    </>
  );
}
