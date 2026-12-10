import { api } from "./client";
import type { Paged } from "./resources";

export interface Ref { id: string; username?: string; full_name?: string; code?: string; name?: string; company_code?: string }
export interface WfTask {
  id: string; project: { id: string; project_code: string };
  instance: { id: string; entity_type: string; entity_id: string; entity: string; workflow: string; status: string; link: string };
  step_id: string; step_name: string; task_type: string; visit: number; assigned_user: Ref | null; assigned_role: Ref | null; assigned_company: Ref | null;
  status: "open" | "completed" | "cancelled"; due_date: string | null; created_at: string; completed_at: string | null; completed_by: Ref | null;
  decision: string; comments: string; is_overdue: boolean; escalated_at: string | null; can_act: boolean; allowed_decisions: string[];
}
export interface WfStep { id: string; name: string; type: string; mode: string; state: "done" | "current" | "pending" }
export interface WfLog { id: string; action: string; actor: Ref | null; old_state: string; new_state: string; timestamp: string; metadata: Record<string, unknown> }
export interface WfInstance {
  id: string; workflow: { id: string; key: string; name: string; version: number }; entity_type: string; entity_id: string; entity_label: string;
  current_state: string; status: "running" | "completed" | "cancelled"; outcome: string; started_by: Ref | null; started_at: string; completed_at: string | null;
  steps: WfStep[]; tasks?: WfTask[]; history?: WfLog[];
}
export interface WfDefinition {
  id: string; key: string; name: string; description: string; entity_type: "document_revision" | "material_requisition" | "technical_query"; document_types: string[];
  document_type_codes: string[]; auto_start: boolean; version: number; definition: Record<string, unknown>; status: "draft" | "active" | "retired";
  created_at: string; updated_at: string; activated_at: string | null; running_instances: number;
}
export interface ReviewResult { code: string; name: string; name_fa: string; severity: number; positive: boolean }
export interface WfSettings { review_results: ReviewResult[]; block_manual_workflow_status: boolean }

const p = (pid: string, tail: string) => `/projects/${pid}/${tail}`;

export const workflowApi = {
  definitions: (pid: string) => api.get<WfDefinition[]>(p(pid, "workflows/")).then((r) => r.data),
  create: (pid: string, body: Partial<WfDefinition>) => api.post<WfDefinition>(p(pid, "workflows/"), body).then((r) => r.data),
  update: (pid: string, id: string, body: Partial<WfDefinition>) => api.patch<WfDefinition>(p(pid, `workflows/${id}/`), body).then((r) => r.data),
  validate: (pid: string, definition: unknown) => api.post<{ valid: boolean; errors: string[] }>(p(pid, "workflows/validate/"), { definition }).then((r) => r.data),
  act: (pid: string, id: string, action: "activate" | "deactivate" | "new-version") => api.post<WfDefinition>(p(pid, `workflows/${id}/${action}/`)).then((r) => r.data),
  seed: (pid: string) => api.post(p(pid, "workflows/seed-templates/")).then((r) => r.data),
  settings: (pid: string) => api.get<WfSettings>(p(pid, "workflow-settings/")).then((r) => r.data),
  saveSettings: (pid: string, body: Partial<WfSettings>) => api.patch<WfSettings>(p(pid, "workflow-settings/"), body).then((r) => r.data),
  instances: (pid: string, params: Record<string, unknown>) => api.get<Paged<WfInstance>>(p(pid, "workflow-instances/"), { params }).then((r) => r.data),
  instance: (pid: string, id: string) => api.get<WfInstance>(p(pid, `workflow-instances/${id}/`)).then((r) => r.data),
  start: (pid: string, body: { entity_type: string; entity_id: string; definition?: string }) => api.post<WfInstance>(p(pid, "workflow-instances/"), body).then((r) => r.data),
  cancel: (pid: string, id: string, reason: string) => api.post<WfInstance>(p(pid, `workflow-instances/${id}/cancel/`), { reason }).then((r) => r.data),
  complete: (pid: string, id: string, decision: string, comments: string) => api.post<WfTask>(p(pid, `tasks/${id}/complete/`), { decision, comments }).then((r) => r.data),
  reassign: (pid: string, id: string, body: { user?: string | null; role?: string | null; company?: string | null; reason?: string }) =>
    api.post<WfTask>(p(pid, `tasks/${id}/reassign/`), body).then((r) => r.data),
  projectTasks: (pid: string, params: Record<string, unknown>) => api.get<Paged<WfTask>>(p(pid, "tasks/"), { params }).then((r) => r.data),
  myTasks: (status?: "completed") => api.get<WfTask[]>("/tasks/my/", { params: status ? { status } : {} }).then((r) => r.data),
  myCount: () => api.get<{ open: number; overdue: number }>("/tasks/my/count/").then((r) => r.data),
  events: (pid: string, params: Record<string, unknown>) => api.get<Paged<OutboxEvent>>(p(pid, "events/"), { params }).then((r) => r.data),
  eventSummary: (pid: string) => api.get<Record<string, number>>(p(pid, "events/summary/")).then((r) => r.data),
  retryEvent: (pid: string, id: string) => api.post<OutboxEvent>(p(pid, `events/${id}/retry/`)).then((r) => r.data),
};
export interface OutboxEvent { id: string; event_type: string; aggregate_type: string; status: string; retry_count: number; last_error: string; created_at: string; processed_at: string | null }

export interface NotificationItem {
  id: string; project: string | null; project_code: string | null; notification_type: string; title: string; message: string;
  entity_type: string; entity_id: string | null; link: string; is_read: boolean; created_at: string;
}
export const notificationsApi = {
  list: (params: Record<string, unknown> = {}) => api.get<Paged<NotificationItem>>("/notifications/", { params: { page_size: 30, ...params } }).then((r) => r.data),
  unread: () => api.get<{ unread: number }>("/notifications/unread-count/").then((r) => r.data),
  read: (id: string) => api.post(`/notifications/${id}/read/`).then((r) => r.data),
  readAll: () => api.post("/notifications/read-all/").then((r) => r.data),
  prefs: () => api.get<{ email_enabled: boolean; muted_types: string[]; types: string[] }>("/notifications/preferences/").then((r) => r.data),
  savePrefs: (body: { email_enabled?: boolean; muted_types?: string[] }) => api.patch("/notifications/preferences/", body).then((r) => r.data),
};
