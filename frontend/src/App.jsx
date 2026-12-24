import React, { useEffect, useState } from 'react';
import { Routes, Route, Navigate, NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Package,
  Warehouse,
  Users,
  ShoppingCart,
  ClipboardList,
  ArrowLeftRight,
  BarChart3,
  LogOut,
  Menu,
  X,
  Boxes,
  CircleAlert,
  Activity,
  Sparkles,
} from 'lucide-react';
import {
  login,
  getMe,
  getSummary,
  listRecords,
  createRecord,
  updateRecord,
  deleteRecord,
} from './api';
import { Empty, Modal, PageHeading, StatusPill, Table, fmtCurrency, fmtDate } from './components/Common';
import SalesOrdersPage from './pages/SalesOrdersPage';
import PurchaseOrdersPage from './pages/PurchaseOrdersPage';
import TransfersPage from './pages/TransfersPage';
import ReportsPage from './pages/ReportsPage';
import OptimizationPage from './pages/OptimizationPage';

const NUMERIC_FIELDS = [
  'unitPrice',
  'reorderLevel',
  'capacity',
  'leadTimeDays',
  'quantity',
  'reservedQty',
];

const nav = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/products', label: 'Products', icon: Package },
  { to: '/warehouses', label: 'Warehouses', icon: Warehouse },
  { to: '/suppliers', label: 'Suppliers', icon: Users },
  { to: '/stock', label: 'Stock Records', icon: Boxes },
  { to: '/movements', label: 'Movements', icon: Activity },
  { to: '/sales', label: 'Sales Orders', icon: ShoppingCart },
  { to: '/purchases', label: 'Purchase Orders', icon: ClipboardList },
  { to: '/transfers', label: 'Stock Transfers', icon: ArrowLeftRight },
  { to: '/optimization', label: 'Optimization', icon: Sparkles },
  { to: '/reports', label: 'Reports', icon: BarChart3 },
];

function App() {
  const [token, setToken] = useState(localStorage.getItem('inventoryops_token'));
  const [user, setUser] = useState(JSON.parse(localStorage.getItem('inventoryops_user') || 'null'));
  const [sessionNotice, setSessionNotice] = useState('');
  const [mobile, setMobile] = useState(false);

  const onLogin = (data) => {
    localStorage.setItem('inventoryops_token', data.access_token);
    localStorage.setItem('inventoryops_user', JSON.stringify(data.user));
    setSessionNotice('');
    setToken(data.access_token);
    setUser(data.user);
  };

  const logout = (notice = '') => {
    localStorage.removeItem('inventoryops_token');
    localStorage.removeItem('inventoryops_user');
    setToken(null);
    setUser(null);
    setSessionNotice(notice);
  };

  useEffect(() => {
    const handleUnauthorized = () => {
      logout('Your session expired. Please sign in again.');
    };
    window.addEventListener('inventoryops:unauthorized', handleUnauthorized);
    return () => window.removeEventListener('inventoryops:unauthorized', handleUnauthorized);
  }, []);

  useEffect(() => {
    if (!token) return;
    getMe()
      .then((r) => {
        setUser(r.data);
        localStorage.setItem('inventoryops_user', JSON.stringify(r.data));
      })
      .catch((err) => {
        if (err?.response?.status === 401) {
          logout('Your session expired. Please sign in again.');
        }
      });
  }, [token]);

  if (!token) return <Login onLogin={onLogin} notice={sessionNotice} />;
  const userInitial = (user?.username || 'A')[0].toUpperCase();

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobile ? 'open' : ''}`}>
        <div className="brand">
          <span className="brand-icon">
            <Boxes size={22} />
          </span>
          <span>
            Inventory<span className="brand-accent">Ops 5</span>
          </span>
          <button className="mobile-close" onClick={() => setMobile(false)}>
            <X />
          </button>
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav>
          {nav.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={() => setMobile(false)}
              className={({ isActive }) => (isActive ? 'nav-item active' : 'nav-item')}
            >
              <Icon size={18} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="side-status">
            <span className="status-dot" /> Inventory workspace
          </div>
          <div className="user-block">
            <div className="avatar">{userInitial}</div>
            <div className="user-info">
              <b>{user?.username || 'Admin'}</b>
              <small>Administrator</small>
            </div>
            <button title="Sign out" className="icon-button" onClick={() => logout()}>
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <button className="mobile-menu icon-button" onClick={() => setMobile(true)}>
            <Menu size={20} />
          </button>
          <div className="breadcrumb">
            Workspace <span>/</span> <b>Multi-Warehouse Inventory Operations</b>
          </div>
          <div className="top-right">
            <span className="live">
              <span className="status-dot" /> System online
            </span>
            <div className="avatar small">{userInitial}</div>
          </div>
        </header>

        <main className="content">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route
              path="/products"
              element={
                <CrudPage
                  title="Products"
                  subtitle="Manage product catalog, pricing, and reorder thresholds"
                  collection="products"
                  fields={[
                    ['productId', 'Product ID'],
                    ['sku', 'SKU'],
                    ['name', 'Product Name'],
                    ['category', 'Category'],
                    ['unitPrice', 'Unit Price'],
                    ['reorderLevel', 'Reorder Level'],
                  ]}
                />
              }
            />
            <Route
              path="/warehouses"
              element={
                <CrudPage
                  title="Warehouses"
                  subtitle="Manage warehouse locations and storage capacity"
                  collection="warehouses"
                  fields={[
                    ['warehouseId', 'Warehouse ID'],
                    ['name', 'Warehouse Name'],
                    ['city', 'City'],
                    ['location', 'Location'],
                    ['capacity', 'Capacity'],
                  ]}
                />
              }
            />
            <Route
              path="/suppliers"
              element={
                <CrudPage
                  title="Suppliers"
                  subtitle="Maintain supplier contacts and delivery lead times"
                  collection="suppliers"
                  fields={[
                    ['supplierId', 'Supplier ID'],
                    ['name', 'Supplier Name'],
                    ['contact', 'Contact'],
                    ['leadTimeDays', 'Lead Time (days)'],
                  ]}
                />
              }
            />
            <Route
              path="/stock"
              element={
                <CrudPage
                  title="Stock Records"
                  subtitle="Manage per-warehouse stock quantities and reservations (Available = Quantity − Reserved)"
                  collection="warehouseStocks"
                  showAvailable
                  fields={[
                    ['warehouseId', 'Warehouse ID'],
                    ['productId', 'Product ID'],
                    ['quantity', 'Quantity'],
                    ['reservedQty', 'Reserved Qty'],
                  ]}
                />
              }
            />
            <Route path="/movements" element={<MovementsPage />} />
            <Route path="/sales" element={<SalesOrdersPage />} />
            <Route path="/purchases" element={<PurchaseOrdersPage />} />
            <Route path="/transfers" element={<TransfersPage />} />
            <Route path="/optimization" element={<OptimizationPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

function Login({ onLogin, notice = '' }) {
  const [u, setU] = useState('admin');
  const [p, setP] = useState('InventoryOps123!');
  const [error, setError] = useState(notice);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (notice) setError(notice);
  }, [notice]);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const r = await login(u, p);
      onLogin(r.data);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Login failed. Is the backend running?');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="brand login-brand">
          <span className="brand-icon">
            <Boxes size={23} />
          </span>
          <span>
            Inventory<span className="brand-accent">Ops</span>
          </span>
        </div>
        <h1>Welcome back</h1>
        <p>Sign in to your inventory workspace.</p>
        <form onSubmit={submit}>
          <label>Username</label>
          <input value={u} onChange={(e) => setU(e.target.value)} required />
          <label>Password</label>
          <input type="password" value={p} onChange={(e) => setP(e.target.value)} required />
          {error && <div className="error-box">{error}</div>}
          <button className="primary full" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <div className="login-hint">
          Demo account: <b>admin</b> / <b>InventoryOps123!</b>
        </div>
      </div>
      <small className="login-foot">InventoryOps · Inventory management workspace</small>
    </div>
  );
}

function Dashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    setError('');
    getSummary()
      .then((r) => setData(r.data))
      .catch((e) => {
        if (e?.response?.status === 401) return;
        setError(e?.response?.data?.detail || e.message || 'Failed to load dashboard data');
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const cards = [
    [
      'Products',
      loading ? '…' : (data?.productCount ?? 0),
      `${data?.totalStockUnits ?? 0} total units`,
      Package,
    ],
    [
      'Warehouses',
      loading ? '…' : (data?.warehouseCount ?? 0),
      `${fmtCurrency(data?.totalInventoryValue)} total value`,
      Warehouse,
    ],
    [
      'Suppliers',
      loading ? '…' : (data?.supplierCount ?? 0),
      `${data?.purchaseOrderCount ?? 0} POs · ${data?.salesOrderCount ?? 0} Sales`,
      Users,
    ],
    [
      'Low stock alerts',
      loading ? '…' : (data?.lowStockCount ?? 0),
      'At or below reorder level',
      CircleAlert,
    ],
  ];

  return (
    <>
      <PageHeading
        title="Dashboard"
        subtitle="Real-time overview of multi-warehouse inventory operations · Cloud K3s Edition"
        action={
          <button className="secondary" onClick={load}>
            Refresh
          </button>
        }
      />
      {error && (
        <div className="error-box">
          Unable to load dashboard metrics: {error}
          <button onClick={() => setError('')}>×</button>
        </div>
      )}
      <div className="stats-grid">
        {cards.map(([label, value, foot, Icon], i) => (
          <div className="stat-card" key={label}>
            <div className={`stat-icon tint-${i}`}>
              <Icon size={20} />
            </div>
            <div className="stat-label">{label}</div>
            <div className="stat-value">{value}</div>
            <div className="stat-foot">{foot}</div>
          </div>
        ))}
      </div>

      <div className="dashboard-grid">
        <div className="panel">
          <div className="panel-head">
            <div>
              <h3>Low stock watchlist</h3>
              <p>Top items where Available Stock ≤ Reorder Level</p>
            </div>
            <span className="pill warning">{data?.lowStockCount ?? 0} Total</span>
          </div>
          {loading ? (
            <Empty text="Loading dashboard metrics…" />
          ) : error ? (
            <Empty text="Could not load low-stock alerts. Try refreshing." />
          ) : data?.lowStockItems?.length ? (
            <Table
              headers={['Product', 'Warehouse', 'Qty', 'Reserved', 'Available', 'Reorder']}
              rows={data.lowStockItems.map((x) => [
                x.product?.name || x.productId,
                x.warehouse?.name || x.warehouseId,
                x.quantity,
                x.reservedQty || 0,
                <b>{x.available}</b>,
                x.product?.reorderLevel ?? 0,
              ])}
            />
          ) : (
            <Empty text="No low-stock records detected. Add products, warehouses, and stock records to track inventory health." />
          )}
        </div>

        <div className="panel">
          <div className="panel-head">
            <div>
              <h3>Recent stock movements</h3>
              <p>Latest inventory changes across warehouses</p>
            </div>
            <Activity size={18} className="muted" />
          </div>
          {loading ? (
            <Empty text="Loading recent movements…" />
          ) : error ? (
            <Empty text="Could not load recent movements. Try refreshing." />
          ) : data?.recentMovements?.length ? (
            <Table
              headers={['Product', 'Warehouse', 'Change', 'Reason', 'Ref']}
              rows={data.recentMovements.map((x) => [
                x.productId,
                x.warehouseId,
                <b className={x.changeQty >= 0 ? 'text-ok' : 'text-danger'}>
                  {(x.changeQty > 0 ? '+' : '') + x.changeQty}
                </b>,
                <StatusPill status={x.reason} />,
                x.referenceId || '—',
              ])}
            />
          ) : (
            <Empty text="Movement history will appear after sales, purchase receipts, or transfers." />
          )}
        </div>
      </div>
    </>
  );
}

function CrudPage({ title, subtitle, collection, fields, showAvailable = false }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [show, setShow] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState({});

  const load = () => {
    setLoading(true);
    setError('');
    listRecords(collection)
      .then((r) => setRows(r.data))
      .catch((e) => setError(e?.response?.data?.detail || 'Could not load data'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    setRows([]);
    load();
  }, [collection]);

  function open(row = null) {
    setError('');
    setEditing(row);
    const values = {};
    fields.forEach(([key]) => (values[key] = row?.[key] ?? ''));
    setForm(values);
    setShow(true);
  }

  async function save(e) {
    e.preventDefault();
    setError('');
    const payload = { ...form };
    fields.forEach(([k]) => {
      if (NUMERIC_FIELDS.includes(k)) {
        if (payload[k] === '' || payload[k] === undefined || payload[k] === null) {
          if (k === 'reservedQty') payload[k] = 0;
          else delete payload[k];
        } else {
          payload[k] = Number(payload[k]);
        }
      } else if (k === 'sku' && payload[k] === '') {
        delete payload[k];
      }
    });
    try {
      if (editing) await updateRecord(collection, editing.id, payload);
      else await createRecord(collection, payload);
      setShow(false);
      load();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Save failed');
    }
  }

  async function remove(row) {
    if (!window.confirm('Delete this record?')) return;
    try {
      await deleteRecord(collection, row.id);
      load();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Delete failed');
    }
  }

  const headers = [
    ...fields.map(([, label]) => label),
    ...(showAvailable ? ['Available'] : []),
    'Actions',
  ];

  const rowsDisplay = rows.map((row) => [
    ...fields.map(([key]) =>
      key === 'unitPrice' ? fmtCurrency(row[key]) : (row[key] ?? '—')
    ),
    ...(showAvailable
      ? [<b>{Number(row.quantity || 0) - Number(row.reservedQty || 0)}</b>]
      : []),
    <span className="actions">
      <button className="text-action" onClick={() => open(row)}>
        Edit
      </button>
      <button className="text-action danger" onClick={() => remove(row)}>
        Delete
      </button>
    </span>,
  ]);

  return (
    <>
      <PageHeading
        title={title}
        subtitle={subtitle}
        action={
          <button className="primary" onClick={() => open()}>
            <span>＋</span> Add {title.replace(/s$/, '')}
          </button>
        }
      />
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>{title} records</h3>
            <p>{rows.length} {rows.length === 1 ? 'record' : 'records'}</p>
          </div>
          <button className="secondary" onClick={load}>
            Refresh
          </button>
        </div>
        {error && (
          <div className="error-box">
            {error}
            <button onClick={() => setError('')}>×</button>
          </div>
        )}
        {loading ? (
          <Empty text="Loading records…" />
        ) : rows.length ? (
          <Table headers={headers} rows={rowsDisplay} />
        ) : (
          <Empty text="No records yet. Add your first record to get started." />
        )}
      </div>

      {show && (
        <Modal
          title={`${editing ? 'Edit' : 'Add'} ${title.replace(/s$/, '')}`}
          onClose={() => setShow(false)}
        >
          <form onSubmit={save} className="form-grid">
            {fields.map(([key, label]) => (
              <div className="form-field" key={key}>
                <label>{label}</label>
                <input
                  value={form[key] ?? ''}
                  onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                  required={key.endsWith('Id') || key === 'name' || key === 'quantity'}
                  type={NUMERIC_FIELDS.includes(key) ? 'number' : 'text'}
                  min={NUMERIC_FIELDS.includes(key) ? '0' : undefined}
                  step={key === 'unitPrice' ? '0.01' : '1'}
                />
              </div>
            ))}
            {error && <div className="error-box form-field full">{error}</div>}
            <div className="form-actions">
              <button type="button" className="secondary" onClick={() => setShow(false)}>
                Cancel
              </button>
              <button type="submit" className="primary">
                Save record
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}

function MovementsPage() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    setError('');
    listRecords('stockMovements')
      .then((r) => setRows(r.data))
      .catch((e) => setError(e?.response?.data?.detail || 'Unable to load movements'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  return (
    <>
      <PageHeading
        title="Stock Movements"
        subtitle="History of sales, purchase receipts, cancellations, and warehouse transfers"
      />
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Movement history</h3>
            <p>{rows.length} {rows.length === 1 ? 'movement record' : 'movement records'}</p>
          </div>
          <button className="secondary" onClick={load}>
            Refresh
          </button>
        </div>

        {error ? (
          <Empty text={error} />
        ) : loading ? (
          <Empty text="Loading movement history…" />
        ) : rows.length ? (
          <Table
            headers={['Movement ID', 'Warehouse', 'Product', 'Change', 'Reason', 'Reference', 'Date']}
            rows={rows.map((m) => [
              m.movementId,
              m.warehouseId,
              m.productId,
              <b className={m.changeQty >= 0 ? 'text-ok' : 'text-danger'}>
                {(m.changeQty > 0 ? '+' : '') + m.changeQty}
              </b>,
              <StatusPill status={m.reason} />,
              m.referenceId || '—',
              fmtDate(m.date),
            ])}
          />
        ) : (
          <Empty text="Movement records will appear after sales, purchase receipts, or transfers." />
        )}
      </div>
    </>
  );
}

export default App;
