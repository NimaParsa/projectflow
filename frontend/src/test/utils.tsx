import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { App as AntApp } from "antd";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";

import type { Project } from "../api/resources";
import type { User } from "../store/auth";

export function renderWithProviders(ui: ReactElement, route = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AntApp><MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter></AntApp>
    </QueryClientProvider>,
  );
}

export const makeProject = (over: Partial<Project> = {}): Project => ({
  id: "p1", project_code: "P1", name: "Alpha", description: "", client_company: null, start_date: "2026-03-21", end_date: null,
  status: "active", settings: {}, timezone: "UTC", my_permissions: ["project.view"], ...over,
});

export const makeUser = (over: Partial<User> = {}): User => ({
  id: "u1", username: "nima", email: "", first_name: "Nima", last_name: "", preferred_language: "fa", preferred_calendar: "jalali",
  timezone: "UTC", is_staff: false, is_superuser: false, company: null, company_name: null, ...over,
});

/** Route mocked axios GETs by URL prefix to canned payloads. */
export function mockGet(api: { get: unknown }, table: Record<string, unknown>) {
  (api.get as ReturnType<typeof import("vitest").vi.fn>).mockImplementation(async (url: string) => {
    const hit = Object.keys(table).filter((k) => url.startsWith(k)).sort((a, b) => b.length - a.length)[0];  // longest prefix wins
    return { data: hit ? table[hit] : { results: [] } };
  });
}
