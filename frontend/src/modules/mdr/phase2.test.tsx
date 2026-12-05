import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import type { Doc, Revision } from "../../api/engineering";
import i18n from "../../locales";
import { useAuth } from "../../store/auth";
import { useCurrentProjectId } from "../../store/project";
import { useMdrView } from "../../store/mdrView";
import { usePreferences } from "../../store/preferences";
import { makeProject, makeUser, mockGet, renderWithProviders } from "../../test/utils";
import { filenameFromDisposition } from "../../utils/download";
import { autoMap } from "./autoMap";
import DocumentDetailPage from "./DocumentDetailPage";
import ImportWizard from "./ImportWizard";
import MdrPage from "./MdrPage";

vi.mock("../../api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }));

const ALL = ["project.view", "project.manage", "document.view", "document.create", "document.edit", "document.submit", "document.revise", "document.close", "document.import", "report.export"];
const admin = makeProject({ id: "p1", project_code: "P1", name: "Alpha", my_permissions: ALL });
const viewer = makeProject({ id: "p1", project_code: "P1", name: "Alpha", my_permissions: ["project.view", "document.view"] });

const doc = (over: Partial<Doc> = {}): Doc => ({
  id: "d1", document_number: "P1-PR-PID-0001", title: "Cooling water P&ID", package: { id: "k1", code: "PKG-A", name: "A" }, discipline: { id: "x1", code: "PR", name: "Process" },
  document_type: { id: "t1", code: "PID", name: "P&ID" }, originator_company: { id: "c1", company_code: "OWN", name: "Owner" }, responsible_company: { id: "c2", company_code: "EPC", name: "EPC" },
  planned_date: "2026-03-21", forecast_date: null, actual_date: null, document_priority: "normal", document_weight: "1.0000",
  current_revision: { id: "r1", revision_code: "0", revision_sequence: 1, submitted_at: null, closed_at: null },
  current_status: { id: "s1", code: "DRAFT", name: "Draft", color: "#8c8c8c", category: "draft", progress_contribution: "10.00", is_terminal: false },
  lifecycle_status: "active", is_overdue: false, is_incomplete: false, metadata: {}, updated_at: "2026-03-01T10:00:00Z", ...over,
});
const rev = (over: Partial<Revision> = {}): Revision => ({
  id: "r1", document: "d1", document_number: "P1-PR-PID-0001", revision_code: "0", revision_sequence: 1, revision_type: "internal", revision_date: null,
  issue_status: { id: "s1", code: "DRAFT", name: "Draft", color: "#8c8c8c" }, submitted_at: null, closed_at: null, is_closed: false, description: "", change_summary: "First issue", created_by: "nima", created_at: "2026-03-01T10:00:00Z", ...over,
});
const page = (...docs: Doc[]) => ({ count: docs.length, results: docs });
const seededConfig = {
  "/projects/p1/disciplines/": [{ id: "x1", code: "PR", name: "Process", is_active: true, sort_order: 0 }],
  "/projects/p1/document-types/": [], "/projects/p1/statuses/": [], "/projects/p1/packages/": [], "/projects/p1/companies/": { results: [] },
};

beforeEach(async () => {
  await i18n.changeLanguage("en");
  vi.clearAllMocks();
  useAuth.getState().setUser(makeUser());
  useCurrentProjectId.setState({ projectId: "p1" });
  useMdrView.setState({ byProject: {} });
  usePreferences.setState({ lang: "en", calendar: "gregorian", dark: false });
});

describe("pure helpers", () => {
  it("autoMap matches common header spellings and never maps one column twice", () => {
    expect(autoMap(["Doc No", "Document Title", "Disc", "Type", "From", "To", "Rev", "Weight"])).toEqual({
      document_number: "Doc No", title: "Document Title", discipline: "Disc", document_type: "Type", originator_company: "From", responsible_company: "To",
      document_weight: "Weight", revision_code: "Rev" });
    expect(autoMap(["title", "title"])).toEqual({ title: "title" });
    expect(autoMap(["شماره مدرک", "عنوان"])).toEqual({ document_number: "شماره مدرک", title: "عنوان" });
  });

  it("reads file names from Content-Disposition, including UTF-8 names", () => {
    expect(filenameFromDisposition('attachment; filename="plan.pdf"', "x")).toBe("plan.pdf");
    expect(filenameFromDisposition("attachment; filename*=UTF-8''%D9%86%D9%82%D8%B4%D9%87.pdf", "x")).toBe("نقشه.pdf");
    expect(filenameFromDisposition(undefined, "fallback.bin")).toBe("fallback.bin");
  });

  it("saved views are per project and saving the same name replaces it", () => {
    const { saveView, deleteView } = useMdrView.getState();
    saveView("p1", { name: "Mine", filters: { q: "a" }, hidden: [], ordering: "" });
    saveView("p1", { name: "Mine", filters: { q: "b" }, hidden: ["title"], ordering: "title" });
    saveView("p2", { name: "Other", filters: {}, hidden: [], ordering: "" });
    expect(useMdrView.getState().byProject.p1?.views).toHaveLength(1);
    expect(useMdrView.getState().byProject.p1?.views[0]?.filters.q).toBe("b");
    deleteView("p1", "Mine");
    expect(useMdrView.getState().byProject.p1?.views).toHaveLength(0);
    expect(useMdrView.getState().byProject.p2?.views).toHaveLength(1);
  });
});

describe("MdrPage", () => {
  it("lists documents and shows management buttons only with the right permissions", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(doc()), ...seededConfig });
    const { unmount } = renderWithProviders(<MdrPage />);
    expect(await screen.findByText("P1-PR-PID-0001")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /New document/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Import/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Export CSV/ })).toBeInTheDocument();
    unmount();

    mockGet(api, { "/projects/": { results: [viewer] }, "/projects/p1/documents/": page(doc()), ...seededConfig });
    renderWithProviders(<MdrPage />);
    expect(await screen.findByText("P1-PR-PID-0001")).toBeInTheDocument();
    for (const name of [/New document/, /Import/, /Export CSV/, /Export Excel/]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  });

  it("shows documents with empty classification fields without breaking and flags them as incomplete", async () => {
    const legacy = doc({ discipline: null, document_type: null, originator_company: null, responsible_company: null, is_incomplete: true });
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(legacy), ...seededConfig });
    renderWithProviders(<MdrPage />);
    expect(await screen.findByText("P1-PR-PID-0001")).toBeInTheDocument();
    expect(screen.getByText("Incomplete")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Incomplete only" }));
    await waitFor(() => expect((api.get as ReturnType<typeof vi.fn>).mock.calls.some(([, cfg]) => cfg?.params?.incomplete === true)).toBe(true));
  });

  it("renders dates in the user's calendar (Jalali) and marks overdue documents", async () => {
    usePreferences.setState({ lang: "fa", calendar: "jalali" });
    await i18n.changeLanguage("fa");
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(doc({ is_overdue: true })), ...seededConfig });
    renderWithProviders(<MdrPage />);
    expect(await screen.findByText("۱۴۰۵/۰۱/۰۱")).toBeInTheDocument();
    expect(screen.getAllByText("عقب‌افتاده").length).toBeGreaterThan(0);
  });

  it("shows every column when the user turns them all on (empty selection is not 'unset')", async () => {
    useMdrView.getState().setHidden("p1", []);
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(doc()), ...seededConfig });
    renderWithProviders(<MdrPage />);
    for (const name of ["Package", "Originator", "Forecast", "Actual", "Weight", "Updated"]) expect(await screen.findByRole("columnheader", { name })).toBeInTheDocument();
  });

  it("hides columns that are off by default and lets the user turn them on", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(doc()), ...seededConfig });
    const { unmount } = renderWithProviders(<MdrPage />);
    await screen.findByText("P1-PR-PID-0001");
    expect(screen.queryByRole("columnheader", { name: "Package" })).not.toBeInTheDocument();
    unmount();
    useMdrView.getState().setHidden("p1", []);
    renderWithProviders(<MdrPage />);
    expect(await screen.findByRole("columnheader", { name: "Package" })).toBeInTheDocument();
    expect(await screen.findByText("PKG-A")).toBeInTheDocument();
  });

  it("sorts (multi-column) and searches on the server", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(doc()), ...seededConfig });
    renderWithProviders(<MdrPage />);
    await screen.findByText("P1-PR-PID-0001");
    await userEvent.click(screen.getByRole("columnheader", { name: "Title" }));
    await waitFor(() => expect((api.get as ReturnType<typeof vi.fn>).mock.calls.some(([url, cfg]) => String(url).endsWith("/documents/") && String(cfg?.params?.ordering) === "document_number,title")).toBe(true));
    await userEvent.type(screen.getByPlaceholderText("Search number or title"), "cooling{enter}");
    await waitFor(() => expect((api.get as ReturnType<typeof vi.fn>).mock.calls.some(([, cfg]) => cfg?.params?.q === "cooling")).toBe(true));
  });

  it("offers to create the standard configuration for a project that has none", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/": page(), "/projects/p1/disciplines/": [], "/projects/p1/document-types/": [],
      "/projects/p1/statuses/": [], "/projects/p1/packages/": [], "/projects/p1/companies/": { results: [] } });
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: {} });
    renderWithProviders(<MdrPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Create standard configuration" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/projects/p1/engineering/seed-defaults/"));
  });
});

describe("DocumentDetailPage", () => {
  const renderDetail = (project = admin, revisions: Revision[] = [rev()]) => {
    mockGet(api, { "/projects/": { results: [project] }, "/projects/p1/documents/d1/revisions/": revisions, "/projects/p1/documents/d1/history/": [],
      "/projects/p1/documents/d1/": doc(), ...seededConfig });
    return renderWithProviders(<Routes><Route path="/mdr/:docId" element={<DocumentDetailPage />} /></Routes>, "/mdr/d1");
  };

  it("shows the document header and revision actions to people who may use them", async () => {
    renderDetail();
    expect(await screen.findByText("Cooling water P&ID")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Revisions" }));
    expect(await screen.findByText("First issue")).toBeInTheDocument();
    for (const name of ["Submit", "Change status", "Close revision", "New revision"]) expect(screen.getByRole("button", { name })).toBeInTheDocument();
  });

  it("opens a document that has no discipline/type/companies yet and lets an editor complete them", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/d1/revisions/": [rev()], "/projects/p1/documents/d1/history/": [],
      "/projects/p1/documents/d1/": doc({ discipline: null, document_type: null, originator_company: null, responsible_company: null, is_incomplete: true }), ...seededConfig });
    renderWithProviders(<Routes><Route path="/mdr/:docId" element={<DocumentDetailPage />} /></Routes>, "/mdr/d1");
    expect(await screen.findByText("Cooling water P&ID")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByRole("combobox", { name: "Discipline" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Type" })).toBeInTheDocument();
  });

  it("hides revision actions from read-only users and closed revisions cannot be changed", async () => {
    const { unmount } = renderDetail(viewer);
    await screen.findByText("Cooling water P&ID");
    await userEvent.click(screen.getByRole("tab", { name: "Revisions" }));
    await screen.findByText("First issue");
    for (const name of ["Submit", "Change status", "Close revision", "New revision"]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    unmount();
    renderDetail(admin, [rev({ is_closed: true, closed_at: "2026-03-02T00:00:00Z", submitted_at: "2026-03-01T12:00:00Z" })]);
    await screen.findByText("Cooling water P&ID");
    await userEvent.click(screen.getByRole("tab", { name: "Revisions" }));
    await screen.findByText("First issue");
    expect(screen.queryByRole("button", { name: "Close revision" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change status" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit" })).not.toBeInTheDocument();
  });

  it("files tab: upload and delete controls disappear for closed revisions", async () => {
    mockGet(api, { "/projects/": { results: [admin] }, "/projects/p1/documents/d1/revisions/": [rev({ is_closed: true, closed_at: "2026-03-02T00:00:00Z" })],
      "/projects/p1/revisions/r1/attachments/": [{ id: "a1", document_revision: "r1", original_filename: "plan.pdf", mime_type: "application/pdf", file_size: 2048,
        checksum: "a".repeat(64), uploaded_by: "nima", uploaded_at: "2026-03-01T10:00:00Z", description: "", is_primary: true }],
      "/projects/p1/documents/d1/": doc(), ...seededConfig });
    renderWithProviders(<Routes><Route path="/mdr/:docId" element={<DocumentDetailPage />} /></Routes>, "/mdr/d1");
    await screen.findByText("Cooling water P&ID");
    await userEvent.click(screen.getByRole("tab", { name: "Files" }));
    expect(await screen.findByText("plan.pdf")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Upload file/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
  });
});

describe("ImportWizard", () => {
  const job = (headers: string[]) => ({ id: "j1", status: "uploaded", original_filename: "mdr.csv", sheet: "CSV", mode: "create", mapping: {}, errors: [],
    summary: { sheets: ["CSV"], headers, preview: [], rows: 3 } });
  const pickFile = async () => {
    const input = document.body.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["a"], "mdr.csv", { type: "text/csv" })] } });
  };

  it("maps columns automatically and enables validation when all required fields are mapped", async () => {
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: job(["document_number", "title", "discipline", "document_type", "originator_company", "responsible_company"]) });
    renderWithProviders(<ImportWizard pid="p1" open onClose={() => {}} />);
    await pickFile();
    const validate = await screen.findByRole("button", { name: "Validate" });
    expect(validate).toBeEnabled();
    expect(screen.getByText(/Dates may be Gregorian/)).toBeInTheDocument();
  });

  it("blocks validation and names the missing field when the document number column is absent", async () => {
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: job(["title", "discipline"]) });
    renderWithProviders(<ImportWizard pid="p1" open onClose={() => {}} />);
    await pickFile();
    const validate = await screen.findByRole("button", { name: "Validate" });
    expect(validate).toBeDisabled();
    expect(screen.getByText("document_number")).toBeInTheDocument();   // the red "missing" hint
  });

  it("stars only document_number and title; discipline, type and both companies are optional", async () => {
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: job(["document_number", "title"]) });
    renderWithProviders(<ImportWizard pid="p1" open onClose={() => {}} />);
    await pickFile();
    expect(await screen.findByText("document_number *")).toBeInTheDocument();
    expect(screen.getByText("title *")).toBeInTheDocument();
    for (const field of ["discipline", "document_type", "originator_company", "responsible_company"]) {
      expect(screen.getByText(field)).toBeInTheDocument();
      expect(screen.queryByText(`${field} *`)).not.toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "Validate" })).toBeEnabled();     // number + title are enough
  });

  it("shows validation errors, offers the error file and does not allow running the import", async () => {
    (api.post as ReturnType<typeof vi.fn>)
      .mockResolvedValueOnce({ data: job(["document_number", "title", "discipline", "document_type", "originator_company", "responsible_company"]) })
      .mockResolvedValueOnce({ data: { ...job([]), status: "validated", errors: [{ row: 3, field: "discipline", message: "Unknown discipline 'XX'." }],
        summary: { rows: 3, create: 2, update: 0, errors: 1 } } });
    renderWithProviders(<ImportWizard pid="p1" open onClose={() => {}} />);
    await pickFile();
    await userEvent.click(await screen.findByRole("button", { name: "Validate" }));
    expect(await screen.findByText("Unknown discipline 'XX'.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run import" })).toBeDisabled();
    expect(within(document.body).getByRole("button", { name: "Download errors" })).toBeInTheDocument();
  });

  const HEADERS = ["document_number", "title", "discipline", "document_type"];
  const missing = { discipline: [{ code: "GN", rows: 1 }], document_type: [{ code: "DWG", rows: 2 }, { code: "LIS", rows: 1 }] };

  it("lists codes the project does not define and re-validates with create_missing_codes after one click", async () => {
    const post = api.post as ReturnType<typeof vi.fn>;
    post.mockReset();
    post
      .mockResolvedValueOnce({ data: job(HEADERS) })
      .mockResolvedValueOnce({ data: { ...job([]), status: "validated", errors: [{ row: 2, field: "discipline", message: "Unknown discipline 'GN'." }],
        summary: { rows: 3, create: 0, update: 0, errors: 4, missing_codes: missing, create_missing: false } } })
      .mockResolvedValueOnce({ data: { ...job([]), status: "validated", errors: [], summary: { rows: 3, create: 3, update: 0, errors: 0, missing_codes: missing, create_missing: true } } });
    renderWithProviders(<ImportWizard pid="p1" open canManage onClose={() => {}} />);
    await pickFile();
    await userEvent.click(await screen.findByRole("button", { name: "Validate" }));
    expect(await screen.findByText("3 codes in the file are not defined in this project yet.")).toBeInTheDocument();
    for (const code of ["GN", "DWG", "LIS"]) expect(screen.getByText(code)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run import" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Create these 3 codes and validate again" }));
    expect(await screen.findByText(/These 3 codes will be created when you run the import/)).toBeInTheDocument();
    expect(post.mock.calls[2]?.[1]).toMatchObject({ create_missing_codes: true, mode: "create" });
    expect(screen.getByText("Run import").closest("button")).toBeEnabled();
  });

  it("does not offer to create codes to users who cannot manage the project", async () => {
    (api.post as ReturnType<typeof vi.fn>)
      .mockResolvedValueOnce({ data: job(HEADERS) })
      .mockResolvedValueOnce({ data: { ...job([]), status: "validated", errors: [{ row: 2, field: "discipline", message: "Unknown discipline 'GN'." }],
        summary: { rows: 3, create: 0, update: 0, errors: 4, missing_codes: missing, create_missing: false } } });
    renderWithProviders(<ImportWizard pid="p1" open onClose={() => {}} />);
    await pickFile();
    await userEvent.click(await screen.findByRole("button", { name: "Validate" }));
    expect(await screen.findByText(/Ask a project administrator/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Create these/ })).not.toBeInTheDocument();
  });
});
