import { create } from "zustand";

export interface User {
  id: string; username: string; email: string; first_name: string; last_name: string;
  preferred_language: string; preferred_calendar: string; timezone: string; is_staff: boolean; is_superuser: boolean;
  company: string | null; company_name: string | null;
}

const ACCESS = "pf_access";
const REFRESH = "pf_refresh";

export const tokenStorage = {
  get access() { return sessionStorage.getItem(ACCESS); },
  get refresh() { return sessionStorage.getItem(REFRESH); },
  set(access: string, refresh?: string) {
    sessionStorage.setItem(ACCESS, access);
    if (refresh) sessionStorage.setItem(REFRESH, refresh);
  },
  clear() { sessionStorage.removeItem(ACCESS); sessionStorage.removeItem(REFRESH); },
};

interface AuthState {
  user: User | null;
  setUser: (u: User | null) => void;
}

export const useAuth = create<AuthState>((set) => ({ user: null, setUser: (user) => set({ user }) }));
