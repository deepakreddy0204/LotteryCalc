// Central API client for the FastAPI backend.
// Token is injected by AppContext after login.
import axios from 'axios';
import Constants from 'expo-constants';

export const API_BASE =
  Constants.expoConfig?.extra?.apiBaseUrl || 'http://10.0.2.2:8000'; // Android emulator -> host localhost

export const api = axios.create({ baseURL: API_BASE, timeout: 20000 });

export function setAuthToken(token) {
  if (token) api.defaults.headers.common['Authorization'] = `Bearer ${token}`;
  else delete api.defaults.headers.common['Authorization'];
}

// ---- Auth ----
export const login = (username, password) =>
  api.post('/api/auth/login', { username, password }).then((r) => r.data);
export const listUsers = () => api.get('/api/auth/users').then((r) => r.data);
export const createUser = (payload) => api.post('/api/auth/users', payload).then((r) => r.data);

// ---- UPC registry ----
export const lookupUpc = (upc) =>
  api.get('/api/scans/upc/lookup', { params: { upc } }).then((r) => r.data);
export const registerUpc = (payload) =>
  api.post('/api/scans/upc/register', payload).then((r) => r.data);

// ---- Scanning workflow ----
export const confirmScan = (payload) =>
  api.post('/api/scans/confirm', payload).then((r) => r.data);
export const getLiveStats = (shiftSessionId) =>
  api.get('/api/scans/live-stats', { params: { shift_session_id: shiftSessionId } }).then((r) => r.data);
export const listScans = (shiftSessionId, inventoryType) =>
  api.get('/api/scans/', { params: { shift_session_id: shiftSessionId, inventory_type: inventoryType } }).then((r) => r.data);
export const voidScan = (scanId, reason) =>
  api.post(`/api/scans/${scanId}/void`, { reason }).then((r) => r.data);

// ---- Shifts ----
export const getActiveShift = () => api.get('/api/shifts/active').then((r) => r.data);
export const startShift = (payload) => api.post('/api/shifts/start', payload).then((r) => r.data);
export const finishOpening = (sessionId) =>
  api.post(`/api/shifts/${sessionId}/finish-opening`).then((r) => r.data);
export const finishClosing = (sessionId) =>
  api.post(`/api/shifts/${sessionId}/finish-closing`).then((r) => r.data);
export const shiftHistory = () => api.get('/api/shifts/history').then((r) => r.data);
export const sessionDiscrepancies = (sessionId) =>
  api.get(`/api/shifts/${sessionId}/discrepancies`).then((r) => r.data);
export const resolveDiscrepancy = (id) =>
  api.post(`/api/shifts/discrepancies/${id}/resolve`).then((r) => r.data);

// ---- Shift config (admin) ----
export const listShiftConfigs = () => api.get('/api/shifts/configs').then((r) => r.data);
export const createShiftConfig = (payload) => api.post('/api/shifts/configs', payload).then((r) => r.data);
export const updateShiftConfig = (id, payload) => api.put(`/api/shifts/configs/${id}`, payload).then((r) => r.data);
export const deleteShiftConfig = (id) => api.delete(`/api/shifts/configs/${id}`).then((r) => r.data);

// ---- OCR (server fallback; on-device ML Kit preferred) ----
export const ocrTicketNumber = (imageBase64) =>
  api.post('/api/ocr/ticket-number', { image_base64: imageBase64 }).then((r) => r.data);

// ---- Reports ----
export const reportDetailed = (sessionId, fmt = 'json') =>
  api.get('/api/reports/detailed', { params: { shift_session_id: sessionId, fmt }, responseType: fmt === 'json' ? 'json' : 'arraybuffer' }).then((r) => r.data);
export const reportSummary = (sessionId, fmt = 'json') =>
  api.get('/api/reports/summary', { params: { shift_session_id: sessionId, fmt }, responseType: fmt === 'json' ? 'json' : 'arraybuffer' }).then((r) => r.data);
export const reportDaily = (businessDate, fmt = 'json') =>
  api.get('/api/reports/daily', { params: { business_date: businessDate, fmt }, responseType: fmt === 'json' ? 'json' : 'arraybuffer' }).then((r) => r.data);
