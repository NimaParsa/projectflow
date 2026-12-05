import { screen } from "@testing-library/react";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import i18n from "../../locales";
import AppRoutes from "../../routes";
import { tokenStorage, useAuth } from "../../store/auth";
import { usePreferences } from "../../store/preferences";
import { useCurrentProjectId } from "../../store/project";
import { makeProject, makeUser, mockGet, renderWithProviders } from "../../test/utils";
import { resultColor } from "../workflow/shared";
import MaterialsPage from "./MaterialsPage";
import MRPage from "./MRPage";
import { toBody, toForm } from "./shared";

vi.mock("../../api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn() } }));

const PROC = ["project.view", "material.view", "material.create", "material.edit", "report.export"];

beforeEach(async () => {
  await i18n.changeLanguage("en");
  vi.clearAllMocks();
  tokenStorage.clear();
  useAuth.getState().setUser(makeUser());
  useCurrentProjectId.setState({ projectId: "p1" });
  usePreferences.setState({ lang: "en", calendar: "gregorian", dark: false });
});

describe("helpers", () => {
  it("converts form values to API bodies and back", () => {
    expect(toBody({ a: dayjs("2026-12-05"), b: undefined, c: "x" })).toEqual({ a: "2026-12-05", b: null, c: "x" });
    const f = toForm({ d: "2026-01-02", e: null }, ["d", "e"]);
    expect(dayjs.isDayjs(f.d)).toBe(true);
    expect(f.e).toBeNull();
  });
  it("colours review results", () => {
    expect(resultColor("approved")).toBe("green");
    expect(resultColor("approved_with_comments")).toBe("gold");
  });
});

describe("navigation", () => {
  it("shows My tasks and Procurement; Users only for system administrators", async () => {
    mockGet(api, { "/projects/": { results: [makeProject({ my_permissions: PROC })] }, "/tasks/my/count/": { open: 2, overdue: 0 }, "/notifications/unread-count/": { count: 0 } });
    const { unmount } = renderWithProviders(<AppRoutes />);
    expect(await screen.findByText("My tasks")).toBeInTheDocument();
    expect(screen.getByText("Procurement")).toBeInTheDocument();
    expect(screen.queryByText("Users")).not.toBeInTheDocument();
    unmount();
    useAuth.getState().setUser(makeUser({ is_superuser: true }));
    renderWithProviders(<AppRoutes />);
    expect(await screen.findByText("Users")).toBeInTheDocument();
  });
});

describe("procurement pages", () => {
  it("lists materials with MTO and requested quantities", async () => {
    mockGet(api, {
      "/projects/": { results: [makeProject({ my_permissions: PROC })] },
      "/projects/p1/procurement/materials/": { count: 1, results: [{ id: "m1", material_code: "PIPE-6-CS", description: "6in CS pipe", material_type: "pipe", tag_number: "",
        discipline: null, discipline_code: "PI", unit: "m", quantity: "120", package: null, package_number: null, status: "active", mto_quantity: "100", requested_quantity: "60" }] },
    });
    renderWithProviders(<MaterialsPage />);
    expect(await screen.findByText("PIPE-6-CS")).toBeInTheDocument();
    expect(screen.getByText("Import MTO")).toBeInTheDocument();
    expect(screen.getByText("60")).toBeInTheDocument();
  });

  it("hides create buttons for read-only users", async () => {
    mockGet(api, { "/projects/": { results: [makeProject({ my_permissions: ["project.view", "material.view"] })] },
      "/projects/p1/procurement/requisitions/": { count: 1, results: [{ id: "r1", mr_number: "MR-0001", revision_code: "0", title: "Pipes", status: "under_review",
        review_result: "", items: [], item_count: 2, requested_date: "2026-12-01", required_date: null, discipline_code: null, package_number: null }] } });
    renderWithProviders(<MRPage />);
    expect(await screen.findByText("MR-0001")).toBeInTheDocument();
    expect(screen.getByText("Under review")).toBeInTheDocument();
    expect(screen.queryByText("New requisition")).not.toBeInTheDocument();
  });
});
