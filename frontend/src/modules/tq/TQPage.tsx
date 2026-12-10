import { DeleteOutlined, DownloadOutlined, PlusOutlined, UploadOutlined, WarningOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Checkbox, DatePicker, Descriptions, Drawer, Empty, Form, Input, Modal, Select, Space, Table, Tag, Timeline, Typography, Upload } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";

import { configApi, docsApi, type PackageCfg } from "../../api/engineering";
import { tqApi, type TQ } from "../../api/tq";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate, formatDateTime } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import { EditModal, ExportButton, PageHeader, toForm, useCompanyOptions, useDisciplineOptions, useMemberOptions } from "../procurement/shared";
import WorkflowPanel from "../workflow/WorkflowPanel";
import { TQ_STATUS_COLOR, TQ_STATUSES } from "./shared";

const PRIORITY_COLOR: Record<string, string> = { low: "default", normal: "blue", high: "orange", critical: "red" };
const PRIORITIES = ["low", "normal", "high", "critical"];

/** Actions offered per status (the server re-checks permissions and transitions). [action, permission, needs] */
const ACTIONS: Record<string, [string, string, "none" | "reason" | "text" | "assign"][]> = {
  draft: [["submit", "tq.create", "none"], ["cancel", "tq.create", "reason"]],
  submitted: [["assign", "tq.close", "assign"], ["cancel", "tq.close", "reason"]],
  assigned: [["start_review", "tq.respond", "none"], ["respond", "tq.respond", "text"], ["assign", "tq.close", "assign"], ["cancel", "tq.close", "reason"]],
  under_review: [["respond", "tq.respond", "text"], ["assign", "tq.close", "assign"], ["add_note", "tq.respond", "text"]],
  answered: [["close", "tq.close", "none"], ["request_clarification", "tq.create", "text"]],
  clarification_required: [["respond", "tq.respond", "text"], ["assign", "tq.close", "assign"]],
  closed: [["reopen", "tq.close", "reason"]],
  cancelled: [],
};

function usePackageCfgOptions(pid: string | undefined) {
  const q = useQuery({ queryKey: ["cfg", pid, "packages"], queryFn: () => configApi.list<PackageCfg>(pid!, "packages"), enabled: !!pid });
  return (Array.isArray(q.data) ? q.data : []).filter((p) => p.is_active).map((p) => ({ value: p.id, label: `${p.code} — ${p.name}` }));
}

export default function TQPage() {
  const { t } = useTranslation();
  const project = useCurrentProject();
  const pid = project?.id;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { tqId } = useParams();
  const { calendar, lang } = usePreferences();
  const canCreate = useCan("tq.create");
  const canView = ["tq.create", "tq.respond", "tq.close", "report.view"].some((c) => project?.my_permissions.includes(c));
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>();
  const [priority, setPriority] = useState<string>();
  const [overdue, setOverdue] = useState(false);
  const [creating, setCreating] = useState(false);
  const params = { search: search || undefined, status, priority, overdue: overdue ? 1 : undefined };
  const { data, isFetching } = useQuery({ queryKey: ["tq", pid, params], queryFn: () => tqApi.list(pid!, params), enabled: !!pid && canView });
  if (!pid || !project || !canView) return <Empty description={t("common.notFound")} />;
  return (
    <>
      <PageHeader title={t("tq.register")}>
        <ExportButton url={tqApi.exportUrl(pid)} name="tq-register" params={params} />
        {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>{t("tq.new")}</Button>}
      </PageHeader>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("tq.search")} style={{ width: 260 }} onSearch={(v) => setSearch(v.trim())} />
        <Select allowClear placeholder={t("tq.status")} style={{ width: 190 }} value={status} onChange={setStatus}
          options={TQ_STATUSES.map((s) => ({ value: s, label: t(`tq.statuses.${s}`) }))} />
        <Select allowClear placeholder={t("tq.priority")} style={{ width: 140 }} value={priority} onChange={setPriority}
          options={PRIORITIES.map((s) => ({ value: s, label: t(`tq.priorities.${s}`) }))} />
        <Checkbox checked={overdue} onChange={(e) => setOverdue(e.target.checked)}>{t("tq.overdueOnly")}</Checkbox>
      </Space>
      <Table<TQ> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        columns={[
          { title: t("tq.number"), dataIndex: "tq_number", render: (v: string, r) => <a onClick={() => navigate(`/tq/${r.id}`)}>{v}</a> },
          { title: t("tq.subject"), dataIndex: "subject", ellipsis: true, width: 320 },
          { title: t("tq.discipline"), dataIndex: "discipline_code" },
          { title: t("tq.priority"), dataIndex: "priority", render: (v: string) => <Tag color={PRIORITY_COLOR[v]}>{t(`tq.priorities.${v}`)}</Tag> },
          { title: t("tq.status"), dataIndex: "status", render: (v: string) => <Tag color={TQ_STATUS_COLOR[v]}>{t(`tq.statuses.${v}`)}</Tag> },
          { title: t("tq.raisedBy"), render: (_, r) => r.raised_by_company_detail?.company_code },
          { title: t("tq.assignedTo"), render: (_, r) => r.assigned_to_user_detail?.full_name || r.assigned_to_user_detail?.username || r.assigned_to_company_detail?.company_code || "—" },
          { title: t("tq.due"), dataIndex: "response_due_date", render: (v: string | null, r) => (
            <Space size={4}>{formatDate(v, calendar, lang)}{r.is_overdue && <Tag color="red" icon={<WarningOutlined />}>{t("tq.overdue")}</Tag>}</Space>) },
          { title: t("tq.daysOpen"), dataIndex: "days_open" },
        ]} />
      <EditModal open={creating} width={860} title={t("tq.new")} onCancel={() => setCreating(false)} initial={{ priority: "normal", related_documents: [] }}
        onSubmit={async (v) => {
          const tq = await tqApi.create(pid, v);
          await qc.invalidateQueries({ queryKey: ["tq", pid] });
          navigate(`/tq/${tq.id}`);
        }}>
        <TQFields pid={pid} isNew />
      </EditModal>
      {tqId && <TQDrawer pid={pid} id={tqId} onClose={() => navigate("/tq")} />}
    </>
  );
}

function TQFields({ pid, isNew, routing = true }: { pid: string; isNew?: boolean; routing?: boolean }) {
  const { t } = useTranslation();
  const disciplines = useDisciplineOptions(pid);
  const packages = usePackageCfgOptions(pid);
  const companies = useCompanyOptions(pid);
  const project = useCurrentProject();
  const members = useMemberOptions(project);
  const { data: docs } = useQuery({ queryKey: ["documents", pid, "pick"], queryFn: () => docsApi.list(pid, { page_size: 200 }) });
  return (
    <>
      <Space wrap>
        <Form.Item name="tq_number" label={t("tq.number")}><Input style={{ width: 180 }} placeholder={isNew ? t("proc.autoNumber") : undefined} disabled={!isNew} /></Form.Item>
        <Form.Item name="subject" label={t("tq.subject")} rules={[{ required: true }]}><Input style={{ width: 520 }} /></Form.Item>
      </Space>
      <Form.Item name="description" label={t("tq.description")} rules={[{ required: true }]}><Input.TextArea rows={4} /></Form.Item>
      <Form.Item name="proposed_solution" label={t("tq.proposed")}><Input.TextArea rows={2} /></Form.Item>
      <Space wrap>
        <Form.Item name="discipline" label={t("tq.discipline")}><Select allowClear style={{ width: 200 }} options={disciplines} /></Form.Item>
        <Form.Item name="package" label={t("tq.package")}><Select allowClear style={{ width: 220 }} options={packages} /></Form.Item>
        <Form.Item name="priority" label={t("tq.priority")}><Select style={{ width: 130 }} options={PRIORITIES.map((s) => ({ value: s, label: t(`tq.priorities.${s}`) }))} /></Form.Item>
        <Form.Item name="response_due_date" label={t("tq.due")} tooltip={t("tq.dueHint")}><DatePicker /></Form.Item>
      </Space>
      {routing && (
        <Space wrap>
          <Form.Item name="raised_by_company" label={t("tq.raisedBy")} tooltip={t("tq.raisedByHint")}><Select allowClear style={{ width: 260 }} options={companies} /></Form.Item>
          <Form.Item name="assigned_to_company" label={t("tq.assignedCompany")}><Select allowClear style={{ width: 260 }} options={companies} /></Form.Item>
          <Form.Item name="assigned_to_user" label={t("tq.assignedUser")}><Select allowClear showSearch optionFilterProp="label" style={{ width: 260 }} options={members} /></Form.Item>
        </Space>
      )}
      <Form.Item name="related_documents" label={t("tq.relatedDocs")}>
        <Select mode="multiple" allowClear showSearch optionFilterProp="label"
          options={(docs?.results ?? []).map((d) => ({ value: d.id, label: `${d.document_number} — ${d.title}` }))} />
      </Form.Item>
      <Space>
        <Form.Item name="cost_impact" valuePropName="checked"><Checkbox>{t("tq.costImpact")}</Checkbox></Form.Item>
        <Form.Item name="schedule_impact" valuePropName="checked"><Checkbox>{t("tq.scheduleImpact")}</Checkbox></Form.Item>
      </Space>
    </>
  );
}

function TQDrawer({ pid, id, onClose }: { pid: string; id: string; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const project = useCurrentProject();
  const { calendar, lang } = usePreferences();
  const perms = new Set(project?.my_permissions ?? []);
  const companies = useCompanyOptions(pid);
  const members = useMemberOptions(project);
  const [editing, setEditing] = useState(false);
  const [acting, setActing] = useState<[string, string] | null>(null);
  const [form] = Form.useForm();
  const { data: tq } = useQuery({ queryKey: ["tq", pid, "one", id], queryFn: () => tqApi.get(pid, id) });
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["tq", pid] }), qc.invalidateQueries({ queryKey: ["wf"] })]);
  const run = async (action: string, body: Record<string, unknown> = {}) => {
    try { await tqApi.action(pid, id, action, body); message.success(t("common.saved")); setActing(null); form.resetFields(); await refresh(); }
    catch (e) { message.error(apiErrorText(e, t("common.error"))); }
  };
  const editable = tq && !["answered", "closed", "cancelled"].includes(tq.status);
  const actions = tq ? (ACTIONS[tq.status] ?? []).filter(([, perm]) => perms.has(perm)) : [];
  const kindColor: Record<string, string> = { response: "green", clarification_request: "orange", note: "gray" };
  return (
    <Drawer open width={1000} onClose={onClose} title={tq ? `${tq.tq_number} — ${tq.subject}` : ""}
      extra={tq && (
        <Space wrap>
          {editable && perms.has("tq.create") && <Button onClick={() => setEditing(true)}>{t("common.edit")}</Button>}
          {actions.map(([a, , needs]) => (
            <Button key={a} danger={a === "cancel"} type={["submit", "respond", "close"].includes(a) ? "primary" : "default"}
              onClick={() => (needs === "none" ? void run(a) : setActing([a, needs]))}>{t(`tq.actions.${a}`)}</Button>
          ))}
        </Space>
      )}>
      {tq && (
        <>
          <Descriptions size="small" bordered column={{ xs: 1, md: 3 }} items={[
            { key: "s", label: t("tq.status"), children: <Space><Tag color={TQ_STATUS_COLOR[tq.status]}>{t(`tq.statuses.${tq.status}`)}</Tag>{tq.is_overdue && <Tag color="red">{t("tq.overdue")}</Tag>}</Space> },
            { key: "p", label: t("tq.priority"), children: <Tag color={PRIORITY_COLOR[tq.priority]}>{t(`tq.priorities.${tq.priority}`)}</Tag> },
            { key: "d", label: t("tq.due"), children: formatDate(tq.response_due_date, calendar, lang) || "—" },
            { key: "r", label: t("tq.raisedBy"), children: tq.raised_by_company_detail?.name },
            { key: "a", label: t("tq.assignedTo"), children: [tq.assigned_to_company_detail?.name, tq.assigned_to_user_detail?.full_name || tq.assigned_to_user_detail?.username].filter(Boolean).join(" / ") || "—" },
            { key: "dc", label: t("tq.discipline"), children: tq.discipline_code ?? "—" },
            { key: "rd", label: t("tq.raisedDate"), children: formatDate(tq.raised_date, calendar, lang) },
            { key: "ad", label: t("tq.answeredDate"), children: formatDate(tq.answered_date, calendar, lang) || "—" },
            { key: "cd", label: t("tq.closedDate"), children: formatDate(tq.closed_date, calendar, lang) || "—" },
            { key: "im", label: t("tq.impact"), children: [tq.cost_impact && t("tq.costImpact"), tq.schedule_impact && t("tq.scheduleImpact")].filter(Boolean).join("، ") || "—", span: 3 },
            { key: "ds", label: t("tq.description"), children: <Typography.Paragraph style={{ whiteSpace: "pre-wrap", margin: 0 }}>{tq.description}</Typography.Paragraph>, span: 3 },
            ...(tq.proposed_solution ? [{ key: "ps", label: t("tq.proposed"), children: <Typography.Paragraph style={{ whiteSpace: "pre-wrap", margin: 0 }}>{tq.proposed_solution}</Typography.Paragraph>, span: 3 }] : []),
          ]} />
          <Card size="small" title={t("tq.history")} style={{ marginTop: 16 }}>
            {tq.responses?.length ? (
              <Timeline items={tq.responses.map((r) => ({
                color: kindColor[r.kind],
                children: (
                  <>
                    <Space wrap><Tag color={kindColor[r.kind]}>{t(`tq.kinds.${r.kind}`)}</Tag>{r.is_official && <Tag color="gold">{t("tq.official")}</Tag>}
                      <Typography.Text type="secondary">#{r.response_number} · {r.responded_by_detail?.full_name || r.responded_by_detail?.username} ({r.responded_by_company_detail?.company_code}) · {formatDateTime(r.response_date, calendar, lang)}</Typography.Text></Space>
                    <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginTop: 4, marginBottom: 0 }}>{r.response_text}</Typography.Paragraph>
                  </>
                ),
              }))} />
            ) : <Typography.Text type="secondary">{t("tq.noResponses")}</Typography.Text>}
          </Card>
          <Card size="small" title={t("tq.relatedDocs")} style={{ marginTop: 16 }}>
            <Table size="small" rowKey="id" pagination={false} dataSource={tq.related_documents_detail ?? []} locale={{ emptyText: t("common.empty") }}
              columns={[{ title: t("mdr.cols.document_number"), dataIndex: "document_number", render: (v: string, r) => <Link to={`/mdr/${r.id}`}>{v}</Link> },
                { title: t("mdr.cols.title"), dataIndex: "title" }, { title: t("mdr.cols.revision"), dataIndex: "revision_code" }, { title: t("mdr.cols.status"), dataIndex: "status" }]} />
          </Card>
          <Card size="small" title={t("tq.files")} style={{ marginTop: 16 }}
            extra={!["closed", "cancelled"].includes(tq.status) && (
              <Upload showUploadList={false} customRequest={async ({ file, onSuccess, onError }) => {
                try { await tqApi.upload(pid, id, file as File); onSuccess?.({}); message.success(t("common.saved")); await refresh(); }
                catch (e) { onError?.(e as Error); message.error(apiErrorText(e, t("common.error"))); }
              }}><Button size="small" icon={<UploadOutlined />}>{t("tq.upload")}</Button></Upload>)}>
            <Table size="small" rowKey="id" pagination={false} dataSource={tq.attachments ?? []} locale={{ emptyText: t("common.empty") }}
              columns={[{ title: t("tq.fileName"), dataIndex: "original_filename" },
                { title: t("tq.size"), dataIndex: "file_size", render: (v: number) => `${(v / 1024).toFixed(0)} KB` },
                { title: t("tq.uploadedBy"), render: (_, a) => a.uploaded_by?.full_name || a.uploaded_by?.username },
                { title: "", render: (_, a) => (
                  <Space>
                    <Button size="small" icon={<DownloadOutlined />} onClick={() => void downloadFile(tqApi.fileUrl(pid, id, a.id), a.original_filename)} />
                    {!["closed", "cancelled"].includes(tq.status) && <Button size="small" danger icon={<DeleteOutlined />} onClick={async () => {
                      try { await tqApi.removeFile(pid, id, a.id); await refresh(); } catch (e) { message.error(apiErrorText(e, t("common.error"))); }
                    }} />}
                  </Space>) }]} />
          </Card>
          {project && tq.workflow && <div style={{ marginTop: 16 }}><WorkflowPanel project={project} entityType="technical_query" entityId={tq.id} canStart={false} /></div>}
          <EditModal open={editing} width={860} title={t("common.edit")} onCancel={() => setEditing(false)}
            initial={toForm(tq, ["response_due_date"])}
            onSubmit={async (v) => { await tqApi.update(pid, id, { ...v, tq_number: undefined }); await refresh(); }}>
            <TQFields pid={pid} routing={tq.status === "draft"} />
          </EditModal>
          <Modal open={acting !== null} title={acting ? t(`tq.actions.${acting[0]}`) : ""} onCancel={() => setActing(null)} destroyOnHidden
            onOk={() => form.validateFields().then((v: Record<string, unknown>) => {
              const body: Record<string, unknown> = { ...v };
              const due = v.response_due_date as { format?: (f: string) => string } | undefined;
              if (due?.format) body.response_due_date = due.format("YYYY-MM-DD");
              return run(acting![0], body);
            })}>
            <Form form={form} layout="vertical" preserve={false}>
              {acting?.[1] === "reason" && <Form.Item name="reason" label={t("wf.reason")} rules={[{ required: acting[0] !== "submit" }]}><Input.TextArea rows={3} /></Form.Item>}
              {acting?.[1] === "text" && <Form.Item name="text" label={t(acting[0] === "respond" ? "tq.answer" : "tq.text")} rules={[{ required: true }]}><Input.TextArea rows={6} /></Form.Item>}
              {acting?.[1] === "assign" && (
                <>
                  <Form.Item name="assigned_to_company" label={t("tq.assignedCompany")}><Select allowClear options={companies} /></Form.Item>
                  <Form.Item name="assigned_to_user" label={t("tq.assignedUser")}><Select allowClear showSearch optionFilterProp="label" options={members} /></Form.Item>
                </>
              )}
              {(acting?.[1] === "assign" || acting?.[0] === "request_clarification") && <Form.Item name="response_due_date" label={t("tq.due")} tooltip={t("tq.dueHint")}><DatePicker /></Form.Item>}
            </Form>
          </Modal>
        </>
      )}
    </Drawer>
  );
}
