import { api } from "./client";

export interface Paged<T> { count: number; results: T[] }

export interface Project {
  id: string; project_code: string; name: string; description: string; client_company: string | null;
  start_date: string | null; end_date: string | null; status: "active" | "on_hold" | "completed" | "archived";
  settings: Record<string, unknown>; timezone: string; my_permissions: string[];
}
export interface Company {
  id: string; name: string; legal_name: string; company_code: string; company_type: string; country: string;
  email: string; phone: string; address: string; is_active: boolean;
}
export interface ProjectCompany { id: string; company: string; company_detail: Company; project_role: string; is_active: boolean }
export interface Member {
  id: string; user: { id: string; username: string; full_name: string; email: string };
  company: { id: string; name: string; company_code: string }; role: { id: string; code: string; name: string }; is_active: boolean;
}
export interface Role { id: string; project: string | null; code: string; name: string; description: string; is_system: boolean; permissions: string[] }
export interface PermissionItem { code: string; description: string }
export interface UserBrief { id: string; username: string; first_name: string; last_name: string; email: string; company_name: string | null }
export interface AuditEntry {
  id: string; project: string | null; project_code: string | null; actor_username: string | null; action: string;
  entity_type: string; entity_id: string | null; timestamp: string; ip_address: string | null;
  old_values: unknown; new_values: unknown; metadata: Record<string, unknown>;
}

async function list<T>(url: string, params: Record<string, unknown> = {}): Promise<T[]> {
  const { data } = await api.get<Paged<T> | T[]>(url, { params: { page_size: 200, ...params } });
  return Array.isArray(data) ? data : data.results;
}

export const projectsApi = {
  list: () => list<Project>("/projects/"),
  create: (body: Record<string, unknown>) => api.post<Project>("/projects/", body).then((r) => r.data),
  update: (id: string, body: Partial<Project>) => api.patch<Project>(`/projects/${id}/`, body).then((r) => r.data),
};
export const companiesApi = {
  list: (params: Record<string, unknown> = {}) => list<Company>("/companies/", params),
  create: (body: Partial<Company>) => api.post<Company>("/companies/", body).then((r) => r.data),
  update: (id: string, body: Partial<Company>) => api.patch<Company>(`/companies/${id}/`, body).then((r) => r.data),
};
export const projectCompaniesApi = {
  list: (pid: string) => list<ProjectCompany>(`/projects/${pid}/companies/`),
  add: (pid: string, body: { company: string; project_role: string }) => api.post(`/projects/${pid}/companies/`, body).then((r) => r.data),
  update: (pid: string, id: string, body: Partial<ProjectCompany>) => api.patch(`/projects/${pid}/companies/${id}/`, body).then((r) => r.data),
};
export const membersApi = {
  list: (pid: string) => list<Member>(`/projects/${pid}/members/`),
  add: (pid: string, body: { user: string; company: string; role: string }) => api.post(`/projects/${pid}/members/`, body).then((r) => r.data),
  update: (pid: string, id: string, body: { role?: string; is_active?: boolean }) => api.patch(`/projects/${pid}/members/${id}/`, body).then((r) => r.data),
  remove: (pid: string, id: string) => api.delete(`/projects/${pid}/members/${id}/`),
};
export const rolesApi = {
  list: (pid: string) => list<Role>("/roles/", { project: pid }),
  create: (body: Record<string, unknown>) => api.post<Role>("/roles/", body).then((r) => r.data),
  update: (id: string, body: Partial<Role>) => api.patch<Role>(`/roles/${id}/`, body).then((r) => r.data),
  remove: (id: string) => api.delete(`/roles/${id}/`),
};
export const permissionsApi = { list: () => list<PermissionItem>("/permissions/") };
export const usersApi = { list: (search = "") => list<UserBrief>("/users/", { search }) };
export const auditApi = {
  list: (params: Record<string, unknown>) => api.get<Paged<AuditEntry>>("/audit/", { params }).then((r) => r.data),
};

export interface UserAdmin {
  id: string; username: string; email: string; first_name: string; last_name: string; phone: string; company: string | null;
  is_active: boolean; is_staff: boolean;
}
export const usersAdminApi = {
  list: (params: Record<string, unknown> = {}) => list<UserAdmin>("/users/", params),
  create: (body: Record<string, unknown>) => api.post<UserAdmin>("/users/", body).then((r) => r.data),
  update: (id: string, body: Record<string, unknown>) => api.patch<UserAdmin>(`/users/${id}/`, body).then((r) => r.data),
};
