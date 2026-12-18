import React, { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Plus, Trash2 } from 'lucide-react';
import {
  cancelPurchaseOrder,
  createPurchaseOrder,
  listPurchaseOrders,
  listRecords,
  receivePurchaseOrder,
} from '../api';
import {
  Empty,
  Modal,
  PageHeading,
  StatusPill,
  Table,
  fmtCurrency,
  fmtDate,
} from '../components/Common';

export default function PurchaseOrdersPage() {
  const [searchParams] = useSearchParams();
  const [orders, setOrders] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');

  const [supplierId, setSupplierId] = useState(searchParams.get('supplier') || '');
  const [warehouseId, setWarehouseId] = useState(searchParams.get('warehouse') || '');
  const [expectedDeliveryDate, setExpectedDeliveryDate] = useState('');
  const [notes, setNotes] = useState('');
  const [items, setItems] = useState([
    {
      productId: searchParams.get('product') || '',
      qty: Number(searchParams.get('qty') || 10),
      unitCost: 0,
    },
  ]);

  const [receiveTarget, setReceiveTarget] = useState(null);
  const [receiveQtys, setReceiveQtys] = useState({});

  const loadAll = () => {
    setLoading(true);
    Promise.all([
      listPurchaseOrders(),
      listRecords('suppliers'),
      listRecords('warehouses'),
      listRecords('products'),
    ])
      .then(([po, sup, wh, pr]) => {
        setOrders(po.data);
        setSuppliers(sup.data);
        setWarehouses(wh.data);
        setProducts(pr.data);
      })
      .catch((e) => setError(e?.response?.data?.detail || 'Failed to load purchase orders'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAll();
  }, []);

  const productMap = useMemo(() => {
    const m = {};
    products.forEach((p) => (m[p.productId] = p));
    return m;
  }, [products]);

  const totalCost = useMemo(
    () => items.reduce((s, it) => s + Number(it.qty || 0) * Number(it.unitCost || 0), 0),
    [items]
  );

  const updateItem = (idx, field, val) => {
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== idx) return it;
        const next = { ...it, [field]: val };
        if (field === 'productId' && productMap[val] && !Number(it.unitCost)) {
          next.unitCost = Number(productMap[val].unitPrice || 0);
        }
        return next;
      })
    );
  };

  const addItemRow = () => setItems((prev) => [...prev, { productId: '', qty: 10, unitCost: 0 }]);
  const removeItemRow = (idx) =>
    setItems((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== idx) : prev));

  async function submitPO(e) {
    e.preventDefault();
    setError('');
    setMsg('');
    const validItems = items
      .filter((it) => it.productId && Number(it.qty) > 0)
      .map((it) => ({
        productId: it.productId,
        qty: Number(it.qty),
        unitCost: Number(it.unitCost || 0),
      }));
    if (!supplierId || !warehouseId || !validItems.length) {
      setError('Select a supplier, receiving warehouse, and at least one item.');
      return;
    }
    setBusy(true);
    try {
      const res = await createPurchaseOrder({
        supplierId,
        warehouseId,
        items: validItems,
        expectedDeliveryDate: expectedDeliveryDate || null,
        notes,
      });
      setMsg(
        `Purchase order ${res.data.purchaseOrderId} created (status: ${res.data.status}). Stock will update when received.`
      );
      setItems([{ productId: '', qty: 10, unitCost: 0 }]);
      setNotes('');
      setExpectedDeliveryDate('');
      loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to create purchase order');
    } finally {
      setBusy(false);
    }
  }

  function openReceiveModal(po) {
    const initial = {};
    (po.items || []).forEach((it) => {
      const rem = Number(it.qty) - Number(it.receivedQty || 0);
      if (rem > 0) initial[it.productId] = rem;
    });
    setReceiveQtys(initial);
    setReceiveTarget(po);
    setError('');
  }

  async function submitReceive(e) {
    e.preventDefault();
    if (!receiveTarget) return;
    setError('');
    setMsg('');
    const receiveItems = Object.entries(receiveQtys)
      .filter(([, q]) => Number(q) > 0)
      .map(([productId, qty]) => ({ productId, qty: Number(qty) }));
    if (!receiveItems.length) {
      setError('Enter a positive receive quantity for at least one outstanding item.');
      return;
    }
    setBusy(true);
    try {
      const res = await receivePurchaseOrder(receiveTarget.purchaseOrderId, {
        items: receiveItems,
      });
      setMsg(
        `Received stock for ${res.data.purchaseOrderId} (status: ${res.data.status}). Warehouse stock & movements updated atomically.`
      );
      setReceiveTarget(null);
      loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Receiving failed');
    } finally {
      setBusy(false);
    }
  }

  async function handleCancel(po) {
    if (!window.confirm(`Cancel purchase order ${po.purchaseOrderId}?`)) return;
    setError('');
    setMsg('');
    try {
      await cancelPurchaseOrder(po.purchaseOrderId);
      setMsg(`Purchase order ${po.purchaseOrderId} cancelled.`);
      loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Cancel failed');
    }
  }

  return (
    <>
      <PageHeading
        title="Purchase Orders"
        subtitle="Issue supplier purchase orders and receive partial or full deliveries atomically into warehouse stock"
      />

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>New purchase order</h3>
            <p>Creating a PO records ordered stock; inventory increases only when goods are received</p>
          </div>
          <span className="pill warning">Receiving Workflow</span>
        </div>

        <form onSubmit={submitPO} className="stack">
          <div className="form-grid three">
            <div className="form-field">
              <label>Supplier</label>
              <select required value={supplierId} onChange={(e) => setSupplierId(e.target.value)}>
                <option value="">Select supplier</option>
                {suppliers.map((s) => (
                  <option key={s.supplierId} value={s.supplierId}>
                    {s.name} ({s.supplierId} · {s.leadTimeDays || 0}d lead)
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label>Receiving Warehouse</label>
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
              <label>Expected Delivery Date</label>
              <input
                type="date"
                value={expectedDeliveryDate}
                onChange={(e) => setExpectedDeliveryDate(e.target.value)}
              />
            </div>
          </div>

          <div className="line-items-box">
            <div className="line-items-head">
              <b>Line Items</b>
              <button type="button" className="secondary small" onClick={addItemRow}>
                <Plus size={14} /> Add product
              </button>
            </div>
            {items.map((it, idx) => (
              <div className="line-item-row po" key={idx}>
                <select
                  required
                  value={it.productId}
                  onChange={(e) => updateItem(idx, 'productId', e.target.value)}
                >
                  <option value="">Select product</option>
                  {products.map((p) => (
                    <option key={p.productId} value={p.productId}>
                      {p.name} ({p.productId})
                    </option>
                  ))}
                </select>
                <input
                  type="number"
                  min="1"
                  required
                  value={it.qty}
                  onChange={(e) => updateItem(idx, 'qty', e.target.value)}
                  placeholder="Qty"
                />
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  required
                  value={it.unitCost}
                  onChange={(e) => updateItem(idx, 'unitCost', e.target.value)}
                  placeholder="Unit Cost"
                />
                <span className="line-meta">{fmtCurrency(Number(it.qty) * Number(it.unitCost))}</span>
                <button
                  type="button"
                  className="icon-button"
                  onClick={() => removeItemRow(idx)}
                  disabled={items.length === 1}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
          </div>

          <div className="form-grid">
            <div className="form-field">
              <label>Notes (optional)</label>
              <input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Supplier quote or shipment reference"
              />
            </div>
            <div className="form-field align-end">
              <div className="total-badge">
                <span>Total PO Cost:</span>
                <b>{fmtCurrency(totalCost)}</b>
              </div>
            </div>
          </div>

          {msg && <div className="success-box">{msg}</div>}
          {error && <div className="error-box">{error}</div>}

          <div className="form-actions">
            <button type="submit" className="primary" disabled={busy}>
              {busy ? 'Creating…' : 'Create Purchase Order'}
            </button>
          </div>
        </form>
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Purchase orders</h3>
            <p>{orders.length} records</p>
          </div>
          <button className="secondary" onClick={loadAll}>
            Refresh
          </button>
        </div>

        {loading ? (
          <Empty text="Loading purchase orders…" />
        ) : orders.length ? (
          <Table
            headers={[
              'PO ID',
              'Supplier',
              'Warehouse',
              'Items (Received / Ordered)',
              'Total Cost',
              'Status',
              'Order Date',
              'Actions',
            ]}
            rows={orders.map((po) => {
              const canReceive = !['received', 'cancelled'].includes(po.status);
              const anyReceived = (po.items || []).some((it) => Number(it.receivedQty || 0) > 0);
              return [
                <b>{po.purchaseOrderId}</b>,
                po.supplierId,
                po.warehouseId,
                (po.items || [])
                  .map((i) => `${i.productId} (${i.receivedQty || 0}/${i.qty})`)
                  .join(', '),
                fmtCurrency(po.totalCost),
                <StatusPill status={po.status} />,
                fmtDate(po.orderDate),
                <span className="actions">
                  {canReceive && (
                    <button className="text-action" onClick={() => openReceiveModal(po)}>
                      Receive Stock
                    </button>
                  )}
                  {canReceive && !anyReceived && (
                    <button className="text-action danger" onClick={() => handleCancel(po)}>
                      Cancel
                    </button>
                  )}
                </span>,
              ];
            })}
          />
        ) : (
          <Empty text="No purchase orders yet. Create one above." />
        )}
      </div>

      {receiveTarget && (
        <Modal
          title={`Receive Goods — ${receiveTarget.purchaseOrderId}`}
          onClose={() => setReceiveTarget(null)}
        >
          <form onSubmit={submitReceive} className="stack">
            <p className="muted-note">
              Destination warehouse: <b>{receiveTarget.warehouseId}</b>. Enter full or partial
              quantities below to update stock and log movements atomically.
            </p>
            {(receiveTarget.items || []).map((it) => {
              const rem = Number(it.qty) - Number(it.receivedQty || 0);
              return (
                <div className="receive-row" key={it.productId}>
                  <div>
                    <b>{it.productName || it.productId}</b>
                    <small>
                      Ordered: {it.qty} · Received: {it.receivedQty || 0} · Outstanding: {rem}
                    </small>
                  </div>
                  <input
                    type="number"
                    min="0"
                    max={rem}
                    disabled={rem <= 0}
                    value={receiveQtys[it.productId] ?? 0}
                    onChange={(e) =>
                      setReceiveQtys((prev) => ({ ...prev, [it.productId]: e.target.value }))
                    }
                  />
                </div>
              );
            })}
            <div className="form-actions">
              <button
                type="button"
                className="secondary"
                onClick={() => setReceiveTarget(null)}
              >
                Cancel
              </button>
              <button type="submit" className="primary" disabled={busy}>
                {busy ? 'Receiving…' : 'Confirm Receipt'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
