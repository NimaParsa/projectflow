import { DeleteOutlined, DownloadOutlined, UploadOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, DatePicker, Descriptions, Form, Input, InputNumber, Modal, Popconfirm, Select, Space, Table, Tabs, Tag, Timeline, Typography, Upload } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import DocumentWorkflowTab from "../workflow/DocumentWorkflowTab";
import { attachmentsApi, docsApi, revisionsApi, type Doc, type Revision } from "../../api/engineering";
import type { Project } from "../../api/resources";
import { useEngConfig } from "../../hooks/useEngineering";
import { hasPerm, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate, formatDateTime } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import DocumentCommentsTab from "../comments/DocumentCommentsTab";
import DocumentTransmittalsTab from "../transmittals/DocumentTransmittalsTab";

const can = (p: Project | undefined, code: string) => hasPerm(p, code);

export default function DocumentDetailPage() {
  const { t } = useTranslation();
  const { docId } = useParams();
  const project = useCurrentProject();
  const pid = project?.id;
  const { data: doc, isLoading, isError } = useQuery({ queryKey: ["document", pid, docId], queryFn: () => docsApi.get(pid as string, docId as string), enabled: !!pid && !!docId });
  if (!pid) return null;
  if (isLoading) return null;
  if (isError || !doc || !project) return <Typography.Text type="danger">{t("common.notFound")}</Typography.Text>;
  return (
    <>
      <Link to="/mdr">← {t("doc.back")}</Link>
      <Space align="center" style={{ display: "flex", margin: "8px 0 16px" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{doc.document_number}</Typography.Title>
        {doc.current_status && <Tag color={doc.current_status.color}>{doc.current_status.code}</Tag>}
        {doc.current_revision && <Tag>{t("doc.revisionFor")} {doc.current_revision.revision_code}</Tag>}
        {doc.is_overdue && <Tag color="red">{t("mdr.cols.overdue")}</Tag>}
      </Space>
      <Typography.Paragraph>{doc.title}</Typography.Paragraph>
      <Tabs3 pid={pid} project={project} doc={doc} />
    </>
  );
}

function Tabs3({ pid, project, doc }: { pid: string; project: Project; doc: Doc }) {
  const { t } = useTranslation();
  return (
    <Tabs items={[
      { key: "overview", label: t("doc.overview"), children: <OverviewTab pid={pid} project={project} doc={doc} /> },
      { key: "revisions", label: t("doc.revisions"), children: <RevisionsTab pid={pid} project={project} doc={doc} /> },
      { key: "files", label: t("doc.files"), children: <FilesTab pid={pid} project={project} doc={doc} /> },
      { key: "transmittals", label: t("doc3.transmittals"), children: <DocumentTransmittalsTab pid={pid} doc={doc} /> },
      { key: "comments", label: t("doc3.comments"), children: <DocumentCommentsTab pid={pid} project={project} doc={doc} /> },
      { key: "workflow", label: t("wf.tab"), children: <DocumentWorkflowTab pid={pid} project={project} doc={doc} /> },
      { key: "history", label: t("doc.history"), children: <HistoryTab pid={pid} doc={doc} /> },
    ]} />
  );
}

// ------------------------------------------------------------------ overview
function OverviewTab({ pid, project, doc }: { pid: string; project: Project; doc: Doc }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { lang, calendar } = usePreferences();
  const cfg = useEngConfig(pid);
  const canEdit = can(project, "document.edit");
  const [form] = Form.useForm();
  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => docsApi.update(pid, doc.id, v),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["document", pid, doc.id] }); void qc.invalidateQueries({ queryKey: ["documents", pid] }); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  const d = (v: string | null) => (v ? dayjs(v) : undefined);
  const out = (v?: Dayjs | null) => (v ? v.format("YYYY-MM-DD") : null);
  const companies = cfg.companies.filter((c) => c.is_active).map((c) => ({ value: c.company, label: `${c.company_detail.company_code} — ${c.company_detail.name}` }));
  return (
    <>
      <Descriptions size="small" column={{ xs: 1, md: 2 }} bordered style={{ marginBottom: 24 }} items={[
        { key: "d", label: t("mdr.cols.discipline"), children: doc.discipline ? `${doc.discipline.code} — ${doc.discipline.name}` : "—" },
        { key: "t", label: t("mdr.cols.document_type"), children: doc.document_type ? `${doc.document_type.code} — ${doc.document_type.name}` : "—" },
        { key: "p", label: t("mdr.cols.package"), children: doc.package ? `${doc.package.code} — ${doc.package.name}` : "—" },
        { key: "l", label: t("doc.lifecycle"), children: t(`mdr.lifecycles.${doc.lifecycle_status}`) },
        { key: "o", label: t("mdr.cols.originator"), children: doc.originator_company?.name ?? "—" },
        { key: "r", label: t("mdr.cols.responsible"), children: doc.responsible_company?.name ?? "—" },
        { key: "pl", label: t("mdr.cols.planned"), children: formatDate(doc.planned_date, calendar, lang) || "—" },
        { key: "f", label: t("mdr.cols.forecast"), children: formatDate(doc.forecast_date, calendar, lang) || "—" },
        { key: "a", label: t("mdr.cols.actual"), children: formatDate(doc.actual_date, calendar, lang) || "—" },
        { key: "w", label: t("mdr.cols.weight"), children: doc.document_weight },
      ]} />
      {canEdit && (
        <Form form={form} layout="vertical" style={{ maxWidth: 640 }} disabled={save.isPending}
          initialValues={{ title: doc.title, discipline: doc.discipline?.id, document_type: doc.document_type?.id, responsible_company: doc.responsible_company?.id, originator_company: doc.originator_company?.id, document_priority: doc.document_priority,
            lifecycle_status: doc.lifecycle_status, document_weight: Number(doc.document_weight), planned_date: d(doc.planned_date), forecast_date: d(doc.forecast_date), actual_date: d(doc.actual_date) }}
          onFinish={(v) => save.mutate({ ...v, planned_date: out(v.planned_date), forecast_date: out(v.forecast_date), actual_date: out(v.actual_date) })}>
          <Form.Item name="title" label={t("mdr.cols.title")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Space wrap align="start">
            <Form.Item name="discipline" label={t("mdr.cols.discipline")} style={{ minWidth: 240 }}>
              <Select showSearch optionFilterProp="label" options={cfg.disciplines.filter((x) => x.is_active || x.id === doc.discipline?.id).map((x) => ({ value: x.id, label: `${x.code} — ${x.name}` }))} />
            </Form.Item>
            <Form.Item name="document_type" label={t("mdr.cols.document_type")} style={{ minWidth: 240 }}>
              <Select showSearch optionFilterProp="label" options={cfg.types.filter((x) => x.is_active || x.id === doc.document_type?.id).map((x) => ({ value: x.id, label: `${x.code} — ${x.name}` }))} />
            </Form.Item>
          </Space>
          <Space wrap align="start">
            <Form.Item name="originator_company" label={t("mdr.cols.originator")} style={{ minWidth: 240 }}><Select options={companies} showSearch optionFilterProp="label" /></Form.Item>
            <Form.Item name="responsible_company" label={t("mdr.cols.responsible")} style={{ minWidth: 240 }}><Select options={companies} showSearch optionFilterProp="label" /></Form.Item>
          </Space>
          <Space wrap align="start">
            <Form.Item name="planned_date" label={t("mdr.cols.planned")}><DatePicker /></Form.Item>
            <Form.Item name="forecast_date" label={t("mdr.cols.forecast")}><DatePicker /></Form.Item>
            <Form.Item name="actual_date" label={t("mdr.cols.actual")}><DatePicker /></Form.Item>
          </Space>
          <Space wrap align="start">
            <Form.Item name="document_priority" label={t("mdr.cols.priority")} style={{ minWidth: 140 }}>
              <Select options={(["low", "normal", "high", "critical"] as const).map((p) => ({ value: p, label: t(`mdr.priorities.${p}`) }))} />
            </Form.Item>
            <Form.Item name="lifecycle_status" label={t("doc.lifecycle")} style={{ minWidth: 160 }}>
              <Select options={(["active", "on_hold", "cancelled", "archived"] as const).map((p) => ({ value: p, label: t(`mdr.lifecycles.${p}`) }))} />
            </Form.Item>
            <Form.Item name="document_weight" label={t("mdr.cols.weight")}><InputNumber min={0} step={0.5} /></Form.Item>
          </Space>
          <Button type="primary" htmlType="submit" loading={save.isPending}>{t("common.save")}</Button>
        </Form>
      )}
    </>
  );
}

// ------------------------------------------------------------------ revisions
function RevisionsTab({ pid, project, doc }: { pid: string; project: Project; doc: Doc }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { lang, calendar } = usePreferences();
  const cfg = useEngConfig(pid);
  const [creating, setCreating] = useState(false);
  const [statusFor, setStatusFor] = useState<Revision | null>(null);
  const [form] = Form.useForm();
  const [statusForm] = Form.useForm();
  const key = ["revisions", pid, doc.id];
  const revs = useQuery({ queryKey: key, queryFn: () => revisionsApi.list(pid, doc.id) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: key }); void qc.invalidateQueries({ queryKey: ["document", pid, doc.id] }); void qc.invalidateQueries({ queryKey: ["documents", pid] }); void qc.invalidateQueries({ queryKey: ["doc-history", pid, doc.id] }); void qc.invalidateQueries({ queryKey: ["wf"] }); };
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));

  const create = useMutation({ mutationFn: (v: Record<string, unknown>) => revisionsApi.create(pid, doc.id, { ...v, revision_code: (v.revision_code as string | undefined)?.trim() || undefined }), onSuccess: () => { refresh(); setCreating(false); form.resetFields(); }, onError });
  const submit = useMutation({ mutationFn: (id: string) => revisionsApi.submit(pid, id), onSuccess: refresh, onError });
  const close = useMutation({ mutationFn: (id: string) => revisionsApi.close(pid, id), onSuccess: refresh, onError });
  const change = useMutation({ mutationFn: (v: { id: string; status: string; reason: string }) => revisionsApi.changeStatus(pid, v.id, v.status, v.reason || ""), onSuccess: () => { refresh(); setStatusFor(null); statusForm.resetFields(); }, onError });

  const nextOptions = (r: Revision) => {
    const cur = cfg.statuses.find((s) => s.code === r.issue_status?.code);
    return (cur?.allowed_next ?? []).map((id) => cfg.statuses.find((s) => s.id === id)).filter((s) => s && s.is_active).map((s) => ({ value: s!.id, label: `${s!.code} — ${s!.name}` }));
  };

  return (
    <>
      {can(project, "document.revise") && doc.lifecycle_status === "active" && <Button type="primary" style={{ marginBottom: 16 }} onClick={() => setCreating(true)}>{t("doc.newRevision")}</Button>}
      <Table<Revision> rowKey="id" size="small" loading={revs.isLoading} dataSource={revs.data ?? []} pagination={false} scroll={{ x: "max-content" }}
        columns={[
          { title: t("mdr.cols.revision"), dataIndex: "revision_code" },
          { title: "#", dataIndex: "revision_sequence" },
          { title: t("mdr.cols.status"), render: (_, r) => (r.issue_status ? <Tag color={r.issue_status.color}>{r.issue_status.code}</Tag> : "") },
          { title: t("doc.submitted"), dataIndex: "submitted_at", render: (v: string | null) => formatDateTime(v, calendar, lang) },
          { title: t("doc.closed"), dataIndex: "closed_at", render: (v: string | null) => formatDateTime(v, calendar, lang) },
          { title: t("doc.changeSummary"), dataIndex: "change_summary", ellipsis: true },
          { title: "", render: (_, r) => (
            <Space wrap>
              {!r.is_closed && !r.submitted_at && can(project, "document.submit") && <Button size="small" onClick={() => submit.mutate(r.id)}>{t("doc.submit")}</Button>}
              {!r.is_closed && can(project, "document.edit") && <Button size="small" onClick={() => setStatusFor(r)}>{t("doc.changeStatus")}</Button>}
              {!r.is_closed && can(project, "document.close") && (
                <Popconfirm title={t("doc.closeConfirm")} onConfirm={() => close.mutate(r.id)}><Button size="small" danger>{t("doc.close")}</Button></Popconfirm>)}
            </Space>) },
        ]} />
      <Modal open={creating} title={t("doc.newRevision")} onCancel={() => setCreating(false)} onOk={() => form.submit()} confirmLoading={create.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" onFinish={(v) => create.mutate(v)}>
          <Form.Item name="revision_code" label={t("doc.revisionCode")}><Input /></Form.Item>
          <Form.Item name="change_summary" label={t("doc.changeSummary")}><Input.TextArea rows={3} /></Form.Item>
        </Form>
      </Modal>
      <Modal open={!!statusFor} title={t("doc.changeStatus")} onCancel={() => setStatusFor(null)} onOk={() => statusForm.submit()} confirmLoading={change.isPending} destroyOnHidden>
        <Form form={statusForm} layout="vertical" onFinish={(v) => statusFor && change.mutate({ id: statusFor.id, status: v.status, reason: v.reason })}>
          <Form.Item name="status" label={t("mdr.cols.status")} rules={[{ required: true, message: t("errors.required") }]}><Select options={statusFor ? nextOptions(statusFor) : []} /></Form.Item>
          <Form.Item name="reason" label={t("doc.reason")}><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}

// ------------------------------------------------------------------ files
function FilesTab({ pid, project, doc }: { pid: string; project: Project; doc: Doc }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { lang, calendar } = usePreferences();
  const revs = useQuery({ queryKey: ["revisions", pid, doc.id], queryFn: () => revisionsApi.list(pid, doc.id) });
  const [picked, setPicked] = useState<string | undefined>();
  const revId = picked ?? doc.current_revision?.id;
  const rev = revs.data?.find((r) => r.id === revId);
  const key = ["attachments", pid, revId];
  const files = useQuery({ queryKey: key, queryFn: () => attachmentsApi.list(pid, revId as string), enabled: !!revId });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const up = useMutation({ mutationFn: (f: File) => attachmentsApi.upload(pid, revId as string, f), onSuccess: () => void qc.invalidateQueries({ queryKey: key }), onError });
  const del = useMutation({ mutationFn: (id: string) => attachmentsApi.remove(pid, id), onSuccess: () => void qc.invalidateQueries({ queryKey: key }), onError });
  const editable = !!rev && !rev.is_closed && can(project, "document.edit");
  const size = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

  return (
    <>
      <Space style={{ marginBottom: 16 }} wrap>
        <Select value={revId} onChange={setPicked} style={{ minWidth: 200 }} aria-label={t("doc.revisionFor")}
          options={(revs.data ?? []).map((r) => ({ value: r.id, label: `${t("doc.revisionFor")} ${r.revision_code} (${r.is_closed ? t("doc.closed") : t("doc.open")})` }))} />
        {editable && (
          <Upload showUploadList={false} beforeUpload={(f) => { up.mutate(f); return false; }}>
            <Button icon={<UploadOutlined />} loading={up.isPending}>{t("doc.upload")}</Button>
          </Upload>)}
      </Space>
      <Table size="small" rowKey="id" loading={files.isLoading} dataSource={files.data ?? []} pagination={false} scroll={{ x: "max-content" }} locale={{ emptyText: t("doc.noFiles") }}
        columns={[
          { title: "File", dataIndex: "original_filename" },
          { title: "Size", dataIndex: "file_size", render: size },
          { title: "SHA-256", dataIndex: "checksum", render: (v: string) => <Typography.Text code copyable={{ text: v }}>{v.slice(0, 10)}…</Typography.Text> },
          { title: "", dataIndex: "uploaded_by" },
          { title: "", dataIndex: "uploaded_at", render: (v: string) => formatDateTime(v, calendar, lang) },
          { title: "", render: (_, a) => (
            <Space>
              <Button size="small" icon={<DownloadOutlined />} aria-label={t("doc.download")} onClick={() => void downloadFile(attachmentsApi.downloadUrl(pid, a.id), a.original_filename).catch(onError)} />
              {editable && <Popconfirm title={t("doc.deleteConfirm")} onConfirm={() => del.mutate(a.id)}><Button size="small" danger icon={<DeleteOutlined />} aria-label={t("doc.deleteFile")} /></Popconfirm>}
            </Space>) },
        ]} />
    </>
  );
}

// ------------------------------------------------------------------ history
function HistoryTab({ pid, doc }: { pid: string; doc: Doc }) {
  const { lang, calendar } = usePreferences();
  const { t } = useTranslation();
  const { data = [] } = useQuery({ queryKey: ["doc-history", pid, doc.id], queryFn: () => docsApi.history(pid, doc.id) });
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {[...data].reverse().map((r) => (
        <Card key={r.revision_id} size="small" title={`${t("doc.revisionFor")} ${r.revision}`}>
          <Timeline items={r.history.map((h) => ({
            children: `${h.old_status ?? "∅"} → ${h.new_status} · ${formatDateTime(h.changed_at, calendar, lang)} · ${h.changed_by ?? ""}${h.reason ? ` — ${h.reason}` : ""}`,
          }))} />
        </Card>
      ))}
    </Space>
  );
}
