import React, { useEffect, useState } from 'react';
import { BarChart3, Boxes, TrendingUp, AlertTriangle } from 'lucide-react';
import {
  getBestSelling,
  getInventoryReport,
  getLowStockReport,
  getMonthlySales,
  getSlowMoving,
  getStockByWarehouse,
  getValueByCategory,
  getWarehouseSurplus,
  listRecords,
} from '../api';
import { BarList, Empty, PageHeading, StatusPill, Table, fmtCurrency } from '../components/Common';

const TABS = [
  ['inventory', 'Inventory Valuation'],
  ['warehouse', 'By Warehouse ($group)'],
  ['category', 'By Category ($group)'],
  ['best', 'Best Selling'],
  ['slow', 'Slow Moving'],
  ['monthly', 'Monthly Trends ($dateTrunc)'],
  ['health', 'Low Stock & Surplus'],
];

export default function ReportsPage() {
  const [tab, setTab] = useState('inventory');
  const [warehouses, setWarehouses] = useState([]);
  const [categories, setCategories] = useState([]);
  const [filters, setFilters] = useState({
    warehouseId: '',
    category: '',
    startDate: '',
    endDate: '',
    days: 30,
    maxUnitsSold: 5,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [data, setData] = useState({
    inventory: null,
    warehouse: null,
    category: null,
    best: null,
    slow: null,
    monthly: null,
    lowStock: null,
    surplus: null,
  });

  useEffect(() => {
    Promise.all([listRecords('warehouses'), listRecords('products')])
      .then(([w, p]) => {
        setWarehouses(w.data);
        const cats = Array.from(new Set(p.data.map((x) => x.category).filter(Boolean))).sort();
        setCategories(cats);
      })
      .catch(() => {});
  }, []);

  const loadReports = () => {
    setLoading(true);
    setError('');
    const whParam = filters.warehouseId ? { warehouseId: filters.warehouseId } : {};
    const catParam = filters.category ? { category: filters.category } : {};
    const dateParams = {
      ...(filters.startDate ? { startDate: filters.startDate } : {}),
      ...(filters.endDate ? { endDate: filters.endDate } : {}),
    };

    Promise.all([
      getInventoryReport({ ...whParam, ...catParam }),
      getStockByWarehouse(),
      getValueByCategory(whParam),
      getBestSelling({ ...whParam, ...dateParams }),
      getSlowMoving({ days: filters.days, maxUnitsSold: filters.maxUnitsSold, ...catParam }),
      getMonthlySales({ ...whParam, ...dateParams }),
      getLowStockReport({ ...whParam, ...catParam }),
      getWarehouseSurplus({ ...whParam, ...catParam }),
    ])
      .then(([inv, wh, cat, best, slow, monthly, low, surp]) => {
        setData({
          inventory: inv.data,
          warehouse: wh.data,
          category: cat.data,
          best: best.data,
          slow: slow.data,
          monthly: monthly.data,
          lowStock: low.data,
          surplus: surp.data,
        });
      })
      .catch((e) => setError(e?.response?.data?.detail || 'Failed to load analytics reports'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadReports();
  }, [filters.warehouseId, filters.category, filters.startDate, filters.endDate, filters.days, filters.maxUnitsSold]);

  return (
    <>
      <PageHeading
        title="Reports & Analytics"
        subtitle="MongoDB aggregation pipelines ($group, $lookup, $unwind, $dateTrunc, $facet, $expr)"
        action={
          <button className="secondary" onClick={loadReports}>
            Refresh reports
          </button>
        }
      />

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-icon tint-0">
            <Boxes size={20} />
          </div>
          <div className="stat-label">Inventory Value</div>
          <div className="stat-value">
            {data.inventory ? fmtCurrency(data.inventory.totalValue) : '—'}
          </div>
          <div className="stat-foot">{data.inventory?.totalItems ?? 0} stock records</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-1">
            <TrendingUp size={20} />
          </div>
          <div className="stat-label">Sales Revenue</div>
          <div className="stat-value">
            {data.monthly ? fmtCurrency(data.monthly.totalRevenue) : '—'}
          </div>
          <div className="stat-foot">{data.monthly?.totalOrders ?? 0} completed/confirmed orders</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-3">
            <AlertTriangle size={20} />
          </div>
          <div className="stat-label">Low-Stock Alerts</div>
          <div className="stat-value">{data.lowStock?.totalLowStock ?? '—'}</div>
          <div className="stat-foot">Exact $facet count</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon tint-2">
            <BarChart3 size={20} />
          </div>
          <div className="stat-label">Surplus Units</div>
          <div className="stat-value">{data.surplus?.totalSurplusUnits ?? '—'}</div>
          <div className="stat-foot">{data.surplus?.totalSurplusRecords ?? 0} surplus records</div>
        </div>
      </div>

      <div className="panel">
        <div className="filter-bar">
          <div className="form-field">
            <label>Warehouse filter</label>
            <select
              value={filters.warehouseId}
              onChange={(e) => setFilters({ ...filters, warehouseId: e.target.value })}
            >
              <option value="">All warehouses</option>
              {warehouses.map((w) => (
                <option key={w.warehouseId} value={w.warehouseId}>
                  {w.name} ({w.warehouseId})
                </option>
              ))}
            </select>
          </div>
          <div className="form-field">
            <label>Category filter</label>
            <select
              value={filters.category}
              onChange={(e) => setFilters({ ...filters, category: e.target.value })}
            >
              <option value="">All categories</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div className="form-field">
            <label>Sales From</label>
            <input
              type="date"
              value={filters.startDate}
              onChange={(e) => setFilters({ ...filters, startDate: e.target.value })}
            />
          </div>
          <div className="form-field">
            <label>Sales To</label>
            <input
              type="date"
              value={filters.endDate}
              onChange={(e) => setFilters({ ...filters, endDate: e.target.value })}
            />
          </div>
        </div>

        <div className="tab-row">
          {TABS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={tab === id ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </div>

        {error && <div className="error-box">{error}</div>}
        {loading ? (
          <Empty text="Running MongoDB aggregation pipelines…" />
        ) : (
          <>
            {tab === 'inventory' &&
              (data.inventory?.rows?.length ? (
                <Table
                  headers={[
                    'Product',
                    'Category',
                    'Warehouse',
                    'Qty',
                    'Reserved',
                    'Available',
                    'Reorder',
                    'Unit Price',
                    'Value',
                  ]}
                  rows={data.inventory.rows.map((x) => [
                    x.productName || x.productId,
                    x.category || '—',
                    x.warehouseName || x.warehouseId,
                    x.quantity,
                    x.reservedQty || 0,
                    x.available,
                    x.reorderLevel,
                    fmtCurrency(x.unitPrice),
                    fmtCurrency(x.inventoryValue),
                  ])}
                />
              ) : (
                <Empty text="No stock records found for current filters." />
              ))}

            {tab === 'warehouse' && (
              <div className="stack">
                <BarList
                  items={(data.warehouse?.rows || []).map((r) => ({
                    label: `${r.warehouseName} (${r.warehouseId})`,
                    value: r.inventoryValue,
                  }))}
                  formatValue={fmtCurrency}
                />
                {data.warehouse?.rows?.length ? (
                  <Table
                    headers={[
                      'Warehouse',
                      'City',
                      'Products',
                      'Total Units',
                      'Reserved',
                      'Available',
                      'Inventory Value',
                    ]}
                    rows={data.warehouse.rows.map((r) => [
                      `${r.warehouseName} (${r.warehouseId})`,
                      r.city || '—',
                      r.totalProducts,
                      r.totalUnits,
                      r.totalReserved,
                      r.availableUnits,
                      fmtCurrency(r.inventoryValue),
                    ])}
                  />
                ) : (
                  <Empty text="No warehouse stock data yet." />
                )}
              </div>
            )}

            {tab === 'category' && (
              <div className="stack">
                <BarList
                  items={(data.category?.rows || []).map((r) => ({
                    label: r.category,
                    value: r.totalValue,
                  }))}
                  formatValue={fmtCurrency}
                />
                {data.category?.rows?.length ? (
                  <Table
                    headers={['Category', 'Products', 'Total Quantity', 'Avg Unit Price', 'Total Value']}
                    rows={data.category.rows.map((r) => [
                      <b>{r.category}</b>,
                      r.productCount,
                      r.totalQuantity,
                      fmtCurrency(r.avgUnitPrice),
                      fmtCurrency(r.totalValue),
                    ])}
                  />
                ) : (
                  <Empty text="No category inventory valuation data yet." />
                )}
              </div>
            )}

            {tab === 'best' &&
              (data.best?.rows?.length ? (
                <Table
                  headers={['Rank', 'Product', 'Category', 'Orders', 'Units Sold', 'Revenue']}
                  rows={data.best.rows.map((r) => [
                    `#${r.rank}`,
                    `${r.productName} (${r.productId})`,
                    r.category,
                    r.orderCount,
                    r.unitsSold,
                    fmtCurrency(r.revenue),
                  ])}
                />
              ) : (
                <Empty text="No completed/confirmed sales found for this filter." />
              ))}

            {tab === 'slow' && (
              <div className="stack">
                <div className="inline-controls">
                  <label>
                    Lookback days:
                    <input
                      type="number"
                      min="1"
                      max="3650"
                      value={filters.days}
                      onChange={(e) =>
                        setFilters({ ...filters, days: Number(e.target.value || 30) })
                      }
                    />
                  </label>
                  <label>
                    Max units sold:
                    <input
                      type="number"
                      min="0"
                      value={filters.maxUnitsSold}
                      onChange={(e) =>
                        setFilters({ ...filters, maxUnitsSold: Number(e.target.value || 0) })
                      }
                    />
                  </label>
                  <span className="muted-note">{data.slow?.rule}</span>
                </div>
                {data.slow?.rows?.length ? (
                  <Table
                    headers={[
                      'Product',
                      'Category',
                      'Units Sold (Period)',
                      'On Hand',
                      'Tied-up Value',
                      'Classification',
                    ]}
                    rows={data.slow.rows.map((r) => [
                      `${r.productName} (${r.productId})`,
                      r.category,
                      r.unitsSoldPeriod,
                      r.totalOnHand,
                      fmtCurrency(r.tiedUpValue),
                      <StatusPill status={r.velocityStatus} />,
                    ])}
                  />
                ) : (
                  <Empty text="No slow-moving products matched this rule." />
                )}
              </div>
            )}

            {tab === 'monthly' && (
              <div className="stack">
                <BarList
                  items={(data.monthly?.rows || []).map((r) => ({
                    label: r.month,
                    value: r.revenue,
                  }))}
                  formatValue={fmtCurrency}
                />
                {data.monthly?.rows?.length ? (
                  <Table
                    headers={['Month', 'Orders', 'Units Sold', 'Revenue', 'Avg Order Value']}
                    rows={data.monthly.rows.map((r) => [
                      <b>{r.month}</b>,
                      r.orderCount,
                      r.unitsSold,
                      fmtCurrency(r.revenue),
                      fmtCurrency(r.avgOrderValue),
                    ])}
                  />
                ) : (
                  <Empty text="No sales orders available to compute monthly trends." />
                )}
              </div>
            )}

            {tab === 'health' && (
              <div className="stack">
                <h4>Low-Stock Products ({data.lowStock?.totalLowStock ?? 0})</h4>
                {data.lowStock?.rows?.length ? (
                  <Table
                    headers={[
                      'Product',
                      'Warehouse',
                      'Available',
                      'Reorder Level',
                      'Shortfall',
                      'Severity',
                    ]}
                    rows={data.lowStock.rows.map((r) => [
                      `${r.productName} (${r.productId})`,
                      `${r.warehouseName} (${r.warehouseId})`,
                      r.available,
                      r.reorderLevel,
                      r.shortfall,
                      <StatusPill status={r.severity} />,
                    ])}
                  />
                ) : (
                  <Empty text="All warehouse stock levels are above their reorder thresholds." />
                )}

                <h4>Warehouse Surplus Analysis ({data.surplus?.totalSurplusRecords ?? 0})</h4>
                <p className="muted-note">{data.surplus?.rule}</p>
                {data.surplus?.rows?.length ? (
                  <Table
                    headers={[
                      'Product',
                      'Warehouse',
                      'Available',
                      'Reorder Level',
                      'Safe Buffer',
                      'Surplus Qty',
                    ]}
                    rows={data.surplus.rows.map((r) => [
                      `${r.productName} (${r.productId})`,
                      `${r.warehouseName} (${r.warehouseId})`,
                      r.available,
                      r.reorderLevel,
                      r.surplusThreshold,
                      <b>+{r.surplusQty}</b>,
                    ])}
                  />
                ) : (
                  <Empty text="No surplus warehouse stock detected." />
                )}
              </div>
            )}
          </>
        )}
      </div>
    </>
  );
}
