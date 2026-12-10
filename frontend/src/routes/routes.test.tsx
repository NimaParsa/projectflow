import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "../locales";
import { tokenStorage, useAuth } from "../store/auth";
import { renderWithProviders } from "../test/utils";
import AppRoutes from "./index";

vi.mock("../api/client", () => ({ api: { get: vi.fn().mockResolvedValue({ data: { results: [] } }), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }));

describe("routing guard", () => {
  beforeEach(async () => { await i18n.changeLanguage("en"); tokenStorage.clear(); useAuth.getState().setUser(null); });

  it("redirects unauthenticated users to the login page", () => {
    renderWithProviders(<AppRoutes />);
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows the dashboard shell for authenticated users", async () => {
    useAuth.getState().setUser({ id: "1", username: "nima", email: "", first_name: "Nima", last_name: "", preferred_language: "fa", preferred_calendar: "jalali", timezone: "UTC", is_staff: false, is_superuser: false, company: null, company_name: null });
    renderWithProviders(<AppRoutes />);
    expect(await screen.findByText(/Welcome/)).toBeInTheDocument();   // the dashboard is code-split (lazy)
  });
});
