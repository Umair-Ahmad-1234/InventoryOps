import React, { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { createTransfer, listRecords } from '../api';
import { Empty, PageHeading, StatusPill, Table, fmtDate } from '../components/Common';

export default function TransfersPage() {
  const [searchParams] = useSearchParams();
  const [products, setProducts] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [stocks, setStocks] = useState([]);
  const [history, setHistory] = useState([]);
  const [form, setForm] = useState({
    fromWarehouseId: searchParams.get('from') || '',
    toWarehouseId: searchParams.get('to') || '',
    productId: searchParams.get('product') || '',
    qty: Number(searchParams.get('qty') || 1),
    notes: '',
  });
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const loadAll = () => {
    Promise.all([
      listRecords('products'),
      listRecords('warehouses'),
      listRecords('warehouseStocks'),
      listRecords('stockTransfers'),
    ])
      .then(([p, w, s, t]) => {
        setProducts(p.data);
        setWarehouses(w.data);
        setStocks(s.data);
        setHistory(t.data);
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadAll();
  }, []);

  const stockInfo = useMemo(() => {
    const map = {};
    stocks.forEach((s) => {
      map[`${s.warehouseId}::${s.productId}`] = {
        qty: Number(s.quantity || 0),
        reserved: Number(s.reservedQty || 0),
        available: Number(s.quantity || 0) - Number(s.reservedQty || 0),
      };
    });
    return map;
  }, [stocks]);

  const srcStock =
    form.fromWarehouseId && form.productId
      ? stockInfo[`${form.fromWarehouseId}::${form.productId}`] || { qty: 0, reserved: 0, available: 0 }
      : null;
  const dstStock =
    form.toWarehouseId && form.productId
      ? stockInfo[`${form.toWarehouseId}::${form.productId}`] || { qty: 0, reserved: 0, available: 0 }
      : null;

  async function submit(e) {
    e.preventDefault();
    setError('');
    setResult(null);
    setBusy(true);
    try {
      const res = await createTransfer({
        fromWarehouseId: form.fromWarehouseId,
        toWarehouseId: form.toWarehouseId,
        items: [{ productId: form.productId, qty: Number(form.qty) }],
        notes: form.notes,
      });
      setResult(res.data);
      loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Transfer failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeading
        title="Stock Transfers"
        subtitle="Move inventory safely between warehouses with availability guards and compensating recovery"
      />

      <div className="panel transfer-panel">
        <div className="panel-head">
          <div>
            <h3>Execute inter-warehouse transfer</h3>
            <p>Validates source availability, updates source and destination stock, and logs dual stock movements</p>
          </div>
          <span className="pill info">Stock Transfer</span>
        </div>

        <form onSubmit={submit} className="form-grid">
          <div className="form-field">
            <label>From warehouse (source)</label>
            <select
              required
              value={form.fromWarehouseId}
              onChange={(e) => setForm({ ...form, fromWarehouseId: e.target.value })}
            >
              <option value="">Select source</option>
              {warehouses.map((w) => (
                <option key={w.warehouseId} value={w.warehouseId}>
                  {w.name} ({w.warehouseId})
                </option>
              ))}
            </select>
          </div>

          <div className="form-field">
            <label>To warehouse (destination)</label>
            <select
              required
              value={form.toWarehouseId}
              onChange={(e) => setForm({ ...form, toWarehouseId: e.target.value })}
            >
              <option value="">Select destination</option>
              {warehouses.map((w) => (
                <option key={w.warehouseId} value={w.warehouseId}>
                  {w.name} ({w.warehouseId})
                </option>
              ))}
            </select>
          </div>

          <div className="form-field">
            <label>Product</label>
            <select
              required
              value={form.productId}
              onChange={(e) => setForm({ ...form, productId: e.target.value })}
            >
              <option value="">Select product</option>
              {products.map((p) => {
                const av = form.fromWarehouseId
                  ? stockInfo[`${form.fromWarehouseId}::${p.productId}`]?.available ?? 0
                  : '—';
                return (
                  <option key={p.productId} value={p.productId}>
                    {p.name} ({p.productId}) · Source Avail: {av}
                  </option>
                );
              })}
            </select>
          </div>

          <div className="form-field">
            <label>Quantity to transfer</label>
            <input
              type="number"
              min="1"
              required
              value={form.qty}
              onChange={(e) => setForm({ ...form, qty: e.target.value })}
            />
          </div>

          {(srcStock || dstStock) && (
            <div className="form-field full">
              <div className="snapshot-strip">
                {srcStock && (
                  <div>
                    <small>Source ({form.fromWarehouseId})</small>
                    <b>
                      Qty {srcStock.qty} · Reserved {srcStock.reserved} · Available {srcStock.available}
                    </b>
                  </div>
                )}
                {dstStock && (
                  <div>
                    <small>Destination ({form.toWarehouseId})</small>
                    <b>
                      Qty {dstStock.qty} · Reserved {dstStock.reserved} · Available {dstStock.available}
                    </b>
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="form-field full">
            <label>Notes (optional)</label>
            <textarea
              rows={2}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </div>

          <div className="form-actions">
            <button type="submit" className="primary" disabled={busy}>
              {busy ? 'Executing transfer…' : 'Execute transfer'}
            </button>
          </div>
        </form>

        {result && (
          <div className="success-box">
            <b>Transfer completed: {result.transferId}</b>
            {(result.stockSnapshots || []).map((snap) => (
              <div key={snap.productId} className="snap-line">
                {snap.productId} (×{snap.qty}): {result.fromWarehouseId} {snap.sourceBefore} →{' '}
                {snap.sourceAfter} | {result.toWarehouseId} {snap.destinationBefore} →{' '}
                {snap.destinationAfter}
              </div>
            ))}
          </div>
        )}
        {error && <div className="error-box">{error}</div>}
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Transfer history</h3>
            <p>{history.length} transfer records</p>
          </div>
          <button className="secondary" onClick={loadAll}>
            Refresh
          </button>
        </div>
        {history.length ? (
          <Table
            headers={['Transfer ID', 'From', 'To', 'Items', 'Status', 'Date']}
            rows={history.map((r) => [
              <b>{r.transferId}</b>,
              r.fromWarehouseId,
              r.toWarehouseId,
              (r.items || []).map((i) => `${i.productId} ×${i.qty}`).join(', '),
              <StatusPill status={r.status} />,
              fmtDate(r.transferDate),
            ])}
          />
        ) : (
          <Empty text="No transfers recorded yet." />
        )}
      </div>
    </>
  );
}
