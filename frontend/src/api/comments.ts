import { api } from "./client";
import type { Paged } from "./resources";
import type { UserRef } from "./transmittals";

export type Resolution = "open" | "answered" | "resolved" | "closed" | "rejected";
export type CommentAction = "respond" | "resolve" | "reject" | "close" | "reopen";

export interface CommentItem {
  id: string; sheet: string; sheet_number: string; document: { id: string; document_number: string; revision_id: string; revision_code: string };
  comment_number: number; comment_text: string; comment_type: string; discipline: string | null; discipline_code: string | null; page_number: string;
  drawing_reference: string; priority: "low" | "medium" | "high" | "critical"; response_text: string; responded_by: UserRef | null; responded_at: string | null;
  resolution_status: Resolution; resolved_by: UserRef | null; resolved_at: string | null; carried_from: string | null; carried_from_label: string | null;
  created_by: UserRef | null; created_at: string; updated_at: string;
}
export interface CommentSheet {
  id: string; sheet_number: string; document: { id: string; document_number: string; title: string; revision_id: string; revision_code: string };
  reviewer_company: { id: string; company_code: string; name: string }; transmittal: { id: string; number: string } | null; review_round: number;
  status: "open" | "closed"; received_at: string; due_date: string | null; closed_at: string | null; remarks: string; created_by: UserRef | null; created_at: string;
  counts: { total: number; outstanding: number };
}
export interface CommentSheetDetail extends CommentSheet { comments: CommentItem[] }
export interface CommentEvent { id: string; action: string; old_status: string; new_status: string; text: string; actor: UserRef | null; at: string }

const p = (pid: string, tail: string) => `/projects/${pid}/${tail}`;

export const sheetsApi = {
  list: (pid: string, params: Record<string, unknown>) => api.get<Paged<CommentSheet>>(p(pid, "comment-sheets/"), { params }).then((r) => r.data),
  get: (pid: string, id: string) => api.get<CommentSheetDetail>(p(pid, `comment-sheets/${id}/`)).then((r) => r.data),
  create: (pid: string, body: Record<string, unknown>) => api.post<CommentSheetDetail>(p(pid, "comment-sheets/"), body).then((r) => r.data),
  addComment: (pid: string, id: string, body: Record<string, unknown>) => api.post<CommentItem>(p(pid, `comment-sheets/${id}/comments/`), body).then((r) => r.data),
  close: (pid: string, id: string) => api.post<CommentSheetDetail>(p(pid, `comment-sheets/${id}/close/`)).then((r) => r.data),
  reopen: (pid: string, id: string, text: string) => api.post<CommentSheetDetail>(p(pid, `comment-sheets/${id}/reopen/`), { text }).then((r) => r.data),
  carryForward: (pid: string, id: string, target: string) =>
    api.post<CommentSheetDetail>(p(pid, `comment-sheets/${id}/carry-forward/`), { target_revision: target }).then((r) => r.data),
  exportUrl: (pid: string, id: string) => p(pid, `comment-sheets/${id}/export/`),
};
export const commentsApi = {
  list: (pid: string, params: Record<string, unknown>) => api.get<Paged<CommentItem>>(p(pid, "comments/"), { params }).then((r) => r.data),
  update: (pid: string, id: string, body: Record<string, unknown>) => api.patch<CommentItem>(p(pid, `comments/${id}/`), body).then((r) => r.data),
  act: (pid: string, id: string, action: CommentAction, text = "") => api.post<CommentItem>(p(pid, `comments/${id}/${action}/`), { text }).then((r) => r.data),
  history: (pid: string, id: string) => api.get<CommentEvent[]>(p(pid, `comments/${id}/history/`)).then((r) => r.data),
  exportUrl: (pid: string) => p(pid, "comments/export/"),
};
