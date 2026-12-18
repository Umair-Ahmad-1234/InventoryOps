import React from 'react';
import { Package, X } from 'lucide-react';

export function PageHeading({ title, subtitle, action }) {
  return (
    <div className="page-heading">
      <div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {action && <div className="heading-actions">{action}</div>}
    </div>
  );
}

export function Table({ headers, rows }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j}>{c ?? '—'}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Empty({ text }) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <Package size={20} />
      </div>
      {text}
    </div>
  );
}

export function Modal({ title, onClose, children, wide = false }) {
  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className={`modal ${wide ? 'wide' : ''}`}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-button" onClick={onClose} type="button">
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function StatusPill({ status }) {
  const s = String(status || '').toLowerCase();
  let cls = 'info';
  if (['completed', 'received', 'ok', 'ixscan', 'active', 'primary'].includes(s)) cls = 'success';
  else if (['partially_received', 'pending', 'ordered', 'medium', 'low-velocity'].includes(s)) cls = 'warning';
  else if (['cancelled', 'critical', 'high', 'collscan', 'no-sales', 'rejected'].includes(s)) cls = 'danger';
  return <span className={`pill ${cls}`}>{status}</span>;
}

export function BarList({ items, formatValue = (v) => v }) {
  if (!items || !items.length) return <Empty text="No data available for chart." />;
  const maxVal = Math.max(...items.map((x) => Number(x.value || 0)), 1);
  return (
    <div className="bar-list">
      {items.map((item) => {
        const pct = Math.max(2, Math.round((Number(item.value || 0) / maxVal) * 100));
        return (
          <div className="bar-row" key={item.label}>
            <div className="bar-meta">
              <b>{item.label}</b>
              <span>{formatValue(item.value)}</span>
            </div>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${pct}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function fmtCurrency(val) {
  return Number(val || 0).toLocaleString(undefined, {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 2,
  });
}

export function fmtDate(val) {
  if (!val) return '—';
  const d = new Date(val);
  if (Number.isNaN(d.getTime())) return String(val);
  return d.toLocaleDateString() + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}
