import axios, { type AxiosRequestConfig } from 'axios';

/**
 * Browser SPA authenticates exclusively with httpOnly cookies
 * (access_token + rotating refresh_token, SameSite=Lax). No JWT is ever
 * stored in web storage; `withCredentials` sends the cookies and the
 * 15-minute access cookie is transparently refreshed on 401.
 */
/** Shared axios instance (cookie credentials, 401 refresh interceptor). */
export const api = axios.create({
  baseURL: '',
  timeout: 120000,
  withCredentials: true,
});

type RetriableConfig = AxiosRequestConfig & { _retried?: boolean };

let refreshInFlight: Promise<boolean> | null = null;

async function tryRefreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = axios
      .post('/api/auth/refresh', {}, { withCredentials: true, timeout: 30000 })
      .then(() => true)
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error?.config as RetriableConfig | undefined;
    const url = config?.url ?? '';
    const isAuthEndpoint =
      url.includes('/api/auth/login') || url.includes('/api/auth/refresh');
    if (error?.response?.status === 401 && config && !config._retried && !isAuthEndpoint) {
      config._retried = true;
      const refreshed = await tryRefreshSession();
      if (refreshed) {
        return api(config);
      }
      if (typeof window !== 'undefined' && !window.location.pathname.includes('/login')) {
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  },
);

/** Normalise axios/FastAPI error shapes into a readable message. */
export function getErrorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg).join(', ');
    return err.message || 'Request failed';
  }
  if (err instanceof Error) return err.message;
  return 'An unexpected error occurred';
}
