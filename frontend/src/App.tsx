import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp, ConfigProvider, theme } from "antd";
import enUS from "antd/locale/en_US";
import faIR from "antd/locale/fa_IR";
import { useEffect } from "react";
import { BrowserRouter } from "react-router-dom";

import { fetchMe } from "./api/auth";
import AppRoutes from "./routes";
import { tokenStorage, useAuth } from "./store/auth";
import { isRtl, usePreferences } from "./store/preferences";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

export default function App() {
  const { lang, dark } = usePreferences();
  const setUser = useAuth((s) => s.setUser);
  const rtl = isRtl(lang);

  useEffect(() => {
    document.documentElement.dir = rtl ? "rtl" : "ltr";
    document.documentElement.lang = lang;
  }, [rtl, lang]);

  useEffect(() => {
    if (tokenStorage.access) fetchMe().then(setUser).catch(() => { tokenStorage.clear(); setUser(null); });
  }, [setUser]);

  return (
    <ConfigProvider
      direction={rtl ? "rtl" : "ltr"}
      locale={rtl ? faIR : enUS}
      theme={{ algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm, token: { colorPrimary: "#1f4e79" } }}
    >
      <AntApp>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter><AppRoutes /></BrowserRouter>
        </QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  );
}
