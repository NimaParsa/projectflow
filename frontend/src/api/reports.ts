import { api } from "./client";
import type { TQSummary } from "./tq";

export interface ProgressGroup { code: string; name: string; count: number; progress: number }
export interface Dashboard {
  generated_at: string;
  progress?: { overall: number; documents: number; by_discipline: ProgressGroup[]; by_package: ProgressGroup[]; by_document_type: ProgressGroup[]; by_company: ProgressGroup[] };
  planned_vs_actual?: { planned_to_date: number; completed: number; completed_of_planned: number; overdue: number };
  by_status?: { code: string | null; name: string | null; color: string | null; count: number }[];
  overdue_documents?: { id: string; number: string; title: string; due: string; status: string }[];
  workflow?: { open_tasks: number; overdue_tasks: number; pending_reviews: number; avg_review_days: number | null };
  transmittals?: { by_status: Record<string, number>; awaiting_response: number };
  comments?: { by_status: Record<string, number>; outstanding: number };
  tq?: TQSummary;
  procurement?: { requisitions: Record<string, number>; purchase_orders: Record<string, number>; late_orders: number; vendor_documents: Record<string, number>; vendor_documents_overdue: number };
  recent_activity?: { at: string; user: string; action: string; entity_type: string }[];
}
export interface SCurve { points: { month: string; planned: number; forecast: number; actual: number | null }[]; total_weight: number }
export interface ReportDef { key: string; title: string; title_fa: string; group: string; filters: string[]; can_export: boolean }
export interface ReportPreview { key: string; title: string; title_fa: string; headers: string[]; rows: (string | number)[][]; truncated: boolean }
export interface FinalBook {
  id: string; name: string; options: { revision_mode: string; filters: Record<string, string> }; status: "queued" | "running" | "ready" | "failed";
  file_size: number | null; checksum: string; document_count: number; file_count: number; missing_files: string[]; error: string; created_by: string | null;
  created_at: string; finished_at: string | null;
}
export interface Check { name: string; ok: boolean; level: "ok" | "warning" | "error"; detail: string }
export interface SystemStatus { version: string; checks: Check[]; outbox: Record<string, number>; last_periodic_run: string | null }

const p = (pid: string, tail: string) => `/projects/${pid}/${tail}`;

export const reportsApi = {
  dashboard: (pid: string, params: Record<string, unknown> = {}) => api.get<Dashboard>(p(pid, "dashboard/"), { params }).then((r) => r.data),
  sCurve: (pid: string, params: Record<string, unknown> = {}) => api.get<SCurve>(p(pid, "dashboard/s-curve/"), { params }).then((r) => r.data),
  catalog: (pid: string) => api.get<ReportDef[]>(p(pid, "reports/")).then((r) => r.data),
  preview: (pid: string, key: string, params: Record<string, unknown> = {}) => api.get<ReportPreview>(p(pid, `reports/${key}/`), { params }).then((r) => r.data),
  exportUrl: (pid: string, key: string) => p(pid, `reports/${key}/`),
  finalBooks: (pid: string) => api.get<FinalBook[]>(p(pid, "reports/final-books/")).then((r) => r.data),
  createFinalBook: (pid: string, body: Record<string, unknown>) => api.post<FinalBook>(p(pid, "reports/final-books/"), body).then((r) => r.data),
  finalBookUrl: (pid: string, id: string) => p(pid, `reports/final-books/${id}/download/`),
  systemStatus: () => api.get<SystemStatus>("/system/status/").then((r) => r.data),
};
