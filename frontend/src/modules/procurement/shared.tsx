import { DownloadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Form, Modal, Select, Space, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { configApi, docsApi, type Discipline } from "../../api/engineering";
import { packagesApi } from "../../api/procurement";
import { membersApi, projectCompaniesApi, type Project } from "../../api/resources";
import { useCan } from "../../hooks/useProjects";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";

/** Form values -> API body: Dayjs -> "YYYY-MM-DD", undefined -> null for optional fields. */
export function toBody(v: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, val] of Object.entries(v)) out[k] = dayjs.isDayjs(val) ? (val as Dayjs).format("YYYY-MM-DD") : val === undefined ? null : val;
  return out;
}
/** API object -> form values (date strings -> Dayjs). */
export function toForm<T extends object>(o: T, dateFields: string[]): Record<string, unknown> {
  const out: Record<string, unknown> = { ...(o as Record<string, unknown>) };
  for (const f of dateFields) out[f] = out[f] ? dayjs(out[f] as string) : null;
  return out;
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 16 }} wrap>
      <Typography.Title level={3} style={{ margin: 0 }}>{title}</Typography.Title>
      <Space wrap>{children}</Space>
    </Space>
  );
}

export function ExportButton({ url, name, params }: { url: string; name: string; params?: Record<string, unknown> }) {
  const { t } = useTranslation();
  const can = useCan("report.export");
  return can ? <Button icon={<DownloadOutlined />} onClick={() => void downloadFile(url, `${name}.xlsx`, params)}>{t("proc.export")}</Button> : null;
}

export function useMemberOptions(project: Project | undefined) {
  const q = useQuery({ queryKey: ["members", project?.id], queryFn: () => membersApi.list(project!.id), enabled: !!project });
  const seen = new Set<string>();
  return (q.data ?? []).filter((m) => m.is_active && !seen.has(m.user.id) && seen.add(m.user.id))
    .map((m) => ({ value: m.user.id, label: `${m.user.full_name || m.user.username} (${m.company.name})` }));
}

/** Searchable select of MDR documents; value = the document's current revision id. */
export function RevisionSelect({ pid, value, onChange }: { pid: string; value?: string | null; onChange?: (v: string | null) => void }) {
  const { data } = useQuery({ queryKey: ["documents", pid, "pick"], queryFn: () => docsApi.list(pid, { page_size: 200 }) });
  return (
    <Select allowClear showSearch optionFilterProp="label" value={value ?? undefined} onChange={(v) => onChange?.(v ?? null)}
      options={(data?.results ?? []).filter((d) => d.current_revision).map((d) => ({ value: d.current_revision!.id, label: `${d.document_number} Rev ${d.current_revision!.revision_code} — ${d.title}` }))} />
  );
}

export const statusColor: Record<string, string> = {
  draft: "default", under_review: "processing", approved: "green", returned: "orange", issued: "blue", cancelled: "default", planning: "default", rfq: "blue",
  bid_evaluation: "purple", awarded: "green", closed: "default", in_progress: "processing", shipped: "cyan", delivered: "green", planned: "default", submitted: "blue",
  reviewed: "green", void: "default", active: "green", on_hold: "orange", obsolete: "default",
};

export function useDisciplineOptions(pid: string | undefined) {
  const q = useQuery({ queryKey: ["cfg", pid, "disciplines"], queryFn: () => configApi.list<Discipline>(pid!, "disciplines"), enabled: !!pid });
  return (Array.isArray(q.data) ? q.data : []).filter((d) => d.is_active).map((d) => ({ value: d.id, label: `${d.code} — ${d.name}` }));
}
export function usePackageOptions(pid: string | undefined) {
  const q = useQuery({ queryKey: ["proc-packages", pid], queryFn: () => packagesApi.list(pid!), enabled: !!pid });
  return (q.data?.results ?? []).map((p) => ({ value: p.id, label: `${p.package_number} — ${p.title}` }));
}
export function useCompanyOptions(pid: string | undefined) {
  const q = useQuery({ queryKey: ["project-companies", pid], queryFn: () => projectCompaniesApi.list(pid!), enabled: !!pid });
  return (q.data ?? []).filter((c) => c.is_active).map((c) => ({ value: c.company, label: `${c.company_detail.company_code} — ${c.company_detail.name}` }));
}

/** Small "edit/create in a modal" helper used by every procurement register. */
export function EditModal({ open, title, initial, onCancel, onSubmit, children, width = 640 }: {
  open: boolean; title: string; initial?: Record<string, unknown>; onCancel: () => void; onSubmit: (v: Record<string, unknown>) => Promise<unknown>; children: ReactNode; width?: number;
}) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} title={title} width={width} destroyOnHidden onCancel={onCancel} okText={t("common.save")} confirmLoading={busy}
      onOk={() => form.validateFields().then(async (v) => {
        setBusy(true);
        try { await onSubmit(toBody(v)); message.success(t("common.saved")); onCancel(); } catch (e) { message.error(apiErrorText(e, t("common.error"))); } finally { setBusy(false); }
      })}>
      <Form form={form} layout="vertical" preserve={false} initialValues={initial}>{children}</Form>
    </Modal>
  );
}
