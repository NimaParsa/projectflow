import type { AttachmentItem } from "./engineering";
import { api } from "./client";
import type { Paged } from "./resources";

export interface CompanyRef { id: string; company_code: string; name: string }
export interface UserRef { id: string; username: string; name: string }
export type TransmittalStatus = "draft" | "ready" | "sent" | "received" | "closed" | "cancelled";
export type TransmittalType = "outgoing" | "incoming" | "internal";

export interface Transmittal {
  id: string; transmittal_number: string; display_number: string; transmittal_type: TransmittalType; status: TransmittalStatus;
  sender_company: CompanyRef; recipient_company: CompanyRef; sender_user: UserRef | null; recipient_user: UserRef | null; attention: string;
  discipline: { id: string; code: string; name: string } | null; purpose: { id: string; code: string; name: string }; subject: string; message: string;
  issue_date: string | null; response_due_date: string | null; revision_code: string; revision_issue: string; sent_at: string | null; received_at: string | null;
  received_by: UserRef | null; receipt_note: string; closed_at: string | null; cancelled_at: string | null; cancel_reason: string; item_count: number;
  created_at: string; updated_at: string;
}
export interface TransmittalItem {
  id: string; sequence: number; document: { id: string; document_number: string; title: string; discipline: string | null; document_type: string | null };
  revision: { id: string; revision_code: string; status: string | null; submitted_at: string | null; closed_at: string | null };
  item_note: string; response_due_date: string | null; response_code: string; response_note: string; responded_at: string | null;
}
export interface TransmittalCopy { id: string; company: CompanyRef; user: UserRef | null; method: "official" | "copy" | "information" }
export interface TransmittalDetail extends Transmittal {
  items: TransmittalItem[]; copies: TransmittalCopy[]; comment_sheets: { id: string; sheet_number: string; status: string }[];
}
export interface Purpose { id: string; code: string; name: string; issue_description: string; is_active: boolean; sort_order: number }
export interface TransmittalSettings { require_submitted_revision: boolean; default_response_days: number; pdf_title: string; footer_website: string }
export interface DistributionRule {
  id: string; company: string; company_detail: CompanyRef; user: string | null; user_detail: UserRef | null; discipline: string | null; document_type: string | null;
  package: string | null; distribution_method: "official" | "copy" | "information"; priority: number; is_active: boolean; note: string;
}
export interface Suggestion { company: { id: string; code: string; name: string }; method: "official" | "copy" | "information"; users: { id: string; name: string }[]; documents: string[] }
export interface BrandingAsset { id: string; kind: "logo_left" | "logo_right" | "signature"; user: UserRef | null; original_filename: string; mime_type: string; uploaded_at: string }

const p = (pid: string, tail: string) => `/projects/${pid}/${tail}`;
const tr = (pid: string, id: string, tail = "") => p(pid, `transmittals/${id}/${tail}`);

export const transmittalsApi = {
  list: (pid: string, params: Record<string, unknown>) => api.get<Paged<Transmittal>>(p(pid, "transmittals/"), { params }).then((r) => r.data),
  get: (pid: string, id: string) => api.get<TransmittalDetail>(tr(pid, id)).then((r) => r.data),
  create: (pid: string, body: Record<string, unknown>) => api.post<TransmittalDetail>(p(pid, "transmittals/"), body).then((r) => r.data),
  update: (pid: string, id: string, body: Record<string, unknown>) => api.patch<TransmittalDetail>(tr(pid, id), body).then((r) => r.data),
  remove: (pid: string, id: string) => api.delete(tr(pid, id)),
  addItems: (pid: string, id: string, items: { document_revision: string; item_note?: string }[]) =>
    api.post<TransmittalDetail>(tr(pid, id, "items/"), { items }).then((r) => r.data),
  removeItem: (pid: string, id: string, itemId: string) => api.delete<TransmittalDetail>(tr(pid, id, `items/${itemId}/`)).then((r) => r.data),
  respondItem: (pid: string, id: string, itemId: string, body: { response_code: string; response_note: string }) =>
    api.post<TransmittalDetail>(tr(pid, id, `items/${itemId}/response/`), body).then((r) => r.data),
  setCopies: (pid: string, id: string, copies: { company: string; user?: string | null; method: string }[]) =>
    api.put<TransmittalDetail>(tr(pid, id, "copies/"), { copies }).then((r) => r.data),
  action: (pid: string, id: string, action: "ready" | "to-draft" | "send" | "register" | "acknowledge" | "close" | "cancel", body: Record<string, unknown> = {}) =>
    api.post<TransmittalDetail>(tr(pid, id, `${action}/`), body).then((r) => r.data),
  pdfUrl: (pid: string, id: string) => tr(pid, id, "pdf/"),
  files: (pid: string, id: string) => api.get<{ item: string; attachments: AttachmentItem[] }[]>(tr(pid, id, "files/")).then((r) => r.data),
  exportUrl: (pid: string) => p(pid, "transmittals/export/"),
  nextNumber: (pid: string, sender?: string) => api.get<{ number: string | null }>(p(pid, "transmittals/next-number/"), { params: { sender_company: sender } }).then((r) => r.data.number),
  suggest: (pid: string, revisions: string[], exclude: string[] = []) =>
    api.post<Suggestion[]>(p(pid, "transmittals/suggest-recipients/"), { revisions, exclude_companies: exclude }).then((r) => r.data),
  settings: (pid: string) => api.get<TransmittalSettings>(p(pid, "transmittals/settings/")).then((r) => r.data),
  patchSettings: (pid: string, body: Partial<TransmittalSettings>) => api.patch<TransmittalSettings>(p(pid, "transmittals/settings/"), body).then((r) => r.data),
};
export const purposesApi = {
  list: (pid: string) => api.get<Purpose[]>(p(pid, "transmittal-purposes/")).then((r) => r.data),
  create: (pid: string, body: Partial<Purpose>) => api.post<Purpose>(p(pid, "transmittal-purposes/"), body).then((r) => r.data),
  update: (pid: string, id: string, body: Partial<Purpose>) => api.patch<Purpose>(p(pid, `transmittal-purposes/${id}/`), body).then((r) => r.data),
};
export const distributionApi = {
  list: (pid: string) => api.get<DistributionRule[]>(p(pid, "distribution-rules/")).then((r) => r.data),
  create: (pid: string, body: Record<string, unknown>) => api.post<DistributionRule>(p(pid, "distribution-rules/"), body).then((r) => r.data),
  update: (pid: string, id: string, body: Record<string, unknown>) => api.patch<DistributionRule>(p(pid, `distribution-rules/${id}/`), body).then((r) => r.data),
  remove: (pid: string, id: string) => api.delete(p(pid, `distribution-rules/${id}/`)),
};
export const brandingApi = {
  list: (pid: string) => api.get<BrandingAsset[]>(p(pid, "branding/")).then((r) => r.data),
  upload: (pid: string, kind: BrandingAsset["kind"], file: File) => {
    const f = new FormData();
    f.append("kind", kind);
    f.append("file", file);
    return api.post<BrandingAsset>(p(pid, "branding/"), f).then((r) => r.data);
  },
  remove: (pid: string, id: string) => api.delete(p(pid, `branding/${id}/`)),
  imageUrl: (pid: string, id: string) => p(pid, `branding/${id}/image/`),
};
