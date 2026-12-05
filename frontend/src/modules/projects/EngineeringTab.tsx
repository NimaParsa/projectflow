import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, InputNumber, Modal, Select, Space, Switch, Table, Tabs, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { configApi, settingsApi, type ConfigResource, type Discipline, type DocType, type EngSettings, type NumberingRule, type PackageCfg, type StatusCfg } from "../../api/engineering";
import type { Project } from "../../api/resources";
import { useEngConfig } from "../../hooks/useEngineering";
import { hasPerm } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";

const required = (msg: string) => [{ required: true, message: msg }];
const TOKENS = ["PROJECT", "PACKAGE", "DISCIPLINE", "DOCUMENT_TYPE", "COMPANY", "YEAR"];
const CATEGORIES = ["draft", "submitted", "under_review", "approved", "rejected", "released", "closed"];

interface SectionProps<T extends { id: string }> {
  pid: string; resource: ConfigResource; canManage: boolean; columns: ColumnsType<T>; addLabel: string;
  fields: (editing: T | null) => ReactNode; initial?: Record<string, unknown>; toBody?: (v: Record<string, unknown>) => Record<string, unknown>;
}

function ConfigSection<T extends { id: string }>({ pid, resource, canManage, columns, addLabel, fields, initial, toBody }: SectionProps<T>) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [editing, setEditing] = useState<T | "new" | null>(null);
  const [form] = Form.useForm();
  const key = ["cfg", pid, resource];
  const { data = [], isLoading } = useQuery({ queryKey: key, queryFn: () => configApi.list<T>(pid, resource) });
  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => {
      const body = toBody ? toBody(v) : v;
      return editing === "new" || editing === null ? configApi.create<T>(pid, resource, body) : configApi.update<T>(pid, resource, editing.id, body);
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: key }); setEditing(null); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  const open = (row: T | "new") => { setEditing(row); form.resetFields(); form.setFieldsValue(row === "new" ? { is_active: true, ...initial } : row); };

  return (
    <>
      {canManage && <Button type="primary" icon={<PlusOutlined />} style={{ marginBottom: 12 }} onClick={() => open("new")}>{addLabel}</Button>}
      <Table<T> rowKey="id" size="small" loading={isLoading} dataSource={data} pagination={false} scroll={{ x: "max-content" }}
        columns={[...columns, ...(canManage ? [{ title: "", render: (_: unknown, r: T) => <Button size="small" onClick={() => open(r)}>{t("common.edit")}</Button> }] : [])]} />
      <Modal open={editing !== null} destroyOnHidden title={editing === "new" ? addLabel : t("common.edit")} onCancel={() => setEditing(null)} onOk={() => form.submit()} confirmLoading={save.isPending} width={620}>
        <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)}>{fields(editing === "new" ? null : editing)}</Form>
      </Modal>
    </>
  );
}

const active = (t: (k: string) => string) => ({ title: t("common.active"), dataIndex: "is_active", render: (v: boolean) => <Tag color={v ? "green" : "default"}>{v ? t("common.yes") : t("common.no")}</Tag> });

export default function EngineeringTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  const pid = project.id;
  const canManage = hasPerm(project, "project.manage");
  const cfg = useEngConfig(pid);
  const codeField = (editing: { id: string } | null) => (
    <Form.Item name="code" label="Code" rules={required(t("errors.required"))}><Input disabled={editing !== null} /></Form.Item>
  );
  const activeField = <Form.Item name="is_active" label={t("common.active")} valuePropName="checked"><Switch /></Form.Item>;

  return (
    <Tabs size="small" items={[
      { key: "disciplines", label: t("eng.disciplines"), children: (
        <ConfigSection<Discipline> pid={pid} resource="disciplines" canManage={canManage} addLabel={t("eng.add")}
          columns={[{ title: "Code", dataIndex: "code" }, { title: t("company.name"), dataIndex: "name" }, { title: t("eng.sortOrder"), dataIndex: "sort_order" }, active(t)]}
          initial={{ sort_order: 0 }}
          fields={(e) => (<>{codeField(e)}<Form.Item name="name" label={t("company.name")} rules={required(t("errors.required"))}><Input /></Form.Item>
            <Form.Item name="sort_order" label={t("eng.sortOrder")}><InputNumber min={0} /></Form.Item>{activeField}</>)} />) },
      { key: "types", label: t("eng.types"), children: (
        <ConfigSection<DocType> pid={pid} resource="document-types" canManage={canManage} addLabel={t("eng.add")}
          columns={[{ title: "Code", dataIndex: "code" }, { title: t("company.name"), dataIndex: "name" },
            { title: t("mdr.cols.discipline"), dataIndex: "discipline", render: (v: string | null) => cfg.disciplines.find((d) => d.id === v)?.code ?? "—" },
            { title: t("eng.defaultWeight"), dataIndex: "default_weight" }, active(t)]}
          initial={{ default_weight: 1, required_metadata: [], allowed_file_types: [] }}
          toBody={(v) => ({ ...v, discipline: v.discipline ?? null })}
          fields={(e) => (<>{codeField(e)}<Form.Item name="name" label={t("company.name")} rules={required(t("errors.required"))}><Input /></Form.Item>
            <Form.Item name="discipline" label={t("mdr.cols.discipline")}><Select allowClear options={cfg.disciplines.map((d) => ({ value: d.id, label: `${d.code} — ${d.name}` }))} /></Form.Item>
            <Form.Item name="default_weight" label={t("eng.defaultWeight")}><InputNumber min={0} step={0.5} /></Form.Item>
            <Form.Item name="required_metadata" label={t("eng.requiredMeta")}><Select mode="tags" tokenSeparators={[","]} /></Form.Item>
            <Form.Item name="allowed_file_types" label={t("eng.fileTypes")}><Select mode="tags" tokenSeparators={[","]} /></Form.Item>{activeField}</>)} />) },
      { key: "statuses", label: t("eng.statuses"), children: (
        <ConfigSection<StatusCfg> pid={pid} resource="statuses" canManage={canManage} addLabel={t("eng.add")}
          columns={[{ title: "Code", dataIndex: "code", render: (v: string, r) => <Tag color={r.color}>{v}</Tag> }, { title: t("company.name"), dataIndex: "name" },
            { title: t("eng.category"), dataIndex: "category" }, { title: t("eng.progressPct"), dataIndex: "progress_contribution", render: (v: string) => `${Number(v)}%` },
            { title: t("eng.terminal"), dataIndex: "is_terminal", render: (v: boolean) => (v ? t("common.yes") : "") },
            { title: t("wf.requiresWorkflow"), dataIndex: "requires_workflow", render: (v: boolean) => (v ? t("common.yes") : "") },
            { title: t("eng.allowedNext"), dataIndex: "allowed_next", render: (ids: string[]) => ids.map((i) => cfg.statuses.find((s) => s.id === i)?.code).join(", ") }, active(t)]}
          initial={{ color: "#8c8c8c", category: "draft", progress_contribution: 0, allowed_next: [], is_terminal: false, requires_workflow: false }}
          fields={(e) => (<>{codeField(e)}<Form.Item name="name" label={t("company.name")} rules={required(t("errors.required"))}><Input /></Form.Item>
            <Space wrap align="start">
              <Form.Item name="category" label={t("eng.category")}><Select style={{ width: 170 }} options={CATEGORIES.map((c) => ({ value: c, label: c }))} /></Form.Item>
              <Form.Item name="color" label={t("eng.color")}><Input style={{ width: 110 }} /></Form.Item>
              <Form.Item name="progress_contribution" label={t("eng.progressPct")}><InputNumber min={0} max={100} /></Form.Item>
              <Form.Item name="is_terminal" label={t("eng.terminal")} valuePropName="checked"><Switch /></Form.Item>
              <Form.Item name="requires_workflow" label={t("wf.requiresWorkflow")} tooltip={t("wf.requiresWorkflowHint")} valuePropName="checked"><Switch /></Form.Item>
            </Space>
            <Form.Item name="allowed_next" label={t("eng.allowedNext")}>
              <Select mode="multiple" options={cfg.statuses.filter((s) => !e || s.id !== e.id).map((s) => ({ value: s.id, label: s.code }))} /></Form.Item>{activeField}</>)} />) },
      { key: "packages", label: t("eng.packages"), children: (
        <ConfigSection<PackageCfg> pid={pid} resource="packages" canManage={canManage} addLabel={t("eng.add")}
          columns={[{ title: "Code", dataIndex: "code" }, { title: t("company.name"), dataIndex: "name" }, active(t)]}
          fields={(e) => (<>{codeField(e)}<Form.Item name="name" label={t("company.name")} rules={required(t("errors.required"))}><Input /></Form.Item>
            <Form.Item name="description" label={t("project.description")}><Input.TextArea rows={2} /></Form.Item>{activeField}</>)} />) },
      { key: "numbering", label: t("eng.numbering"), children: <NumberingSection project={project} canManage={canManage} cfg={cfg} /> },
      { key: "rules", label: t("eng.settings"), children: <SettingsSection pid={pid} canManage={canManage} statuses={cfg.statuses} /> },
    ]} />
  );
}

function NumberingSection({ project, canManage, cfg }: { project: Project; canManage: boolean; cfg: ReturnType<typeof useEngConfig> }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [preview, setPreview] = useState<string | null>(null);
  const [pv, setPv] = useState<{ discipline?: string; document_type?: string }>({});
  const runPreview = () => configApi.preview(project.id, { discipline: pv.discipline, document_type: pv.document_type }).then(setPreview)
    .catch((e) => message.error(apiErrorText(e, t("common.error"))));
  return (
    <>
      <ConfigSection<NumberingRule> pid={project.id} resource="numbering-rules" canManage={canManage} addLabel={t("eng.add")}
        columns={[{ title: t("eng.pattern"), dataIndex: "pattern", render: (v: string) => <code>{v}</code> }, { title: t("eng.scope"), dataIndex: "sequence_scope", render: (v: string[]) => v.join(", ") },
          { title: t("eng.padding"), dataIndex: "sequence_padding" }, { title: t("eng.reset"), dataIndex: "reset_rule" }, active(t)]}
        initial={{ pattern: "{PROJECT}-{DISCIPLINE}-{DOCUMENT_TYPE}-{SEQUENCE}", sequence_scope: ["DISCIPLINE", "DOCUMENT_TYPE"], sequence_padding: 4, reset_rule: "never" }}
        fields={() => (<>
          <Form.Item name="pattern" label={t("eng.pattern")} rules={required(t("errors.required"))} extra="{PROJECT} {PACKAGE} {DISCIPLINE} {DOCUMENT_TYPE} {COMPANY} {YEAR} {SEQUENCE}"><Input style={{ direction: "ltr" }} /></Form.Item>
          <Form.Item name="sequence_scope" label={t("eng.scope")}><Select mode="multiple" options={TOKENS.map((x) => ({ value: x, label: x }))} /></Form.Item>
          <Space wrap align="start">
            <Form.Item name="sequence_padding" label={t("eng.padding")}><InputNumber min={1} max={10} /></Form.Item>
            <Form.Item name="reset_rule" label={t("eng.reset")}><Select style={{ width: 140 }} options={[{ value: "never", label: "never" }, { value: "yearly", label: "yearly" }]} /></Form.Item>
            <Form.Item name="is_active" label={t("eng.rulesActive")} valuePropName="checked"><Switch /></Form.Item>
          </Space></>)} />
      <Space style={{ marginTop: 16 }} wrap>
        <Select placeholder={t("mdr.cols.discipline")} style={{ width: 160 }} onChange={(v) => setPv((s) => ({ ...s, discipline: v }))} options={cfg.disciplines.map((d) => ({ value: d.id, label: d.code }))} />
        <Select placeholder={t("mdr.cols.document_type")} style={{ width: 160 }} onChange={(v) => setPv((s) => ({ ...s, document_type: v }))} options={cfg.types.map((x) => ({ value: x.id, label: x.code }))} />
        <Button disabled={!pv.discipline || !pv.document_type} onClick={() => void runPreview()}>{t("eng.preview")}</Button>
        {preview && <Tag color="blue" style={{ fontSize: 14 }}>{preview}</Tag>}
      </Space>
    </>
  );
}

function SettingsSection({ pid, canManage, statuses }: { pid: string; canManage: boolean; statuses: StatusCfg[] }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["eng-settings", pid], queryFn: () => settingsApi.get(pid) });
  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => settingsApi.patch(pid, v),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["eng-settings", pid] }); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  if (!data) return null;
  const toBody = (v: EngSettings) => ({
    numbering_scope: v.numbering_scope, allow_manual_numbers: v.allow_manual_numbers, initial_status_code: v.initial_status_code, require_attachment_on_submit: v.require_attachment_on_submit,
    revision_rules: { code_scheme: v.revision_rules.code_scheme, first_code: v.revision_rules.first_code, custom_list: v.revision_rules.custom_list, require_previous_closed: v.revision_rules.require_previous_closed },
    attachments: { max_file_size_mb: v.attachments.max_file_size_mb, allowed_extensions: v.attachments.allowed_extensions },
  });
  return (
    <Form layout="vertical" style={{ maxWidth: 560 }} disabled={!canManage} initialValues={data} onFinish={(v) => save.mutate(toBody({ ...data, ...v, revision_rules: { ...data.revision_rules, ...v.revision_rules }, attachments: { ...data.attachments, ...v.attachments } }))}>
      <Form.Item name="numbering_scope" label={t("eng.numberingScope")}><Select options={[{ value: "project", label: "project" }, { value: "package", label: "package" }]} /></Form.Item>
      <Form.Item name="allow_manual_numbers" label={t("eng.allowManual")} valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name="initial_status_code" label={t("eng.initialStatus")}><Select options={statuses.map((s) => ({ value: s.code, label: s.code }))} /></Form.Item>
      <Form.Item name="require_attachment_on_submit" label={t("eng.requireAttachment")} valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name={["revision_rules", "code_scheme"]} label={t("eng.codeScheme")}><Select options={["numeric", "alpha", "custom_list"].map((x) => ({ value: x, label: x }))} /></Form.Item>
      <Form.Item name={["revision_rules", "first_code"]} label={t("eng.firstCode")}><Input style={{ width: 120 }} /></Form.Item>
      <Form.Item name={["revision_rules", "custom_list"]} label="custom_list"><Select mode="tags" tokenSeparators={[","]} /></Form.Item>
      <Form.Item name={["revision_rules", "require_previous_closed"]} label={t("eng.requirePrevClosed")} valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name={["attachments", "max_file_size_mb"]} label={t("eng.maxSize")}><InputNumber min={1} max={2048} /></Form.Item>
      <Form.Item name={["attachments", "allowed_extensions"]} label={t("eng.extensions")}><Select mode="tags" tokenSeparators={[","]} /></Form.Item>
      {canManage && <Button type="primary" htmlType="submit" loading={save.isPending}>{t("common.save")}</Button>}
    </Form>
  );
}
