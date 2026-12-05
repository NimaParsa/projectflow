import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import Can from "../../components/Can";
import ProjectSelector from "../../components/ProjectSelector";
import { hasPerm } from "../../hooks/useProjects";
import i18n from "../../locales";
import { useAuth } from "../../store/auth";
import { useCurrentProjectId } from "../../store/project";
import { makeProject, makeUser, mockGet, renderWithProviders } from "../../test/utils";
import CompaniesPage from "../companies/CompaniesPage";
import MembersTab from "./MembersTab";
import ProjectsPage from "./ProjectsPage";

vi.mock("../../api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }));

const viewer = makeProject({ id: "p1", project_code: "P1", my_permissions: ["project.view"] });
const admin = makeProject({ id: "p2", project_code: "P2", name: "Beta", my_permissions: ["project.view", "project.manage"] });
const members = { results: [{ id: "m1", user: { id: "u1", username: "eng1", full_name: "Eng One", email: "" }, company: { id: "c1", name: "EPC Co", company_code: "EPC" },
  role: { id: "r1", code: "engineer", name: "Engineer" }, is_active: true }] };

beforeEach(async () => {
  await i18n.changeLanguage("en");
  vi.clearAllMocks();
  useAuth.getState().setUser(makeUser());
  useCurrentProjectId.setState({ projectId: null });
});

describe("permission helpers", () => {
  it("hasPerm reflects the project's permission list", () => {
    expect(hasPerm(viewer, "project.view")).toBe(true);
    expect(hasPerm(viewer, "project.manage")).toBe(false);
    expect(hasPerm(undefined, "project.view")).toBe(false);
  });

  it("Can renders children only when the current project grants the permission", async () => {
    mockGet(api, { "/projects/": { results: [viewer] } });
    renderWithProviders(<><Can perm="project.view"><span>can-view</span></Can><Can perm="project.manage"><span>can-manage</span></Can></>);
    expect(await screen.findByText("can-view")).toBeInTheDocument();
    expect(screen.queryByText("can-manage")).not.toBeInTheDocument();
  });
});

describe("ProjectSelector", () => {
  it("shows the first accessible project and lets the user switch", async () => {
    mockGet(api, { "/projects/": { results: [viewer, admin] } });
    renderWithProviders(<ProjectSelector />);
    expect(await screen.findByText(/P1 — Alpha/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("combobox"));
    await userEvent.click(await screen.findByText(/P2 — Beta/));
    await waitFor(() => expect(useCurrentProjectId.getState().projectId).toBe("p2"));
  });
});

describe("ProjectsPage", () => {
  it("lists projects and hides 'New project' from non-superusers", async () => {
    mockGet(api, { "/projects/": { results: [viewer, admin] } });
    renderWithProviders(<ProjectsPage />);
    expect(await screen.findByText("Alpha")).toBeInTheDocument();
    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /New project/ })).not.toBeInTheDocument();
  });

  it("shows 'New project' to system administrators", async () => {
    useAuth.getState().setUser(makeUser({ is_superuser: true }));
    mockGet(api, { "/projects/": { results: [viewer] } });
    renderWithProviders(<ProjectsPage />);
    expect(await screen.findByRole("button", { name: /New project/ })).toBeInTheDocument();
  });
});

describe("MembersTab", () => {
  it("managers can add and remove members", async () => {
    mockGet(api, { "/projects/p2/members/": members, "/roles/": { results: [] }, "/projects/p2/companies/": { results: [] } });
    renderWithProviders(<MembersTab project={admin} />);
    expect(await screen.findByText(/Eng One/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Add member/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove" })).toBeInTheDocument();
  });

  it("read-only members see the list without any management controls", async () => {
    mockGet(api, { "/projects/p1/members/": members });
    renderWithProviders(<MembersTab project={viewer} />);
    expect(await screen.findByText(/Eng One/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add member/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("Engineer")).toBeInTheDocument();
  });
});

describe("CompaniesPage", () => {
  it("hides company creation unless the user manages some project", async () => {
    mockGet(api, { "/projects/": { results: [viewer] }, "/companies/": { results: [] } });
    renderWithProviders(<CompaniesPage />);
    await screen.findByText("Companies");
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /New company/ })).not.toBeInTheDocument();
  });

  it("shows company creation to project administrators", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/companies/": { results: [] } });
    renderWithProviders(<CompaniesPage />);
    expect(await screen.findByRole("button", { name: /New company/ })).toBeInTheDocument();
  });
});
