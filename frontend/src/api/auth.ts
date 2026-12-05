import { api } from "./client";
import { tokenStorage, type User } from "../store/auth";

export async function login(username: string, password: string): Promise<User> {
  const { data } = await api.post<{ access: string; refresh: string }>("/auth/login/", { username, password });
  tokenStorage.set(data.access, data.refresh);
  return fetchMe();
}

export async function fetchMe(): Promise<User> {
  const { data } = await api.get<User>("/auth/me/");
  return data;
}

export async function logout(): Promise<void> {
  const refresh = tokenStorage.refresh;
  try { if (refresh) await api.post("/auth/logout/", { refresh }); } finally { tokenStorage.clear(); }
}
