import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import type { CommentItem, CommentSheetDetail } from "../../api/comments";
import type { TransmittalDetail } from "../../api/transmittals";
import i18n from "../../locales";
import { useAuth } from "../../store/auth";
import { usePreferences } from "../../store/preferences";
import { useCurrentProjectId } from "../../store/project";
import { makeProject, makeUser, mockGet, renderWithProviders } from "../../test/utils";
import CommentsRegisterPage from "../comments/CommentsRegisterPage";
import { commentActions } from "../comments/CommentSheetDrawer";
import TransmittalDetailPage, { availableActions } from "./TransmittalDetailPage";
import TransmittalsPage from "./TransmittalsPage";

vi.mock("../../api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn() } }));

const DC = ["project.view", "document.view", "transmittal.create", "transmittal.send", "transmittal.receive", "transmittal.close", "report.export",
  "comment.create", "comment.reply", "comment.resolve"];
const dc = makeProject({ my_permissions: DC });
const viewer = makeProject({ my_permissions: ["project.view", "document.view"] });
const co = (code: string) => ({ id: code.toLowerCase(), company_code: code, name: `Company ${code}` });

const tr = (over: Partial<TransmittalDetail> = {}): TransmittalDetail => ({
  id: "t1", transmittal_number: "", display_number: "DRAFT-t1", transmittal_type: "outgoing", status: "draft", sender_company: co("EPC"), recipient_company: co("OWN"),
  sender_user: { id: "u1", username: "nima", name: "Nima Parsa" }, recipient_user: null, attention: "", discipline: null, purpose: { id: "fr", code: "FR", name: "For Review" },
  subject: "Design criteria", message: "", issue_date: null, response_due_date: null, revision_code: "0", revision_issue: "First issue", sent_at: null, received_at: null,
  received_by: null, receipt_note: "", closed_at: null, cancelled_at: null, cancel_reason: "", item_count: 1, created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:00:00Z",
  items: [{ id: "i1", sequence: 1, document: { id: "d1", document_number: "P1-PR-PID-0001", title: "Cooling water P&ID", discipline: "PR", document_type: "PID" },
    revision: { id: "r1", revision_code: "0", status: "IFC", submitted_at: null, closed_at: null }, item_note: "", response_due_date: null, response_code: "", response_note: "", responded_at: null }],
  copies: [], comment_sheets: [], ...over,
});

const cmt = (over: Partial<CommentItem> = {}): CommentItem => ({
  id: "c1", sheet: "s1", sheet_number: "P1-PR-PID-0001-R0-CS01-OWN", document: { id: "d1", document_number: "P1-PR-PID-0001", revision_id: "r1", revision_code: "0" },
  comment_number: 1, comment_text: "Check nozzle orientation", comment_type: "technical", discipline: null, discipline_code: null, page_number: "", drawing_reference: "",
  priority: "high", response_text: "", responded_by: null, responded_at: null, resolution_status: "open", resolved_by: null, resolved_at: null, carried_from: null,
  carried_from_label: null, created_by: { id: "u2", username: "rev", name: "Reviewer" }, created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:00:00Z", ...over,
});

beforeEach(async () => {
  await i18n.changeLanguage("en");
  vi.clearAllMocks();
  useAuth.getState().setUser(makeUser());
  useCurrentProjectId.setState({ projectId: "p1" });
  usePreferences.setState({ lang: "en", calendar: "gregorian", dark: false });
});

describe("pure helpers", () => {
  const all = (code: string) => DC.includes(code);
  it("offers lifecycle actions by status, type and permission", () => {
    expect(availableActions(tr(), all)).toEqual(["ready", "send", "cancel"]);
    expect(availableActions(tr({ status: "ready" }), all)).toEqual(["to-draft", "send", "cancel"]);
    expect(availableActions(tr({ transmittal_type: "incoming" }), all)).toEqual(["ready", "register", "cancel"]);
    expect(availableActions(tr({ status: "sent" }), all)).toEqual(["acknowledge", "cancel"]);
    expect(availableActions(tr({ status: "received" }), all)).toEqual(["close"]);
    expect(availableActions(tr({ status: "closed" }), all)).toEqual([]);
    expect(availableActions(tr(), (c) => c === "transmittal.create")).toEqual(["ready", "cancel"]);
  });

  it("offers comment actions by resolution status and permission", () => {
    const all2 = (c: string) => DC.includes(c);
    expect(commentActions(cmt(), all2)).toEqual(["respond", "resolve", "reject"]);
    expect(commentActions(cmt({ resolution_status: "resolved" }), all2)).toEqual(["close", "reopen"]);
    expect(commentActions(cmt({ resolution_status: "closed" }), all2)).toEqual(["reopen"]);
    expect(commentActions(cmt(), (c) => c === "comment.reply")).toEqual(["respond"]);
  });
});

describe("Transmittal register", () => {
  it("lists transmittals and shows create/export only with permission", async () => {
    const sent = tr({ id: "t2", transmittal_number: "TR-004", status: "sent", issue_date: "2026-11-14" });
    mockGet(api, { "/projects/": { results: [dc] }, "/projects/p1/transmittals/": { count: 2, results: [tr(), sent] } });
    const { unmount } = renderWithProviders(<TransmittalsPage />);
    expect(await screen.findByText("TR-004")).toBeInTheDocument();
    expect(screen.getByText("Sent")).toBeInTheDocument();
    expect(screen.getAllByText("Draft").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /New transmittal/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Export Excel/ })).toBeInTheDocument();
    unmount();
    mockGet(api, { "/projects/": { results: [viewer] }, "/projects/p1/transmittals/": { count: 1, results: [sent] } });
    renderWithProviders(<TransmittalsPage />);
    expect(await screen.findByText("TR-004")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /New transmittal/ })).not.toBeInTheDocument();
  });

  it("sends the status filter to the server", async () => {
    mockGet(api, { "/projects/": { results: [dc] }, "/projects/p1/transmittals/": { count: 0, results: [] } });
    renderWithProviders(<TransmittalsPage />);
    await screen.findByRole("button", { name: /New transmittal/ });
    await userEvent.click(screen.getAllByRole("combobox")[0]!);
    await userEvent.click(await screen.findByTitle("Received"));
    await waitFor(() => expect((api.get as ReturnType<typeof vi.fn>).mock.calls.some(([url, cfg]) => String(url).endsWith("/transmittals/") && cfg?.params?.status === "received")).toBe(true));
  });
});

describe("Transmittal detail", () => {
  const route = (ui: React.ReactElement) => renderWithProviders(<Routes><Route path="/transmittals/:trId" element={ui} /></Routes>, "/transmittals/t1");

  it("sends a draft after confirmation", async () => {
    mockGet(api, { "/projects/": { results: [dc] }, "/projects/p1/transmittals/t1/": tr() });
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: tr({ status: "sent", transmittal_number: "TR-001" }) });
    route(<TransmittalDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Send" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "OK" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/projects/p1/transmittals/t1/send/", {}));
    expect(await screen.findByText("TR-001")).toBeInTheDocument();
  });

  it("shows issued transmittals as frozen with receipt and response actions", async () => {
    mockGet(api, { "/projects/": { results: [dc] }, "/projects/p1/transmittals/t1/": tr({ status: "sent", transmittal_number: "TR-002" }) });
    route(<TransmittalDetailPage />);
    expect(await screen.findByText(/Issued transmittals are frozen/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Acknowledge receipt" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record response" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();
  });

  it("requires a reason to cancel a sent transmittal", async () => {
    mockGet(api, { "/projects/": { results: [dc] }, "/projects/p1/transmittals/t1/": tr({ status: "sent", transmittal_number: "TR-002" }) });
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: tr({ status: "cancelled", transmittal_number: "TR-002" }) });
    route(<TransmittalDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Cancel transmittal" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "OK" }));
    expect(await within(dialog).findByText("This field is required.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.type(within(dialog).getByRole("textbox"), "Wrong revision");
    await userEvent.click(within(dialog).getByRole("button", { name: "OK" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/projects/p1/transmittals/t1/cancel/", { reason: "Wrong revision" }));
  });
});

describe("Comments", () => {
  it("register shows outstanding comments and opens the sheet to respond", async () => {
    const sheet: CommentSheetDetail = {
      id: "s1", sheet_number: "P1-PR-PID-0001-R0-CS01-OWN", document: { id: "d1", document_number: "P1-PR-PID-0001", title: "x", revision_id: "r1", revision_code: "0" },
      reviewer_company: { id: "own", company_code: "OWN", name: "Owner" }, transmittal: null, review_round: 1, status: "open", received_at: "2026-12-01T10:00:00Z",
      due_date: null, closed_at: null, remarks: "", created_by: null, created_at: "2026-12-01T10:00:00Z", counts: { total: 1, outstanding: 1 }, comments: [cmt()],
    };
    mockGet(api, { "/projects/": { results: [dc] }, "/projects/p1/comments/": { count: 1, results: [cmt()] }, "/projects/p1/comment-sheets/s1/": sheet,
      "/projects/p1/documents/d1/revisions/": [], "/projects/p1/disciplines/": [], "/projects/p1/document-types/": [], "/projects/p1/statuses/": [],
      "/projects/p1/packages/": [], "/projects/p1/companies/": { results: [] } });
    (api.post as ReturnType<typeof vi.fn>).mockResolvedValue({ data: cmt({ resolution_status: "answered", response_text: "Fixed" }) });
    renderWithProviders(<CommentsRegisterPage />);
    expect(await screen.findByText("Check nozzle orientation")).toBeInTheDocument();
    await waitFor(() => expect((api.get as ReturnType<typeof vi.fn>).mock.calls.some(([url, cfg]) => String(url).endsWith("/comments/") && cfg?.params?.outstanding === "true")).toBe(true));
    await userEvent.click(screen.getByText("P1-PR-PID-0001-R0-CS01-OWN"));
    await userEvent.click(await screen.findByRole("button", { name: "Respond" }));
    const dialog = (await screen.findAllByRole("dialog")).at(-1)!;
    await userEvent.type(within(dialog).getByRole("textbox"), "Fixed");
    await userEvent.click(within(dialog).getByRole("button", { name: "OK" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/projects/p1/comments/c1/respond/", { text: "Fixed" }));
  });
});
