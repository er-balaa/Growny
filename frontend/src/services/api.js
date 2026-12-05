import axios from 'axios';
import { getStoredToken } from '../google-auth.js';

// Determine API base URL:
// - In production: use VITE_API_URL if set, otherwise use same-origin (empty string)
// - In development: use VITE_API_URL if set, otherwise use localhost:8000
const getApiBaseUrl = () => {
  const envUrl = import.meta.env.VITE_API_URL;
  if (envUrl !== undefined) return envUrl;
  return import.meta.env.PROD ? '' : 'http://localhost:8000';
};

const API_BASE_URL = getApiBaseUrl();
console.log('[API] Base URL:', API_BASE_URL || '(same-origin)');

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
});

// Attach the stored Google access token to every request
api.interceptors.request.use(
  (config) => {
    const token = getStoredToken();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    } else {
      console.warn('[API] No auth token available');
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Handle 401 — token is expired; clear session and let the app re-auth
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      console.warn('[API] 401 — clearing session');
      localStorage.removeItem('authToken');
      localStorage.removeItem('user');
      // Reload so the auth gate kicks in
      window.location.reload();
    }
    return Promise.reject(error);
  }
);

export const taskAPI = {
  createTask: async (text) => {
    const response = await api.post('/api/tasks', { text });
    return response.data;
  },
  getTasks: async () => {
    const response = await api.get('/api/tasks');
    return response.data;
  },
  searchTasks: async (query) => {
    const response = await api.post('/api/search', { query });
    return response.data;
  },
  deleteTask: async (taskId) => {
    const response = await api.delete(`/api/tasks/${taskId}`);
    return response.data;
  },
};

export const chatAPI = {
  sendMessage: async (text, history = []) => {
    const response = await api.post('/api/chat', { text, history });
    return response.data;
  },
};

export const moneyAPI = {
  getTransactions: async () => {
    const response = await api.get('/api/transactions');
    return response.data;
  },
  deleteTransaction: async (txId) => {
    const response = await api.delete(`/api/transactions/${txId}`);
    return response.data;
  },
};

export const emailAPI = {
  sendDailyDigest: async (toEmail, userName) => {
    const response = await api.post('/api/email/daily-digest', {
      to_email: toEmail,
      user_name: userName,
    });
    return response.data;
  },
  checkAndNotify: async (toEmail, userName) => {
    const response = await api.get('/api/email/check-and-notify', {
      params: { to_email: toEmail, user_name: userName },
    });
    return response.data;
  },
  sendTestEmail: async (toEmail, userName) => {
    const response = await api.post('/api/email/test', {
      to_email: toEmail,
      user_name: userName,
    });
    return response.data;
  },
};

export default api;
