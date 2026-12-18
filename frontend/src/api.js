import axios from 'axios';
import { API_BASE_URL } from './config';

const api = axios.create({ baseURL: API_BASE_URL });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('inventoryops_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Auth & Dashboard
export const login = (username, password) => api.post('/auth/login', { username, password });
export const getMe = () => api.get('/auth/me');
export const getSummary = () => api.get('/dashboard/summary');

// Generic CRUD (products, warehouses, suppliers, warehouseStocks, read-only others)
export const listRecords = (collection) => api.get(`/${collection}`);
export const createRecord = (collection, payload) => api.post(`/${collection}`, payload);
export const updateRecord = (collection, id, payload) => api.put(`/${collection}/${id}`, payload);
export const deleteRecord = (collection, id) => api.delete(`/${collection}/${id}`);

// Sales Orders (Transactional)
export const listSalesOrders = () => api.get('/sales-orders');
export const createSalesOrder = (payload) => api.post('/sales-orders', payload);
export const updateSalesOrderStatus = (id, status) =>
  api.patch(`/sales-orders/${encodeURIComponent(id)}/status`, { status });

// Purchase Orders (Transactional Receiving)
export const listPurchaseOrders = () => api.get('/purchase-orders');
export const createPurchaseOrder = (payload) => api.post('/purchase-orders', payload);
export const receivePurchaseOrder = (id, payload = {}) =>
  api.post(`/purchase-orders/${encodeURIComponent(id)}/receive`, payload);
export const cancelPurchaseOrder = (id) =>
  api.patch(`/purchase-orders/${encodeURIComponent(id)}/cancel`);

// Stock Transfers (Transactional)
export const createTransfer = (payload) => api.post('/transfers', payload);

// Reports & Aggregations
export const getInventoryReport = (params = {}) => api.get('/reports/inventory', { params });
export const getStockByWarehouse = () => api.get('/reports/stock-by-warehouse');
export const getValueByCategory = (params = {}) => api.get('/reports/value-by-category', { params });
export const getBestSelling = (params = {}) => api.get('/reports/best-selling', { params });
export const getSlowMoving = (params = {}) => api.get('/reports/slow-moving', { params });
export const getMonthlySales = (params = {}) => api.get('/reports/monthly-sales', { params });
export const getWarehouseSurplus = (params = {}) => api.get('/reports/warehouse-surplus', { params });
export const getLowStockReport = (params = {}) => api.get('/reports/low-stock', { params });

// Stock Optimization
export const getOptimizationSuggestions = () => api.get('/optimization/suggestions');

// Database Insights
export const getInsightsCollections = () => api.get('/insights/collections');
export const getInsightsAggregations = () => api.get('/insights/aggregations');
export const getInsightsExplain = () => api.get('/insights/explain');
export const runInsightsValidationDemo = () => api.post('/insights/validation-demo');
export const runInsightsTransactionDemo = (payload) => api.post('/insights/transaction-demo', payload);
export const seedDemoData = () => api.post('/insights/seed-demo');

export default api;
