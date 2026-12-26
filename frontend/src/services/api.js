import axios from 'axios';

export const API_BASE = String(import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '');

const http = axios.create({
  baseURL: API_BASE,
  timeout: 45000,
  withCredentials: true,
  headers: { Accept: 'application/json' },
});

const UNSAFE_METHODS = new Set(['post', 'put', 'patch', 'delete']);

let csrfToken = null;
let authFailureHandler = null;

export function setCsrfToken(token) {
  csrfToken = typeof token === 'string' && token ? token : null;
}

export function getCsrfToken() {
  return csrfToken;
}

export function clearCsrfToken() {
  csrfToken = null;
}

export function setAuthFailureHandler(handler) {
  authFailureHandler = typeof handler === 'function' ? handler : null;
}

if (http.interceptors.request && typeof http.interceptors.request.use === 'function') {
  http.interceptors.request.use((config) => {
    const method = String(config.method || 'get').toLowerCase();
    if (UNSAFE_METHODS.has(method) && csrfToken) {
      config.headers = { ...(config.headers || {}), 'X-CSRF-Token': csrfToken };
    }
    return config;
  });
}

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status ?? null;
    const apiError = error.response?.data?.error;
    const requestUrl = String(error.config?.url || '');
    const isPublicAuthRoute =
      /\/auth\/(login|register|forgot-password|reset-password)\b/.test(requestUrl);
    if (status === 401 && apiError?.code === 'auth_required' && !isPublicAuthRoute) {
      clearCsrfToken();
      if (authFailureHandler) authFailureHandler();
    }
    const normalized = new Error(
      apiError?.message || error.message || 'Request failed',
    );
    normalized.status = status;
    normalized.details = apiError?.details || null;
    normalized.backendMessage = apiError?.message || '';
    if (apiError?.code) {
      normalized.code = apiError.code;
    } else if (error.code === 'ECONNABORTED') {
      normalized.code = 'timeout';
    } else if (!error.response) {
      normalized.code = 'network';
    } else {
      normalized.code = 'generic';
    }
    return Promise.reject(normalized);
  },
);

function langParams(lang) {
  return { lang };
}

function storeAuthPayload(data) {
  if (data?.csrf_token) setCsrfToken(data.csrf_token);
  return data;
}

export async function register(payload, lang = 'fr') {
  const { data } = await http.post(
    '/auth/register',
    { ...payload, language: lang },
    { params: langParams(lang) },
  );
  return storeAuthPayload(data);
}

export async function login(email, password, lang = 'fr') {
  const { data } = await http.post(
    '/auth/login',
    { email, password, language: lang },
    { params: langParams(lang) },
  );
  return storeAuthPayload(data);
}

export async function logout(lang = 'fr') {
  try {
    const { data } = await http.post('/auth/logout', null, { params: langParams(lang) });
    clearCsrfToken();
    return data;
  } catch (error) {
    clearCsrfToken();
    throw error;
  }
}

export async function getMe(lang = 'fr') {
  const { data } = await http.get('/auth/me', { params: langParams(lang) });
  return storeAuthPayload(data);
}

export async function forgotPassword(email, lang = 'fr') {
  const { data } = await http.post(
    '/auth/forgot-password',
    { email, language: lang },
    { params: langParams(lang) },
  );
  return data;
}

export async function resetPassword(payload, lang = 'fr') {
  const { data } = await http.post(
    '/auth/reset-password',
    { ...payload, language: lang },
    { params: langParams(lang) },
  );
  return data;
}

export async function updateProfile(payload, lang = 'fr') {
  const { data } = await http.put('/auth/profile', payload, { params: langParams(lang) });
  return storeAuthPayload(data);
}

export async function updatePreferences(payload, lang = 'fr') {
  const { data } = await http.put('/auth/preferences', payload, { params: langParams(lang) });
  return storeAuthPayload(data);
}

export async function getConfig(lang = 'fr') {
  const { data } = await http.get('/config', { params: langParams(lang) });
  return data;
}

export async function getSmtpConfig(lang = 'fr') {
  const { data } = await http.get('/admin/smtp', { params: langParams(lang) });
  return data;
}

export async function saveSmtpConfig(payload, lang = 'fr') {
  const { data } = await http.put('/admin/smtp', payload, { params: langParams(lang) });
  return data;
}

export async function disableSmtpConfig(lang = 'fr') {
  const { data } = await http.delete('/admin/smtp', { params: langParams(lang) });
  return data;
}

export async function testSmtpConnection(lang = 'fr') {
  const { data } = await http.post('/admin/smtp/test', {}, { params: langParams(lang) });
  return data;
}

export async function sendSmtpTestEmail(recipient = '', lang = 'fr') {
  const payload = recipient && String(recipient).trim() ? { to: String(recipient).trim() } : {};
  const { data } = await http.post('/admin/smtp/test-email', payload, {
    params: langParams(lang),
  });
  return data;
}

export async function listNotifications(lang = 'fr', options = {}) {
  const params = { ...langParams(lang) };
  if (options?.page) params.page = options.page;
  if (options?.page_size) params.page_size = options.page_size;
  const { data } = await http.get('/notifications', { params });
  return data;
}

export async function getDashboard(lang = 'fr') {
  const { data } = await http.get('/dashboard', { params: langParams(lang) });
  return data;
}

const HISTORY_FILTER_KEYS = [
  'repository',
  'project',
  'pr',
  'pr_number',
  'status',
  'result',
  'partial',
  'date_from',
  'date_to',
];

export async function listReviews(lang = 'fr', query = '', options = {}) {
  const params = { ...langParams(lang) };
  if (query && String(query).trim()) params.q = String(query).trim();
  const filters = options && typeof options === 'object' ? options : {};
  for (const key of HISTORY_FILTER_KEYS) {
    const value = filters[key];
    if (value !== undefined && value !== null && String(value).trim() !== '') {
      params[key] = String(value).trim();
    }
  }
  if (filters.page !== undefined && filters.page !== null && filters.page !== '') {
    params.page = filters.page;
  }
  if (filters.page_size !== undefined && filters.page_size !== null && filters.page_size !== '') {
    params.page_size = filters.page_size;
  }
  const { data } = await http.get('/reviews', { params });
  return data;
}

export async function getReview(reviewId, lang = 'fr') {
  const { data } = await http.get(`/reviews/${encodeURIComponent(reviewId)}`, {
    params: langParams(lang),
  });
  return data;
}

export async function getReviewStatus(reviewId, lang = 'fr') {
  const { data } = await http.get(`/reviews/${encodeURIComponent(reviewId)}/status`, {
    params: langParams(lang),
  });
  return data;
}

export async function getReviewReports(reviewId, lang = 'fr') {
  const { data } = await http.get(`/reviews/${encodeURIComponent(reviewId)}/reports`, {
    params: langParams(lang),
  });
  return data;
}

export async function getRawReport(reviewId, reportType, lang = 'fr') {
  const { data } = await http.get(
    `/reviews/${encodeURIComponent(reviewId)}/reports/${encodeURIComponent(reportType)}`,
    { params: langParams(lang) },
  );
  return data;
}

export async function precheckReview(payload, lang = 'fr') {
  const { data } = await http.post(
    '/reviews/precheck',
    { ...payload, language: lang },
    { params: langParams(lang) },
  );
  return data;
}

export async function createReview(payload, lang = 'fr') {
  const { data } = await http.post('/reviews', { ...payload, language: lang }, {
    params: langParams(lang),
  });
  return data;
}

export function pdfUrl(reviewId, section = 'full', lang = 'fr', inline = false) {
  const query = new URLSearchParams({ lang });
  if (inline) query.set('inline', '1');
  return `${API_BASE}/reviews/${encodeURIComponent(reviewId)}/reports/${encodeURIComponent(section)}/pdf?${query.toString()}`;
}

export function jsonDownloadUrl(reviewId, reportType) {
  return `${API_BASE}/reviews/${encodeURIComponent(reviewId)}/download?type=${encodeURIComponent(reportType)}`;
}

export function zipDownloadUrl(reviewId) {
  return `${API_BASE}/reviews/${encodeURIComponent(reviewId)}/download`;
}

export async function getBenchmarks(lang = 'fr') {
  const { data } = await http.get('/benchmarks', { params: langParams(lang) });
  return data;
}

export async function getBenchmarkTask(task, lang = 'fr') {
  const { data } = await http.get(`/benchmarks/${encodeURIComponent(task)}`, {
    params: langParams(lang),
  });
  return data;
}

export async function getBenchmarkReport(task, reportId, lang = 'fr') {
  const { data } = await http.get(
    `/benchmarks/${encodeURIComponent(task)}/${encodeURIComponent(reportId)}`,
    { params: langParams(lang) },
  );
  return data;
}

export async function getBenchmarkComparison(task, leftReport, rightReport, lang = 'fr') {
  const { data } = await http.get(
    `/benchmarks/compare/${encodeURIComponent(task)}/${encodeURIComponent(leftReport)}/${encodeURIComponent(rightReport)}`,
    { params: langParams(lang) },
  );
  return data;
}

export async function getBenchmarkInstance(task, reportId, index, lang = 'fr') {
  const { data } = await http.get(
    `/benchmarks/${encodeURIComponent(task)}/${encodeURIComponent(reportId)}/instance/${index}`,
    { params: langParams(lang) },
  );
  return data;
}

export function getErrorMessage(error, t) {
  const code = error?.code;
  if (code && typeof t === 'function') {
    const key = `errors.${code}`;
    const translated = t(key, { defaultValue: '' });
    if (translated && translated !== key) return translated;
  }
  return (
    error?.backendMessage ||
    (typeof t === 'function' ? t('common.errorGeneric') : '') ||
    'Error'
  );
}

export function isAbortError(error) {
  return error?.name === 'CanceledError' || error?.code === 'ERR_CANCELED';
}
