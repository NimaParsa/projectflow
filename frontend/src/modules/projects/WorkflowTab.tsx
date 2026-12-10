import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Collapse, Form, Input, InputNumber, Modal, Select, Space, Switch, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { Project } from "../../api/resources";
import { workflowApi, type OutboxEvent, type ReviewResult, type WfDefinition } from "../../api/workflow";
import { useEngConfig } from "../../hooks/useEngineering";
import { hasPerm } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDateTime } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";

const STATUS_COLOR = { draft: "default", active: "green", retired: "default" } as const;

export default function WorkflowTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  const pid = project.id;
  const canConfigure = hasPerm(project, "workflow.configure");
  return (
    <>
      <Definitions pid={pid} canConfigure={canConfigure} />
      <ResultsCard pid={pid} canConfigure={canConfigure} />
      {hasPerm(project, "project.manage") && <Collapse style={{ marginTop: 16 }} items={[{ key: "ev", label: t("wf.events"), children: <EventsTable pid={pid} /> }]} />}
    </>
  );
}

function Definitions({ pid, canConfigure }: { pid: string; canConfigure: boolean }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const cfg = useEngConfig(pid);
  const [editing, setEditing] = useState<WfDefinition | "new" | null>(null);
  const [errors, setErrors] = useState<string[] | null>(null);
  const [form] = Form.useForm();
  const key = ["wf-defs", pid];
  const defs = useQuery({ queryKey: key, queryFn: () => workflowApi.definitions(pid) });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const refresh = () => void qc.invalidateQueries({ queryKey: key });
  const act = useMutation({ mutationFn: (v: { id: string; action: "activate" | "deactivate" | "new-version" }) => workflowApi.act(pid, v.id, v.action),
    onSuccess: (d, v) => { refresh(); message.success(t("common.saved")); if (v.action === "new-version") open(d); }, onError });
  const seed = useMutation({ mutationFn: () => workflowApi.seed(pid), onSuccess: refresh, onError });
  const parse = (text: string): unknown => { try { return JSON.parse(text); } catch { return undefined; } };
  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => {
      const body = { ...v, definition: parse(v.definition as string) } as Partial<WfDefinition>;
      return editing === "new" ? workflowApi.create(pid, body) : workflowApi.update(pid, (editing as WfDefinition).id, body);
    },
    onSuccess: () => { refresh(); setEditing(null); message.success(t("common.saved")); }, onError,
  });
  const validate = async () => {
    const def = parse(form.getFieldValue("definition") as string);
    if (def === undefined) { setErrors(["JSON syntax error"]); return; }
    try { const r = await workflowApi.validate(pid, def); setErrors(r.valid ? [] : r.errors); } catch (e) { onError(e); }
  };
  function open(d: WfDefinition | "new") {
    setEditing(d); setErrors(null); form.resetFields();
    form.setFieldsValue(d === "new"
      ? { entity_type: "document_revision", auto_start: true, document_types: [], definition: JSON.stringify({ initial_step: "review", steps: [{ id: "review", name: "Review", type: "review", assignees: [{ role: "reviewer" }], mode: "any", due_days: 5, transitions: [{ on: "*", to: "@end" }] }] }, null, 2) }
      : { ...d, definition: JSON.stringify(d.definition, null, 2) });
  }
  const readOnly = editing !== null && editing !== "new" && editing.status !== "draft";

  return (
    <Card title={t("wf.defs")} size="small" style={{ marginBottom: 16 }}
      extra={canConfigure && <Space><Button onClick={() => seed.mutate()}>{t("wf.seed")}</Button><Button type="primary" icon={<PlusOutlined />} onClick={() => open("new")}>{t("wf.newDef")}</Button></Space>}>
      <Table<WfDefinition> rowKey="id" size="small" loading={defs.isLoading} dataSource={defs.data ?? []} pagination={false} scroll={{ x: "max-content" }}
        columns={[
          { title: t("wf.name"), render: (_, d) => <><b>{d.name}</b> <Typography.Text type="secondary">({d.key})</Typography.Text></> },
          { title: t("wf.version"), dataIndex: "version" },
          { title: t("wf.entityType"), render: (_, d) => t(`wf.entityTypes.${d.entity_type}`) },
          { title: t("wf.docTypes"), render: (_, d) => d.document_type_codes.join(", ") || "*" },
          { title: t("wf.autoStart"), render: (_, d) => d.auto_start ? t("common.yes") : t("common.no") },
          { title: t("proc.status"), render: (_, d) => <Space><Tag color={STATUS_COLOR[d.status]}>{t(`wf.defStatus.${d.status}`)}</Tag>{d.running_instances > 0 && <Tag color="blue">{d.running_instances} {t("wf.running")}</Tag>}</Space> },
          { title: "", render: (_, d) => <Space>
            <Button size="small" onClick={() => open(d)}>{d.status === "draft" && canConfigure ? t("wf.edit") : t("common.view")}</Button>
            {canConfigure && d.status !== "active" && <Button size="small" type="primary" onClick={() => act.mutate({ id: d.id, action: "activate" })}>{t("wf.activate")}</Button>}
            {canConfigure && d.status === "active" && <Button size="small" onClick={() => act.mutate({ id: d.id, action: "deactivate" })}>{t("wf.deactivate")}</Button>}
            {canConfigure && d.status !== "draft" && !(defs.data ?? []).some((x) => x.key === d.key && x.status === "draft") &&
              <Button size="small" onClick={() => act.mutate({ id: d.id, action: "new-version" })}>{t("wf.newVersion")}</Button>}
          </Space> },
        ]} />
      <Modal open={editing !== null} width={860} title={editing === "new" ? t("wf.newDef") : (editing ? `${editing.name} v${editing.version}` : "")} onCancel={() => setEditing(null)}
        onOk={() => form.submit()} okButtonProps={{ disabled: readOnly || !canConfigure }} confirmLoading={save.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" disabled={readOnly || !canConfigure} onFinish={(v) => save.mutate(v)}>
          <Space wrap align="start">
            <Form.Item name="key" label={t("wf.key")} rules={[{ required: true, pattern: /^[-a-z0-9_]+$/, message: "a-z 0-9 _ -" }]}><Input disabled={editing !== "new"} style={{ width: 200 }} /></Form.Item>
            <Form.Item name="name" label={t("wf.name")} rules={[{ required: true, message: t("errors.required") }]}><Input style={{ width: 260 }} /></Form.Item>
            <Form.Item name="entity_type" label={t("wf.entityType")}>
              <Select style={{ width: 200 }} options={["document_revision", "material_requisition", "technical_query"].map((x) => ({ value: x, label: t(`wf.entityTypes.${x}`) }))} />
            </Form.Item>
            <Form.Item name="auto_start" label={t("wf.autoStart")} valuePropName="checked"><Switch /></Form.Item>
          </Space>
          <Form.Item name="document_types" label={t("wf.docTypes")}>
            <Select mode="multiple" allowClear optionFilterProp="label" options={cfg.types.map((x) => ({ value: x.id, label: `${x.code} — ${x.name}` }))} />
          </Form.Item>
          <Collapse size="small" style={{ marginBottom: 12 }} items={[{ key: "h", label: t("wf.helpTitle"), children: <Typography.Paragraph style={{ whiteSpace: "pre-wrap", direction: "ltr" }}>{t("wf.help")}</Typography.Paragraph> }]} />
          <Form.Item name="definition" label={t("wf.definitionJson")} rules={[{ required: true, message: t("errors.required") }]}>
            <Input.TextArea rows={16} style={{ fontFamily: "monospace", direction: "ltr" }} spellCheck={false} />
          </Form.Item>
        </Form>
        <Space direction="vertical" style={{ width: "100%" }}>
          <Button onClick={() => void validate()}>{t("wf.validate")}</Button>
          {errors && (errors.length === 0 ? <Alert type="success" message={t("wf.valid")} /> : <Alert type="error" message={<ul style={{ margin: 0, direction: "ltr" }}>{errors.map((e) => <li key={e}>{e}</li>)}</ul>} />)}
        </Space>
      </Modal>
    </Card>
  );
}

function ResultsCard({ pid, canConfigure }: { pid: string; canConfigure: boolean }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const settings = useQuery({ queryKey: ["wf-settings", pid], queryFn: () => workflowApi.settings(pid) });
  const [rows, setRows] = useState<ReviewResult[] | null>(null);
  const data = rows ?? settings.data?.review_results ?? [];
  const save = useMutation({ mutationFn: (body: Parameters<typeof workflowApi.saveSettings>[1]) => workflowApi.saveSettings(pid, body),
    onSuccess: () => { setRows(null); void qc.invalidateQueries({ queryKey: ["wf-settings", pid] }); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))) });
  const edit = (i: number, patch: Partial<ReviewResult>) => setRows(data.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <Card size="small" title={t("wf.settings")} extra={canConfigure && rows && <Button type="primary" onClick={() => save.mutate({ review_results: rows })}>{t("common.save")}</Button>}>
      <Table<ReviewResult> rowKey="code" size="small" pagination={false} dataSource={data}
        columns={[
          { title: t("proc.code"), dataIndex: "code" },
          { title: t("wf.name"), render: (_, r, i) => <Input size="small" disabled={!canConfigure} value={r.name} onChange={(e) => edit(i, { name: e.target.value })} /> },
          { title: t("wf.nameFa"), render: (_, r, i) => <Input size="small" disabled={!canConfigure} value={r.name_fa} onChange={(e) => edit(i, { name_fa: e.target.value })} /> },
          { title: t("wf.severity"), render: (_, r, i) => <InputNumber size="small" min={0} max={9} disabled={!canConfigure} value={r.severity} onChange={(v) => edit(i, { severity: Number(v ?? 0) })} /> },
          { title: t("wf.positive"), render: (_, r, i) => <Switch size="small" disabled={!canConfigure} checked={r.positive} onChange={(v) => edit(i, { positive: v })} /> },
        ]} />
      {settings.data && <Space style={{ marginTop: 12 }}><Switch disabled={!canConfigure} checked={settings.data.block_manual_workflow_status}
        onChange={(v) => save.mutate({ block_manual_workflow_status: v })} />{t("wf.blockManual")}</Space>}
    </Card>
  );
}

function EventsTable({ pid }: { pid: string }) {
  const { t } = useTranslation();
  const { calendar, lang } = usePreferences();
  const qc = useQueryClient();
  const [status, setStatus] = useState<string | undefined>("failed");
  const summary = useQuery({ queryKey: ["events-summary", pid], queryFn: () => workflowApi.eventSummary(pid) });
  const events = useQuery({ queryKey: ["events", pid, status], queryFn: () => workflowApi.events(pid, status ? { status } : {}) });
  const retry = useMutation({ mutationFn: (id: string) => workflowApi.retryEvent(pid, id), onSuccess: () => { void qc.invalidateQueries({ queryKey: ["events", pid] }); void qc.invalidateQueries({ queryKey: ["events-summary", pid] }); } });
  return (
    <>
      <Space style={{ marginBottom: 8 }} wrap>
        <Select allowClear style={{ width: 180 }} value={status} onChange={setStatus}
          options={["pending", "processed", "failed", "dead"].map((s) => ({ value: s, label: `${t(`wf.eventStatus.${s}`)} (${summary.data?.[s] ?? 0})` }))} />
      </Space>
      <Table<OutboxEvent> rowKey="id" size="small" dataSource={events.data?.results ?? []} pagination={false} scroll={{ x: "max-content" }}
        columns={[
          { title: "Event", dataIndex: "event_type" },
          { title: t("proc.status"), render: (_, e) => <Tag color={e.status === "dead" ? "red" : e.status === "failed" ? "orange" : "default"}>{t(`wf.eventStatus.${e.status}`)}</Tag> },
          { title: "#", dataIndex: "retry_count" },
          { title: t("audit.time"), render: (_, e) => formatDateTime(e.created_at, calendar, lang) },
          { title: "Error", dataIndex: "last_error", ellipsis: true, width: 320 },
          { title: "", render: (_, e) => ["failed", "dead"].includes(e.status) && <Button size="small" onClick={() => retry.mutate(e.id)}>{t("wf.retry")}</Button> },
        ]} />
    </>
  );
}
