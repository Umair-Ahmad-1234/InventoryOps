import React, { useEffect, useMemo, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import {
  createSalesOrder,
  listRecords,
  listSalesOrders,
  updateSalesOrderStatus,
} from '../api';
import { Empty, PageHeading, StatusPill, Table, fmtCurrency, fmtDate } from '../components/Common';

export default function SalesOrdersPage() {
  const [orders, setOrders] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [products, setProducts] = useState([]);
  const [stocks, setStocks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');

  const [warehouseId, setWarehouseId] = useState('');
  const [status, setStatus] = useState('completed');
  const [notes, setNotes] = useState('');
  const [items, setItems] = useState([{ productId: '', qty: 1 }]);

  const loadAll = () => {
    setLoading(true);
    Promise.all([
      listSalesOrders(),
      listRecords('warehouses'),
      listRecords('products'),
      listRecords('warehouseStocks'),
    ])
      .then(([o, w, p, s]) => {
        setOrders(o.data);
        setWarehouses(w.data);
        setProducts(p.data);
        setStocks(s.data);
      })
      .catch((e) => setError(e?.response?.data?.detail || 'Failed to load sales data'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAll();
  }, []);

  const stockMap = useMemo(() => {
    const map = {};
    stocks.forEach((st) => {
      map[`${st.warehouseId}::${st.productId}`] =
        Number(st.quantity || 0) - Number(st.reservedQty || 0);
    });
    return map;
  }, [stocks]);

  const productMap = useMemo(() => {
    const map = {};
    products.forEach((p) => {
      map[p.productId] = p;
    });
    return map;
  }, [products]);

  const orderTotal = useMemo(
    () =>
      items.reduce((sum, it) => {
        const price = Number(productMap[it.productId]?.unitPrice || 0);
        return sum + price * Number(it.qty || 0);
      }, 0),
    [items, productMap]
  );

  const updateItem = (idx, field, val) => {
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, [field]: val } : it)));
  };

  const addItemRow = () => setItems((prev) => [...prev, { productId: '', qty: 1 }]);
  const removeItemRow = (idx) =>
    setItems((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== idx) : prev));

  async function submitOrder(e) {
    e.preventDefault();
    setError('');
    setMsg('');
    const validItems = items
      .filter((it) => it.productId && Number(it.qty) > 0)
      .map((it) => ({ productId: it.productId, qty: Number(it.qty) }));
    if (!warehouseId || !validItems.length) {
      setError('Select a warehouse and at least one product with quantity >= 1.');
      return;
    }
    setBusy(true);
    try {
      const res = await createSalesOrder({
        warehouseId,
        status,
        items: validItems,
        notes,
      });
      setMsg(
        `Sales order ${res.data.salesOrderId} created (${fmtCurrency(res.data.totalAmount)}). Stock deducted & movements logged atomically.`
      );
      setItems([{ productId: '', qty: 1 }]);
      setNotes('');
      loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to create sales order');
    } finally {
      setBusy(false);
    }
  }

  async function changeStatus(order, nextStatus) {
    if (
      nextStatus === 'cancelled' &&
      !window.confirm(
        `Cancel ${order.salesOrderId}? This will atomically restore deducted stock to ${order.warehouseId}.`
      )
    ) {
      return;
    }
    setError('');
    setMsg('');
    try {
      const res = await updateSalesOrderStatus(order.salesOrderId, nextStatus);
      setMsg(`Order ${res.data.salesOrderId} updated to "${res.data.status}".`);
      loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Status update failed');
    }
  }

  return (
    <>
      <PageHeading
        title="Sales Orders"
        subtitle="Transactional sales with live availability checks, atomic stock deduction, and movement audit logs"
      />

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Create sales order</h3>
            <p>All items are checked against Available Stock (Quantity − Reserved) inside a MongoDB transaction</p>
          </div>
          <span className="pill info">Transactional</span>
        </div>

        <form onSubmit={submitOrder} className="stack">
          <div className="form-grid">
            <div className="form-field">
              <label>Fulfillment Warehouse</label>
              <select
                required
                value={warehouseId}
                onChange={(e) => setWarehouseId(e.target.value)}
              >
                <option value="">Select warehouse</option>
                {warehouses.map((w) => (
                  <option key={w.warehouseId} value={w.warehouseId}>
                    {w.name} ({w.warehouseId})
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label>Initial Status</label>
              <select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="completed">completed</option>
                <option value="confirmed">confirmed</option>
                <option value="pending">pending</option>
              </select>
            </div>
          </div>

          <div className="line-items-box">
            <div className="line-items-head">
              <b>Order Items</b>
              <button type="button" className="secondary small" onClick={addItemRow}>
                <Plus size={14} /> Add product
              </button>
            </div>
            {items.map((it, idx) => {
              const avail =
                warehouseId && it.productId
                  ? stockMap[`${warehouseId}::${it.productId}`] ?? 0
                  : null;
              const price = Number(productMap[it.productId]?.unitPrice || 0);
              return (
                <div className="line-item-row" key={idx}>
                  <select
                    required
                    value={it.productId}
                    onChange={(e) => updateItem(idx, 'productId', e.target.value)}
                  >
                    <option value="">Select product</option>
                    {products.map((p) => {
                      const av = warehouseId ? stockMap[`${warehouseId}::${p.productId}`] ?? 0 : '—';
                      return (
                        <option key={p.productId} value={p.productId}>
                          {p.name} ({p.productId}) — {fmtCurrency(p.unitPrice)} · Avail: {av}
                        </option>
                      );
                    })}
                  </select>
                  <input
                    type="number"
                    min="1"
                    required
                    value={it.qty}
                    onChange={(e) => updateItem(idx, 'qty', e.target.value)}
                    placeholder="Qty"
                  />
                  <div className="line-meta">
                    {avail !== null && (
                      <span className={avail < Number(it.qty) ? 'text-danger' : 'text-ok'}>
                        Avail: {avail}
                      </span>
                    )}
                    <span>{fmtCurrency(price * Number(it.qty || 0))}</span>
                  </div>
                  <button
                    type="button"
                    className="icon-button"
                    onClick={() => removeItemRow(idx)}
                    disabled={items.length === 1}
                    title="Remove item"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              );
            })}
          </div>

          <div className="form-grid">
            <div className="form-field">
              <label>Notes (optional)</label>
              <input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Customer PO or dispatch note"
              />
            </div>
            <div className="form-field align-end">
              <div className="total-badge">
                <span>Order Total:</span>
                <b>{fmtCurrency(orderTotal)}</b>
              </div>
            </div>
          </div>

          {msg && <div className="success-box">{msg}</div>}
          {error && <div className="error-box">{error}</div>}

          <div className="form-actions">
            <button type="submit" className="primary" disabled={busy}>
              {busy ? 'Processing transaction…' : 'Submit Sales Order'}
            </button>
          </div>
        </form>
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Sales order history</h3>
            <p>{orders.length} orders recorded</p>
          </div>
          <button className="secondary" onClick={loadAll}>
            Refresh
          </button>
        </div>

        {loading ? (
          <Empty text="Loading sales orders…" />
        ) : orders.length ? (
          <Table
            headers={['Order ID', 'Warehouse', 'Items', 'Total', 'Status', 'Date', 'Actions']}
            rows={orders.map((o) => [
              <b>{o.salesOrderId}</b>,
              o.warehouseId,
              (o.items || []).map((i) => `${i.productId} ×${i.qty}`).join(', '),
              fmtCurrency(o.totalAmount),
              <StatusPill status={o.status} />,
              fmtDate(o.orderDate),
              <span className="actions">
                {o.status === 'pending' && (
                  <button
                    className="text-action"
                    onClick={() => changeStatus(o, 'confirmed')}
                  >
                    Confirm
                  </button>
                )}
                {(o.status === 'pending' || o.status === 'confirmed') && (
                  <button
                    className="text-action"
                    onClick={() => changeStatus(o, 'completed')}
                  >
                    Complete
                  </button>
                )}
                {o.status !== 'cancelled' && (
                  <button
                    className="text-action danger"
                    onClick={() => changeStatus(o, 'cancelled')}
                  >
                    Cancel & Restore
                  </button>
                )}
              </span>,
            ])}
          />
        ) : (
          <Empty text="No sales orders yet. Create one above to test transactional stock deduction." />
        )}
      </div>
    </>
  );
}
