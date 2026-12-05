import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";

import { tokenStorage, useAuth } from "../store/auth";

export const api = axios.create({ baseURL: "/api/v1" });

api.interceptors.request.use((config) => {
  const token = tokenStorage.access;
  if (token) config.headers.set("Authorization", `Bearer ${token}`);
  return config;
});

let refreshing: Promise<string> | null = null;

async function refreshAccess(): Promise<string> {
  const refresh = tokenStorage.refresh;
  if (!refresh) throw new Error("no refresh token");
  const { data } = await axios.post<{ access: string; refresh?: string }>("/api/v1/auth/refresh/", { refresh });
  tokenStorage.set(data.access, data.refresh);
  return data.access;
}

api.interceptors.response.use(
  (r) => r,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined;
    const isAuthCall = original?.url?.includes("/auth/login/") || original?.url?.includes("/auth/refresh/");
    if (error.response?.status === 401 && original && !original._retry && !isAuthCall) {
      original._retry = true;
      try {
        refreshing = refreshing ?? refreshAccess().finally(() => { refreshing = null; });
        const access = await refreshing;
        original.headers.set("Authorization", `Bearer ${access}`);
        return api(original);
      } catch {
        tokenStorage.clear();
        useAuth.getState().setUser(null);
      }
    }
    return Promise.reject(error);
  },
);

export interface ApiErrorBody { error: { code: string; message: string; details: Record<string, unknown> } }

export function errorMessage(e: unknown, fallback: string): string {
  const body = (e as AxiosError<ApiErrorBody>)?.response?.data;
  return body?.error?.message ?? fallback;
}
