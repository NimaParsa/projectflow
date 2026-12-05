import { api } from "./client";
import type { Paged } from "./resources";

export interface Brief { id: string; code: string; name: string }
export interface CompanyBrief { id: string; company_code: string; name: string }
export interface StatusBrief { id: string; code: string; name: string; color: string; category: string; progress_contribution: string; is_terminal: boolean }
export interface RevisionBrief { id: string; revision_code: string; revision_sequence: number; submitted_at: string | null; closed_at: string | null }

export interface Doc {
  id: string; document_number: string; title: string; package: Brief | null; discipline: Brief | null; document_type: Brief | null;
  originator_company: CompanyBrief | null; responsible_company: CompanyBrief | null; planned_date: string | null; forecast_date: string | null;
  actual_date: string | null; document_priority: "low" | "normal" | "high" | "critical"; document_weight: string;
  current_revision: RevisionBrief | null; current_status: StatusBrief | null; lifecycle_status: "active" | "on_hold" | "cancelled" | "archived";
  is_overdue: boolean; is_incomplete: boolean; metadata: Record<string, unknown>; updated_at: string;
}
export interface Revision {
  id: string; document: string; document_number: string; revision_code: string; revision_sequence: number; revision_type: string;
  revision_date: string | null; issue_status: { id: string; code: string; name: string; color: string } | null;
  submitted_at: string | null; closed_at: string | null; is_closed: boolean; description: string; change_summary: string; created_by: string | null; created_at: string;
}
export interface AttachmentItem {
  id: string; document_revision: string; original_filename: string; mime_type: string; file_size: number; checksum: string;
  uploaded_by: string | null; uploaded_at: string; description: string; is_primary: boolean;
}
export interface HistoryRow { id: string; old_status: string | null; new_status: string; changed_by: string | null; changed_at: string; reason: string }
export interface DocHistory { revision: string; revision_id: string; history: HistoryRow[] }

export interface Discipline { id: string; code: string; name: string; is_active: boolean; sort_order: number }
export interface PackageCfg { id: string; code: string; name: string; description: string; is_active: boolean }
export interface DocType {
  id: string; code: string; name: string; discipline: string | null; default_weight: string; planned_duration_days: number | null;
  required_metadata: string[]; allowed_file_types: string[]; is_active: boolean;
}
export interface StatusCfg {
  id: string; code: string; name: string; description: string; color: string; category: string; is_terminal: boolean; is_active: boolean;
  progress_contribution: string; requires_workflow: boolean; sort_order: number; allowed_next: string[];
}
export interface NumberingRule { id: string; entity_type: string; pattern: string; sequence_scope: string[]; sequence_padding: number; reset_rule: "never" | "yearly"; is_active: boolean }
export interface EngSettings {
  numbering_scope: "project" | "package"; allow_manual_numbers: boolean; initial_status_code: string; require_attachment_on_submit: boolean;
  revision_rules: { code_scheme: "numeric" | "alpha" | "custom_list"; first_code: string; custom_list: string[]; require_previous_closed: boolean };
  attachments: { max_file_size_mb: number; allowed_extensions: string[] };
}
export interface ImportJobItem {
  id: string; status: "uploaded" | "validated" | "queued" | "running" | "completed" | "failed"; original_filename: string; sheet: string; mode: string;
  mapping: Record<string, string>; errors: { row: number | null; field: string; message: string }[];
  summary: { sheets?: string[]; headers?: string[]; preview?: string[][]; rows?: number; create?: number; update?: number; errors?: number; failed?: string;
    missing_codes?: { discipline: MissingCode[]; document_type: MissingCode[] }; create_missing?: boolean;
    codes_created?: { discipline?: number; document_type?: number } };
}
export interface MissingCode { code: string; rows: number }

const p = (pid: string, tail: string) => `/projects/${pid}/${tail}`;
export type DocParams = Record<string, string | number | boolean | undefined>;

export const docsApi = {
  list: (pid: string, params: DocParams) => api.get<Paged<Doc>>(p(pid, "documents/"), { params }).then((r) => r.data),
  get: (pid: string, id: string) => api.get<Doc>(p(pid, `documents/${id}/`)).then((r) => r.data),
  create: (pid: string, body: Record<string, unknown>) => api.post<Doc>(p(pid, "documents/"), body).then((r) => r.data),
  update: (pid: string, id: string, body: Record<string, unknown>) => api.patch<Doc>(p(pid, `documents/${id}/`), body).then((r) => r.data),
  history: (pid: string, id: string) => api.get<DocHistory[]>(p(pid, `documents/${id}/history/`)).then((r) => r.data),
};
export const revisionsApi = {
  list: (pid: string, docId: string) => api.get<Revision[]>(p(pid, `documents/${docId}/revisions/`)).then((r) => r.data),
  create: (pid: string, docId: string, body: Record<string, unknown>) => api.post<Revision>(p(pid, `documents/${docId}/revisions/`), body).then((r) => r.data),
  submit: (pid: string, id: string) => api.post<Revision>(p(pid, `revisions/${id}/submit/`)).then((r) => r.data),
  close: (pid: string, id: string) => api.post<Revision>(p(pid, `revisions/${id}/close/`)).then((r) => r.data),
  changeStatus: (pid: string, id: string, status: string, reason: string) => api.post<Revision>(p(pid, `revisions/${id}/change-status/`), { status, reason }).then((r) => r.data),
};
export const attachmentsApi = {
  list: (pid: string, revId: string) => api.get<AttachmentItem[]>(p(pid, `revisions/${revId}/attachments/`)).then((r) => r.data),
  upload: (pid: string, revId: string, file: File, isPrimary = false) => {
    const f = new FormData();
    f.append("file", file);
    if (isPrimary) f.append("is_primary", "true");
    return api.post<AttachmentItem>(p(pid, `revisions/${revId}/attachments/`), f).then((r) => r.data);
  },
  remove: (pid: string, id: string) => api.delete(p(pid, `attachments/${id}/`)),
  downloadUrl: (pid: string, id: string) => p(pid, `attachments/${id}/download/`),
};

export type ConfigResource = "disciplines" | "packages" | "document-types" | "statuses" | "numbering-rules";
export const configApi = {
  list: <T,>(pid: string, r: ConfigResource) => api.get<T[]>(p(pid, `${r}/`)).then((x) => x.data),
  create: <T,>(pid: string, r: ConfigResource, body: Record<string, unknown>) => api.post<T>(p(pid, `${r}/`), body).then((x) => x.data),
  update: <T,>(pid: string, r: ConfigResource, id: string, body: Record<string, unknown>) => api.patch<T>(p(pid, `${r}/${id}/`), body).then((x) => x.data),
  preview: (pid: string, body: Record<string, unknown>) => api.post<{ number: string }>(p(pid, "numbering-rules/preview/"), body).then((x) => x.data.number),
};
export const settingsApi = {
  get: (pid: string) => api.get<EngSettings>(p(pid, "engineering/settings/")).then((r) => r.data),
  patch: (pid: string, body: Record<string, unknown>) => api.patch<EngSettings>(p(pid, "engineering/settings/"), body).then((r) => r.data),
  seed: (pid: string) => api.post(p(pid, "engineering/seed-defaults/")).then((r) => r.data),
};
export const importsApi = {
  upload: (pid: string, file: File) => {
    const f = new FormData();
    f.append("file", file);
    return api.post<ImportJobItem>(p(pid, "imports/"), f).then((r) => r.data);
  },
  validate: (pid: string, id: string, body: { mapping: Record<string, string>; mode: string; sheet?: string; create_missing_codes?: boolean }) =>
    api.post<ImportJobItem>(p(pid, `imports/${id}/validate/`), body).then((r) => r.data),
  execute: (pid: string, id: string) => api.post<ImportJobItem>(p(pid, `imports/${id}/execute/`)).then((r) => r.data),
  get: (pid: string, id: string) => api.get<ImportJobItem>(p(pid, `imports/${id}/`)).then((r) => r.data),
  errorsUrl: (pid: string, id: string) => p(pid, `imports/${id}/errors/`),
  templateUrl: (pid: string) => p(pid, "documents/import-template/"),
  exportUrl: (pid: string) => p(pid, "documents/export/"),
};
