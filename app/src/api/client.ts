import axios, {AxiosError} from 'axios';
import {API_BASE_URL} from '../config';
import {clearAuthSession, getAuthToken} from '../services/secureStore';

type UnauthorizedHandler = () => void;

let onUnauthorizedCallback: UnauthorizedHandler | null = null;

export function setOnUnauthorized(handler: UnauthorizedHandler | null): void {
  onUnauthorizedCallback = handler;
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

apiClient.interceptors.request.use(async config => {
  const token = await getAuthToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  response => response,
  async (error: AxiosError) => {
    if (error.response?.status === 401) {
      await clearAuthSession();
      if (onUnauthorizedCallback) {
        onUnauthorizedCallback();
      }
    }
    return Promise.reject(error);
  },
);

interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
}

export function getApiErrorMessage(
  error: unknown,
  fallback = 'Request failed. Please check your connection.',
): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as ApiErrorPayload | undefined;
    if (data?.error?.message) {
      return data.error.message;
    }
    if (!error.response) {
      return 'Network error: server unreachable.';
    }
    return `Server error (${error.response.status}).`;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export function isNetworkError(error: unknown): boolean {
  if (!axios.isAxiosError(error)) {
    return false;
  }
  return !error.response || error.response.status >= 500;
}
