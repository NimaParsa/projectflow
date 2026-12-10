import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import i18n from "../../locales";
import AppRoutes from "../../routes";
import { tokenStorage, useAuth } from "../../store/auth";
import { usePreferences } from "../../store/preferences";
import { useCurrentProjectId } from "../../store/project";
import { makeProject, makeUser, mockGet, renderWithProviders } from "../../test/utils";
import ReportsPage from "../reports/ReportsPage";
import TQPage from "./TQPage";

vi.mock("../../api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn() } }));

const TQ_PERMS = ["project.view", "document.view", "tq.create", "tq.respond", "report.view", "report.export"];
const tq = {
  id: "t1", tq_number: "TQ-0001", subject: "Nozzle orientation", description: "?", proposed_solution: "", discipline: null, discipline_code: "PR", package: null,
  package_code: null, purchase_package: null, purchase_package_number: null, raised_by_company: "c1", raised_by_company_detail: { id: "c1", company_code: "EPC", name: "EPC" },
  assigned_to_company: null, assigned_to_company_detail: null, assigned_to_user: null, assigned_to_user_detail: null, priority: "high", status: "assigned",
  cost_impact: false, schedule_impact: true, raised_date: "2026-12-01", submitted_at: "2026-12-01T08:00:00Z", response_due_date: "2026-12-04", answered_date: null,
  closed_date: null, review_result: "", related_documents: [], is_overdue: true, days_open: 9, created_by_detail: null, created_at: "2026-12-01T08:00:00Z",
};

beforeEach(async () => {
  await i18n.changeLanguage("en");
  vi.clearAllMocks();
  tokenStorage.clear();
  useAuth.getState().setUser(makeUser());
  useCurrentProjectId.setState({ projectId: "p1" });
  usePreferences.setState({ lang: "en", calendar: "gregorian", dark: false });
});

describe("phase 6-8 navigation", () => {
  it("shows TQ and Reports, and System status only for system administrators", async () => {
    mockGet(api, { "/projects/": { results: [makeProject({ my_permissions: TQ_PERMS })] }, "/tasks/my/count/": { open: 0, overdue: 0 }, "/notifications/unread-count/": { count: 0 } });
    const { unmount } = renderWithProviders(<AppRoutes />);
    expect(await screen.findByText("Technical queries (TQ)")).toBeInTheDocument();
    expect(screen.getByText("Reports")).toBeInTheDocument();
    expect(screen.queryByText("System status")).not.toBeInTheDocument();
    unmount();
    useAuth.getState().setUser(makeUser({ is_superuser: true }));
    renderWithProviders(<AppRoutes />);
    expect(await screen.findByText("System status")).toBeInTheDocument();
  });
});

describe("TQ register", () => {
  it("lists TQs with status, priority and overdue flag", async () => {
    mockGet(api, { "/projects/": { results: [makeProject({ my_permissions: TQ_PERMS })] }, "/projects/p1/tqs/": { count: 1, results: [tq] } });
    renderWithProviders(<TQPage />);
    expect(await screen.findByText("TQ-0001")).toBeInTheDocument();
    expect(screen.getByText("Assigned")).toBeInTheDocument();
    expect(screen.getByText("High")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /New TQ/ })).toBeInTheDocument();
  });

  it("hides the register from users without TQ or report permissions", async () => {
    mockGet(api, { "/projects/": { results: [makeProject({ my_permissions: ["project.view"] })] } });
    renderWithProviders(<TQPage />);
    expect(await screen.findByText("Not found or no access.")).toBeInTheDocument();
  });
});

describe("reports", () => {
  it("shows the catalog grouped and previews a report", async () => {
    mockGet(api, {
      "/projects/": { results: [makeProject({ my_permissions: TQ_PERMS })] },
      "/projects/p1/reports/final-books/": [],
      "/projects/p1/reports/mdr/": { key: "mdr", title: "MDR", title_fa: "MDR", headers: ["Document Number", "Title"], rows: [["P1-PR-0001", "Pump"]], truncated: false },
      "/projects/p1/reports/": [{ key: "mdr", title: "MDR (Master Document Register)", title_fa: "x", group: "engineering", filters: ["discipline"], can_export: true }],
    });
    renderWithProviders(<ReportsPage />);
    const item = await screen.findByText("MDR (Master Document Register)");
    expect(screen.getByText("Engineering")).toBeInTheDocument();
    item.click();
    await waitFor(() => expect(screen.getByText("P1-PR-0001")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /Excel/ })).toBeInTheDocument();
    expect(screen.getByText("Final Book (handover package)")).toBeInTheDocument();
  });
});
