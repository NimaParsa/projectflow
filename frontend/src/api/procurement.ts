import { api } from "./client";
import type { Paged } from "./resources";

type UserRef = { id: string; username: string; full_name: string } | null;
type CompanyRef = { id: string; company_code: string; name: string } | null;

export interface PurchasePackage {
  id: string; package_number: string; title: string; package_type: string; discipline: string | null; discipline_code: string | null; status: string;
  responsible_company: string | null; responsible_company_detail: CompanyRef; responsible_user: string | null; responsible_user_detail: UserRef;
  planned_award_date: string | null; description: string; counts: Record<string, number>;
}
export interface Material {
  id: string; material_code: string; description: string; material_type: string; tag_number: string; discipline: string | null; discipline_code: string | null;
  unit: string; quantity: string; package: string | null; package_number: string | null; status: string; mto_quantity: string; requested_quantity: string;
}
export interface MTOLine {
  id: string; material: string; material_code: string; material_description: string; document_revision: string | null;
  document: { id: string; document_number: string; revision_code: string } | null; quantity: string; unit: string; source_reference: string; remarks: string;
  created_by_detail: UserRef; created_at: string;
}
export interface MRLine { id?: string; line_no?: number; material: string | null; material_code?: string | null; description: string; quantity: string; unit: string; specification: string; required_date: string | null }
export interface Requisition {
  id: string; mr_number: string; revision_code: string; title: string; discipline: string | null; discipline_code: string | null; package: string | null;
  package_number: string | null; status: string; requested_date: string; required_date: string | null; remarks: string; review_result: string;
  items: MRLine[]; item_count: number; created_by_detail: UserRef; workflow: { id: string; status: string; current_state: string; outcome: string } | null;
}
export interface Milestone { id: string; name: string; sort_order: number; planned_date: string | null; forecast_date: string | null; actual_date: string | null; responsible_user: string | null; notes: string; delay_days: number | null }
export interface PurchaseOrder {
  id: string; po_number: string; title: string; vendor: string; vendor_detail: CompanyRef; purchase_package: string | null; package_number: string | null;
  requisition: string | null; requisition_number: string | null; issue_date: string | null; delivery_date: string | null; forecast_delivery_date: string | null;
  actual_delivery_date: string | null; status: string; currency: string; responsible_user: string | null; responsible_user_detail: UserRef;
  delivery_delay_days: number | null; milestone_summary: { total: number; done: number; delayed: number };
  milestones?: Milestone[]; notes?: { id: string; text: string; follow_up_date: string | null; author: UserRef; created_at: string }[];
}
export interface VendorDoc {
  id: string; vendor: string; vendor_detail: CompanyRef; purchase_order: string | null; po_number: string | null; purchase_package: string | null; package_number: string | null;
  document_type: string | null; document_type_code: string | null; discipline: string | null; discipline_code: string | null; vendor_document_number: string;
  document_title: string; document: string | null; document_detail: { id: string; document_number: string; revision_code: string | null; status: string | null } | null;
  planned_submission_date: string | null; actual_submission_date: string | null; status: string; review_result: string; responsible_user: string | null;
  responsible_user_detail: UserRef; remarks: string; is_overdue: boolean;
}
export interface ProcurementDashboard {
  materials: { total: number; with_mto: number; covered_by_mr: number; coverage_percent: number | null };
  packages: Record<string, number>; requisitions: Record<string, number>; purchase_orders: Record<string, number>; purchase_orders_late: number;
  vendor_documents: Record<string, number>; vendor_documents_overdue: number; vendor_review_results: Record<string, number>;
  delayed_milestones: { po_id: string; po: string; vendor: string; milestone: string; planned: string; forecast: string }[];
  overdue_vendor_documents: { id: string; number: string; title: string; vendor: string; planned: string }[];
}

const base = (pid: string) => `/projects/${pid}/procurement`;

function crud<T>(path: string) {
  return {
    list: (pid: string, params: Record<string, unknown> = {}) => api.get<Paged<T>>(`${base(pid)}/${path}/`, { params: { page_size: 200, ...params } }).then((r) => r.data),
    get: (pid: string, id: string) => api.get<T>(`${base(pid)}/${path}/${id}/`).then((r) => r.data),
    create: (pid: string, body: Record<string, unknown>) => api.post<T>(`${base(pid)}/${path}/`, body).then((r) => r.data),
    update: (pid: string, id: string, body: Record<string, unknown>) => api.patch<T>(`${base(pid)}/${path}/${id}/`, body).then((r) => r.data),
    action: (pid: string, id: string, action: string, body: Record<string, unknown> = {}) => api.post<T>(`${base(pid)}/${path}/${id}/${action}/`, body).then((r) => r.data),
    exportUrl: (pid: string) => `${base(pid)}/${path}/export/`,
  };
}

export const packagesApi = crud<PurchasePackage>("packages");
export const materialsApi = {
  ...crud<Material>("materials"),
  importMto: (pid: string, file: File, dryRun: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("dry_run", dryRun ? "true" : "false");
    return api.post<{ rows: number; new_materials: number; errors: { row: number; field: string; message: string }[]; imported?: boolean }>(
      `${base(pid)}/materials/import-mto/`, fd).then((r) => r.data);
  },
};
export const mtoApi = {
  list: (pid: string, params: Record<string, unknown>) => api.get<Paged<MTOLine>>(`${base(pid)}/mto/`, { params: { page_size: 200, ...params } }).then((r) => r.data),
  create: (pid: string, body: Record<string, unknown>) => api.post<MTOLine>(`${base(pid)}/mto/`, body).then((r) => r.data),
  remove: (pid: string, id: string) => api.delete(`${base(pid)}/mto/${id}/`),
};
export const mrApi = crud<Requisition>("requisitions");
export const poApi = {
  ...crud<PurchaseOrder>("purchase-orders"),
  milestone: (pid: string, id: string, mid: string, body: Record<string, unknown> | null) =>
    (body === null ? api.delete<PurchaseOrder>(`${base(pid)}/purchase-orders/${id}/milestones/${mid}/`) : api.patch<PurchaseOrder>(`${base(pid)}/purchase-orders/${id}/milestones/${mid}/`, body)).then((r) => r.data),
};
export const vdrlApi = crud<VendorDoc>("vendor-documents");
export const procurementDashboardApi = { get: (pid: string) => api.get<ProcurementDashboard>(`${base(pid)}/dashboard/`).then((r) => r.data) };
