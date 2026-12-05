import { create } from "zustand";
import { persist } from "zustand/middleware";

import i18n, { type Lang } from "../locales";
import type { CalendarType } from "../utils/date";

interface PreferencesState {
  lang: Lang;
  dark: boolean;
  calendar: CalendarType;
  setLang: (l: Lang) => void;
  setDark: (d: boolean) => void;
  setCalendar: (c: CalendarType) => void;
}

export const usePreferences = create<PreferencesState>()(
  persist(
    (set) => ({
      lang: "fa", dark: false, calendar: "jalali",
      setLang: (lang) => { void i18n.changeLanguage(lang); set({ lang }); },
      setDark: (dark) => set({ dark }),
      setCalendar: (calendar) => set({ calendar }),
    }),
    {
      name: "pf-preferences",
      onRehydrateStorage: () => (state) => { if (state) void i18n.changeLanguage(state.lang); },
    },
  ),
);

export const isRtl = (lang: Lang) => lang === "fa";
