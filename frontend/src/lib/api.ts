import axios from 'axios';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export const TOKEN_KEY = 'consentguard_token';
export const USER_KEY = 'consentguard_user';

export const api = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export function extractErrorMessage(err: unknown, fallback = 'Request failed.'): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as { detail?: string; message?: string } | undefined;
    if (data?.detail) return String(data.detail);
    if (data?.message) return String(data.message);
    if (err.message) return err.message;
  }
  if (err instanceof Error) return err.message;
  return fallback;
}

export interface AuthUser {
  user_id: string;
  username: string;
  display_name: string;
  role: 'admin' | 'responder' | 'operator' | 'customer';
  subject_id: string | null;
}

export function getUserInitials(displayName?: string, username?: string): string {
  const source = (displayName || '').trim();
  if (source) {
    const parts = source.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
    }
    return parts[0].slice(0, 2).toUpperCase();
  }
  const fallback = (username || '').split('@')[0].trim();
  return (fallback || 'U').slice(0, 2).toUpperCase();
}

export interface DemoAccount {
  username: string;
  display_name: string;
  role: string;
  subject_id: string | null;
  demo_hint: string;
}
