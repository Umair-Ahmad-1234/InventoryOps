import React, { useEffect, useState } from 'react';
import { Routes, Route, Navigate, NavLink, useNavigate } from 'react-router-dom';
import { LayoutDashboard, Package, Warehouse, Truck, Users, ShoppingCart, ClipboardList, ArrowLeftRight, BarChart3, LogOut, Menu, X, Boxes, CircleAlert, Activity } from 'lucide-react';
import { login, getSummary, getInventoryReport, listRecords, createRecord, updateRecord, deleteRecord, createTransfer } from './api';

const nav = [
  {to:'/',label:'Dashboard',icon:LayoutDashboard}, {to:'/products',label:'Products',icon:Package}, {to:'/warehouses',label:'Warehouses',icon:Warehouse}, {to:'/suppliers',label:'Suppliers',icon:Users}, {to:'/stock',label:'Stock Records',icon:Boxes}, {to:'/movements',label:'Movements',icon:Activity}, {to:'/sales',label:'Sales Orders',icon:ShoppingCart}, {to:'/purchases',label:'Purchase Orders',icon:ClipboardList}, {to:'/transfers',label:'Stock Transfers',icon:ArrowLeftRight}, {to:'/reports',label:'Reports',icon:BarChart3}
];
function App(){
 const [token,setToken]=useState(localStorage.getItem('inventoryops_token')); const [user,setUser]=useState(JSON.parse(localStorage.getItem('inventoryops_user')||'null')); const [mobile,setMobile]=useState(false);
 const onLogin=(data)=>{localStorage.setItem('inventoryops_token',data.access_token);localStorage.setItem('inventoryops_user',JSON.stringify(data.user));setToken(data.access_token);setUser(data.user)};
 const logout=()=>{localStorage.removeItem('inventoryops_token');localStorage.removeItem('inventoryops_user');setToken(null);setUser(null)};
 if(!token)return <Login onLogin={onLogin}/>;
 return <div className="app-shell"><aside className={`sidebar ${mobile?'open':''}`}><div className="brand"><span className="brand-icon"><Boxes size={22}/></span><span>Inventory<span className="brand-accent">Ops</span></span><button className="mobile-close" onClick={()=>setMobile(false)}><X/></button></div><div className="nav-caption">WORKSPACE</div><nav>{nav.map(({to,label,icon:Icon})=><NavLink key={to} to={to} end={to==='/'} onClick={()=>setMobile(false)} className={({isActive})=>isActive?'nav-item active':'nav-item'}><Icon size={18}/><span>{label}</span></NavLink>)}</nav><div className="sidebar-bottom"><div className="side-status"><span className="status-dot"/> Inventory workspace</div><div className="user-block"><div className="avatar">{(user?.username||'A')[0].toUpperCase()}</div><div className="user-info"><b>{user?.username||'Admin'}</b><small>Administrator</small></div><button title="Sign out" className="icon-button" onClick={logout}><LogOut size={17}/></button></div></div></aside><div className="main-area"><header className="topbar"><button className="mobile-menu icon-button" onClick={()=>setMobile(true)}><Menu size={20}/></button><div className="breadcrumb">Workspace <span>/</span> <b>Inventory Management</b></div><div className="top-right"><span className="live"><span className="status-dot"/> System online</span><div className="avatar small">A</div></div></header><main className="content"><Routes><Route path="/" element={<Dashboard/>}/><Route path="/products" element={<CrudPage title="Products" subtitle="Manage product catalog and reorder thresholds" collection="products" fields={[['productId','Product ID'],['sku','SKU'],['name','Product Name'],['category','Category'],['unitPrice','Unit Price'],['reorderLevel','Reorder Level']]}/>}/><Route path="/warehouses" element={<CrudPage title="Warehouses" subtitle="Manage warehouse locations and capacity" collection="warehouses" fields={[['warehouseId','Warehouse ID'],['name','Warehouse Name'],['city','City'],['capacity','Capacity']]}/>}/><Route path="/suppliers" element={<CrudPage title="Suppliers" subtitle="Maintain supplier details and lead times" collection="suppliers" fields={[['supplierId','Supplier ID'],['name','Supplier Name'],['contact','Contact'],['leadTimeDays','Lead Time (days)']]}/>}/><Route path="/sales" element={<CrudPage title="Sales Orders" subtitle="Record sales and customer order activity" collection="salesOrders" fields={[['salesOrderId','Order ID'],['warehouseId','Warehouse ID'],['status','Status'],['orderDate','Order Date'],['itemsJson','Items JSON (productId, qty)']]}/>}/><Route path="/purchases" element={<CrudPage title="Purchase Orders" subtitle="Track supplier purchases and receiving" collection="purchaseOrders" fields={[['purchaseOrderId','Purchase Order ID'],['supplierId','Supplier ID'],['warehouseId','Warehouse ID'],['status','Status'],['orderDate','Order Date'],['itemsJson','Items JSON (productId, qty, cost)']]}/>}/><Route path="/transfers" element={<TransferPage/>}/><Route path="/reports" element={<Reports/>}/><Route path="*" element={<Navigate to="/"/>}/></Routes></main></div></div>
}
function Login({onLogin}){const [u,setU]=useState('admin'),[p,setP]=useState('InventoryOps123!'),[error,setError]=useState(''),[busy,setBusy]=useState(false);async function submit(e){e.preventDefault();setBusy(true);setError('');try{const r=await login(u,p);onLogin(r.data)}catch(err){setError(err?.response?.data?.detail||'Login failed. Is the backend running?')}finally{setBusy(false)}}return <div className="login-screen"><div className="login-card"><div className="brand login-brand"><span className="brand-icon"><Boxes size={23}/></span><span>Inventory<span className="brand-accent">Ops</span></span></div><h1>Welcome back</h1><p>Sign in to your inventory workspace.</p><form onSubmit={submit}><label>Username</label><input value={u} onChange={e=>setU(e.target.value)} required/><label>Password</label><input type="password" value={p} onChange={e=>setP(e.target.value)} required/>{error&&<div className="error-box">{error}</div>}<button className="primary full" disabled={busy}>{busy?'Signing in…':'Sign in'}</button></form><div className="login-hint">Demo account: <b>admin</b> / <b>InventoryOps123!</b></div></div><small className="login-foot">InventoryOps · Inventory management workspace</small></div>}
function PageHeading({title,subtitle,action}){return <div className="page-heading"><div><h1>{title}</h1><p>{subtitle}</p></div>{action}</div>}
function Dashboard(){const [data,setData]=useState(null),[error,setError]=useState('');useEffect(()=>{getSummary().then(r=>setData(r.data)).catch(e=>setError(e.message))},[]);const cards=[['Products',data?.productCount??'—',Package],['Warehouses',data?.warehouseCount??'—',Warehouse],['Suppliers',data?.supplierCount??'—',Users],['Low stock alerts',data?.lowStockCount??'—',CircleAlert]];return <><PageHeading title="Dashboard" subtitle="Overview of inventory operations and activity"/><div className="stats-grid">{cards.map(([label,value,Icon],i)=><div className="stat-card" key={label}><div className={`stat-icon tint-${i}`}><Icon size={20}/></div><div className="stat-label">{label}</div><div className="stat-value">{value}</div><div className="stat-foot">Current workspace</div></div>)}</div><div className="dashboard-grid"><div className="panel"><div className="panel-head"><div><h3>Low stock watchlist</h3><p>Items at or below their reorder level</p></div><span className="pill warning">Attention</span></div>{error?<Empty text="Unable to load dashboard. Check backend connection."/>:data?.lowStockItems?.length?<Table headers={['Product','Warehouse','Qty','Reserved']} rows={data.lowStockItems.map(x=>[x.product?.name||x.productId,x.warehouseId,x.quantity,x.reservedQty||0])}/>:<Empty text="No low-stock records detected, or no stock data yet."/>}</div><div className="panel"><div className="panel-head"><div><h3>Recent stock movements</h3><p>Latest inventory changes</p></div><Activity size={18} className="muted"/></div>{data?.recentMovements?.length?<Table headers={['Product','Change','Reason']} rows={data.recentMovements.map(x=>[x.productId,(x.changeQty>0?'+':'')+x.changeQty,x.reason])}/>:<Empty text="Movement history will appear here."/>}</div></div><div className="info-banner"><Activity size={19}/><div><b>InventoryOps is ready to configure</b><p>Start by adding products, warehouses and stock records. Data is stored in MongoDB.</p></div></div></>}
function Table({headers,rows}){return <div className="table-wrap"><table><thead><tr>{headers.map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map((r,i)=><tr key={i}>{r.map((c,j)=><td key={j}>{c??'—'}</td>)}</tr>)}</tbody></table></div>}
function Empty({text}){return <div className="empty-state"><div className="empty-icon"><Package size={20}/></div>{text}</div>}
function CrudPage({title,subtitle,collection,fields}){const [rows,setRows]=useState([]),[loading,setLoading]=useState(true),[error,setError]=useState(''),[show,setShow]=useState(false),[editing,setEditing]=useState(null),[form,setForm]=useState({});const load=()=>{setLoading(true);listRecords(collection).then(r=>setRows(r.data)).catch(e=>setError(e?.response?.data?.detail||'Could not load data')).finally(()=>setLoading(false))};useEffect(()=>{load()},[collection]);function open(row=null){setEditing(row);const values={};fields.forEach(([key])=>values[key]=row?.[key]??'');if(row?.items)values.itemsJson=JSON.stringify(row.items);setForm(values);setShow(true)}async function save(e){e.preventDefault();const payload={...form};if(payload.itemsJson){try{payload.items=JSON.parse(payload.itemsJson);delete payload.itemsJson}catch{setError('Items field must contain valid JSON');return}}fields.forEach(([k])=>{if(k!=='itemsJson'&&payload[k]!==undefined&&payload[k]!==''&&['unitPrice','reorderLevel','capacity','leadTimeDays'].includes(k))payload[k]=Number(payload[k])});try{if(editing)await updateRecord(collection,editing.id,payload);else await createRecord(collection,payload);setShow(false);load()}catch(err){setError(err?.response?.data?.detail||'Save failed')}}async function remove(row){if(!window.confirm('Delete this record?'))return;try{await deleteRecord(collection,row.id);load()}catch(err){setError(err?.response?.data?.detail||'Delete failed')}}const rowsDisplay=rows.map(row=>[fields.slice(0,4).map(([key])=>row[key]??'—').join(' · '),<span className="actions"><button className="text-action" onClick={()=>open(row)}>Edit</button><button className="text-action danger" onClick={()=>remove(row)}>Delete</button></span>]);return <><PageHeading title={title} subtitle={subtitle} action={<button className="primary" onClick={()=>open()}><span>＋</span> Add {title.replace(/s$/,'')}</button>}/><div className="panel"><div className="panel-head"><div><h3>{title} records</h3><p>{rows.length} records</p></div><button className="secondary" onClick={load}>Refresh</button></div>{error&&<div className="error-box">{error}<button onClick={()=>setError('')}>×</button></div>}{loading?<Empty text="Loading records…"/>:rows.length?<Table headers={[fields.slice(0,4).map(f=>f[1]).join(' / '),'Actions']} rows={rowsDisplay}/>:<Empty text="No records yet. Add your first record to get started."/>}</div>{show&&<Modal title={`${editing?'Edit':'Add'} ${title.replace(/s$/,'')}`} onClose={()=>setShow(false)}><form onSubmit={save} className="form-grid">{fields.map(([key,label])=><div className={key==='itemsJson'?'form-field full':'form-field'} key={key}><label>{label}</label>{key==='itemsJson'?<textarea rows={4} value={form[key]||''} onChange={e=>setForm({...form,[key]:e.target.value})} placeholder='[{"productId":"SKU-001","qty":2}]'/>:<input value={form[key]||''} onChange={e=>setForm({...form,[key]:e.target.value})} required={key.endsWith('Id')||key==='name'} type={['unitPrice','reorderLevel','capacity','leadTimeDays'].includes(key)?'number':'text'} step={key==='unitPrice'?'0.01':'1'}/>}</div>)}<div className="form-actions"><button type="button" className="secondary" onClick={()=>setShow(false)}>Cancel</button><button type="submit" className="primary">Save record</button></div></form></Modal>}</> }
function Modal({title,onClose,children}){return <div className="modal-backdrop" onMouseDown={e=>e.target===e.currentTarget&&onClose()}><div className="modal"><div className="modal-head"><h2>{title}</h2><button className="icon-button" onClick={onClose}><X size={18}/></button></div>{children}</div></div>}
function TransferPage(){const [products,setProducts]=useState([]),[warehouses,setWarehouses]=useState([]),[form,setForm]=useState({fromWarehouseId:'',toWarehouseId:'',productId:'',qty:1,notes:''}),[msg,setMsg]=useState(''),[error,setError]=useState('');useEffect(()=>{listRecords('products').then(r=>setProducts(r.data));listRecords('warehouses').then(r=>setWarehouses(r.data))},[]);async function submit(e){e.preventDefault();setError('');setMsg('');try{const result=await createTransfer({fromWarehouseId:form.fromWarehouseId,toWarehouseId:form.toWarehouseId,items:[{productId:form.productId,qty:Number(form.qty)}],notes:form.notes});setMsg(`Transfer completed: ${result.data.transferId}`)}catch(err){setError(err?.response?.data?.detail||'Transfer failed')}}return <><PageHeading title="Stock Transfers" subtitle="Move inventory between warehouses with transactional stock updates"/><div className="panel transfer-panel"><div className="panel-head"><div><h3>New stock transfer</h3><p>Transfer is recorded atomically with movement logs</p></div><span className="pill info">Transaction</span></div><form onSubmit={submit} className="form-grid"><div className="form-field"><label>From warehouse</label><select required value={form.fromWarehouseId} onChange={e=>setForm({...form,fromWarehouseId:e.target.value})}><option value="">Select source</option>{warehouses.map(w=><option key={w.warehouseId} value={w.warehouseId}>{w.name} ({w.warehouseId})</option>)}</select></div><div className="form-field"><label>To warehouse</label><select required value={form.toWarehouseId} onChange={e=>setForm({...form,toWarehouseId:e.target.value})}><option value="">Select destination</option>{warehouses.map(w=><option key={w.warehouseId} value={w.warehouseId}>{w.name} ({w.warehouseId})</option>)}</select></div><div className="form-field"><label>Product</label><select required value={form.productId} onChange={e=>setForm({...form,productId:e.target.value})}><option value="">Select product</option>{products.map(p=><option key={p.productId} value={p.productId}>{p.name} ({p.productId})</option>)}</select></div><div className="form-field"><label>Quantity to transfer</label><input type="number" min="1" required value={form.qty} onChange={e=>setForm({...form,qty:e.target.value})}/></div><div className="form-field full"><label>Notes (optional)</label><textarea rows={2} value={form.notes} onChange={e=>setForm({...form,notes:e.target.value})}/></div><div className="form-actions"><button type="submit" className="primary">Execute transfer</button></div></form>{msg&&<div className="success-box">{msg}</div>}{error&&<div className="error-box">{error}</div>}</div><div className="panel"><div className="panel-head"><div><h3>Transfer history</h3><p>Completed transfer records</p></div></div><TransferHistory/></div></>}
function TransferHistory(){const [rows,setRows]=useState([]);useEffect(()=>{listRecords('stockTransfers').then(r=>setRows(r.data)).catch(()=>{})},[]);return rows.length?<Table headers={['Transfer ID','From','To','Status','Date']} rows={rows.map(r=>[r.transferId,r.fromWarehouseId,r.toWarehouseId,r.status,r.transferDate])}/>:<Empty text="No transfers recorded yet."/>}

function MovementsPage() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    listRecords('stockMovements')
      .then((r) => setRows(r.data))
      .catch((e) =>
        setError(
          e?.response?.data?.detail || 'Unable to load movements'
        )
      );
  }, []);

  return (
    <>
      <PageHeading
        title="Stock Movements"
        subtitle="Audit trail of stock increases, decreases and warehouse transfers"
      />

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Movement history</h3>
            <p>{rows.length} records</p>
          </div>

          <button
            className="secondary"
            onClick={() =>
              listRecords('stockMovements')
                .then((r) => setRows(r.data))
                .catch((e) =>
                  setError(
                    e?.response?.data?.detail ||
                      'Unable to load movements'
                  )
                )
            }
          >
            Refresh
          </button>
        </div>

        {error ? (
          <Empty text={error} />
        ) : rows.length ? (
          <Table
            headers={[
              'Movement ID',
              'Warehouse',
              'Product',
              'Change',
              'Reason',
              'Reference',
              'Date',
            ]}
            rows={rows.map((m) => [
              m.movementId,
              m.warehouseId,
              m.productId,
              m.changeQty,
              m.reason,
              m.referenceId,
              m.date,
            ])}
          />
        ) : (
          <Empty text="Movement records will appear after sales, adjustments or transfers." />
        )}
      </div>
    </>
  );
}
function Reports(){const [data,setData]=useState(null),[error,setError]=useState('');useEffect(()=>{getInventoryReport().then(r=>setData(r.data)).catch(e=>setError(e?.response?.data?.detail||'Report failed to load'))},[]);return <><PageHeading title="Reports" subtitle="Inventory valuation and stock levels across warehouses"/><div className="stats-grid two"><div className="stat-card"><div className="stat-icon tint-1"><BarChart3 size={20}/></div><div className="stat-label">Total stock rows</div><div className="stat-value">{data?.totalItems??'—'}</div></div><div className="stat-card"><div className="stat-icon tint-2"><Boxes size={20}/></div><div className="stat-label">Inventory value</div><div className="stat-value">{data?Number(data.totalValue||0).toLocaleString(undefined,{style:'currency',currency:'USD'}):'—'}</div></div></div><div className="panel"><div className="panel-head"><div><h3>Inventory by warehouse</h3><p>Aggregated stock data joined with products and warehouses</p></div><button className="secondary" onClick={()=>getInventoryReport().then(r=>setData(r.data))}>Refresh</button></div>{error?<Empty text={error}/>:data?.rows?.length?<Table headers={['Product','Warehouse','Qty','Reserved','Available','Unit price','Value']} rows={data.rows.map(x=>[x.productName||x.productId,x.warehouseName||x.warehouseId,x.quantity,x.reservedQty||0,x.available,x.unitPrice??0,Number(x.inventoryValue||0).toFixed(2)])}/>:<Empty text="Add products and warehouse stock records to populate reports."/>}</div></>}
export default App;
