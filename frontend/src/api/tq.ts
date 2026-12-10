import { api } from "./client";
import type { Paged } from "./resources";

type UserRef = { id: string; username: string; full_name: string } | null;
type CompanyRef = { id: string; company_code: string; name: string } | null;

export interface TQResponseItem {
  id: string; response_number: number; kind: "response" | "clarification_request" | "note"; response_text: string;
  responded_by_detail: UserRef; responded_by_company_detail: CompanyRef; response_date: string; is_official: boolean;
}
export interface TQ {
  id: string; tq_number: string; subject: string; description: string; proposed_solution: string; discipline: string | null; discipline_code: string | null;
  package: string | null; package_code: string | null; purchase_package: string | null; purchase_package_number: string | null;
  raised_by_company: string; raised_by_company_detail: CompanyRef; assigned_to_company: string | null; assigned_to_company_detail: CompanyRef;
  assigned_to_user: string | null; assigned_to_user_detail: UserRef; priority: string; status: string; cost_impact: boolean; schedule_impact: boolean;
  raised_date: string; submitted_at: string | null; response_due_date: string | null; answered_date: string | null; closed_date: string | null;
  review_result: string; related_documents: string[]; is_overdue: boolean; days_open: number | null; created_by_detail: UserRef; created_at: string;
  responses?: TQResponseItem[];
  related_documents_detail?: { id: string; document_number: string; title: string; revision_code: string | null; status: string | null }[];
  attachments?: { id: string; original_filename: string; file_size: number; uploaded_by: UserRef; uploaded_at: string; description: string }[];
  workflow?: { id: string; status: string; current_state: string; outcome: string } | null;
}
export interface TQSummary {
  total: number; open: number; overdue: number; by_status: Record<string, number>; by_priority: Record<string, number>; by_discipline: Record<string, number>;
  avg_response_days: number | null; overdue_list: { id: string; number: string; subject: string; due: string; assigned_to: string }[];
}

const base = (pid: string) => `/projects/${pid}/tqs`;

export const tqApi = {
  list: (pid: string, params: Record<string, unknown> = {}) => api.get<Paged<TQ>>(`${base(pid)}/`, { params: { page_size: 200, ...params } }).then((r) => r.data),
  get: (pid: string, id: string) => api.get<TQ>(`${base(pid)}/${id}/`).then((r) => r.data),
  create: (pid: string, body: Record<string, unknown>) => api.post<TQ>(`${base(pid)}/`, body).then((r) => r.data),
  update: (pid: string, id: string, body: Record<string, unknown>) => api.patch<TQ>(`${base(pid)}/${id}/`, body).then((r) => r.data),
  action: (pid: string, id: string, action: string, body: Record<string, unknown> = {}) => api.post<TQ>(`${base(pid)}/${id}/${action.replace(/_/g, "-")}/`, body).then((r) => r.data),
  upload: (pid: string, id: string, file: File) => { const fd = new FormData(); fd.append("file", file); return api.post<TQ>(`${base(pid)}/${id}/attachments/`, fd).then((r) => r.data); },
  removeFile: (pid: string, id: string, aid: string) => api.delete<TQ>(`${base(pid)}/${id}/attachments/${aid}/`).then((r) => r.data),
  fileUrl: (pid: string, id: string, aid: string) => `${base(pid)}/${id}/attachments/${aid}/`,
  exportUrl: (pid: string) => `${base(pid)}/export/`,
  dashboard: (pid: string) => api.get<TQSummary>(`${base(pid)}/dashboard/`).then((r) => r.data),
};
