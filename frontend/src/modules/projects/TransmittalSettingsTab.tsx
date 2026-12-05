import { DeleteOutlined, UploadOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Form, Image, Input, InputNumber, Modal, Popconfirm, Select, Space, Switch, Table, Tabs, Tag, Typography, Upload } from "antd";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../../api/client";
import { membersApi, type Project } from "../../api/resources";
import { brandingApi, distributionApi, purposesApi, transmittalsApi, type BrandingAsset, type DistributionRule, type Purpose } from "../../api/transmittals";
import { useEngConfig } from "../../hooks/useEngineering";
import { useAuth } from "../../store/auth";
import { apiErrorText } from "../../utils/errors";

export default function TransmittalSettingsTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  return (
    <Tabs size="small" items={[
      { key: "p", label: t("ts.purposes"), children: <PurposesPanel project={project} /> },
      { key: "m", label: t("ts.matrix"), children: <MatrixPanel project={project} /> },
      { key: "r", label: t("ts.rules"), children: <RulesPanel project={project} /> },
      { key: "b", label: t("ts.branding"), children: <BrandingPanel project={project} /> },
    ]} />
  );
}

const useErr = () => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  return (e: unknown) => message.error(apiErrorText(e, t("common.error")));
};

function PurposesPanel({ project }: { project: Project }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const onError = useErr();
  const pid = project.id;
  const manage = project.my_permissions.includes("project.manage");
  const { data = [] } = useQuery({ queryKey: ["purposes", pid], queryFn: () => purposesApi.list(pid) });
  const [editing, setEditing] = useState<Partial<Purpose> | null>(null);
  const [form] = Form.useForm();
  const save = useMutation({ mutationFn: (v: Partial<Purpose>) => (editing?.id ? purposesApi.update(pid, editing.id, v) : purposesApi.create(pid, v)),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["purposes", pid] }); setEditing(null); }, onError });
  return (
    <>
      {manage && <Button style={{ marginBottom: 12 }} onClick={() => { setEditing({}); form.setFieldsValue({ code: "", name: "", issue_description: "", is_active: true, sort_order: data.length }); }}>{t("eng.add")}</Button>}
      <Table<Purpose> rowKey="id" size="small" pagination={false} dataSource={data} columns={[
        { title: t("eng.sortOrder"), dataIndex: "sort_order", width: 70 },
        { title: t("company.code"), dataIndex: "code" },
        { title: t("company.name"), dataIndex: "name" },
        { title: t("ts.issueDescription"), dataIndex: "issue_description" },
        { title: t("common.active"), dataIndex: "is_active", render: (v: boolean) => (v ? t("common.yes") : t("common.no")) },
        { title: "", render: (_, p) => manage && <Button size="small" onClick={() => { setEditing(p); form.setFieldsValue(p); }}>{t("common.edit")}</Button> },
      ]} />
      <Modal open={!!editing} title={t("ts.purposes")} onCancel={() => setEditing(null)} onOk={() => form.submit()} confirmLoading={save.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)}>
          <Form.Item name="code" label={t("company.code")} rules={[{ required: true, message: t("errors.required") }]}><Input disabled={!!editing?.id} /></Form.Item>
          <Form.Item name="name" label={t("company.name")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="issue_description" label={t("ts.issueDescription")}><Input /></Form.Item>
          <Space>
            <Form.Item name="sort_order" label={t("eng.sortOrder")}><InputNumber min={0} /></Form.Item>
            <Form.Item name="is_active" label={t("common.active")} valuePropName="checked"><Switch /></Form.Item>
          </Space>
        </Form>
      </Modal>
    </>
  );
}

function MatrixPanel({ project }: { project: Project }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const onError = useErr();
  const pid = project.id;
  const manage = project.my_permissions.includes("project.manage");
  const cfg = useEngConfig(pid);
  const members = useQuery({ queryKey: ["members", pid], queryFn: () => membersApi.list(pid) });
  const { data = [] } = useQuery({ queryKey: ["distribution", pid], queryFn: () => distributionApi.list(pid) });
  const [adding, setAdding] = useState(false);
  const [form] = Form.useForm();
  const company = Form.useWatch("company", form) as string | undefined;
  const refresh = () => void qc.invalidateQueries({ queryKey: ["distribution", pid] });
  const create = useMutation({ mutationFn: (v: Record<string, unknown>) => distributionApi.create(pid, v), onSuccess: () => { refresh(); setAdding(false); form.resetFields(); }, onError });
  const toggle = useMutation({ mutationFn: (r: DistributionRule) => distributionApi.update(pid, r.id, { is_active: !r.is_active }), onSuccess: refresh, onError });
  const remove = useMutation({ mutationFn: (id: string) => distributionApi.remove(pid, id), onSuccess: refresh, onError });
  const any = t("ts.anyValue");
  const code = (list: { id: string; code: string }[], id: string | null) => (id ? list.find((x) => x.id === id)?.code ?? "?" : any);
  return (
    <>
      {manage && <Button style={{ marginBottom: 12 }} onClick={() => setAdding(true)}>{t("eng.add")}</Button>}
      <Table<DistributionRule> rowKey="id" size="small" pagination={false} dataSource={data} scroll={{ x: "max-content" }} columns={[
        { title: t("tr.recipient"), render: (_, r) => `${r.company_detail.company_code}${r.user_detail ? ` · ${r.user_detail.name}` : ""}` },
        { title: t("mdr.cols.discipline"), render: (_, r) => code(cfg.disciplines, r.discipline) },
        { title: t("mdr.cols.document_type"), render: (_, r) => code(cfg.types, r.document_type) },
        { title: t("mdr.cols.package"), render: (_, r) => code(cfg.packages, r.package) },
        { title: t("ts.method"), render: (_, r) => <Tag>{t(`tr.methods.${r.distribution_method}`)}</Tag> },
        { title: t("ts.priority"), dataIndex: "priority" },
        { title: t("common.active"), render: (_, r) => <Switch size="small" checked={r.is_active} disabled={!manage} onChange={() => toggle.mutate(r)} /> },
        { title: "", render: (_, r) => manage && <Popconfirm title={t("doc.deleteConfirm")} onConfirm={() => remove.mutate(r.id)}><Button size="small" danger icon={<DeleteOutlined />} /></Popconfirm> },
      ]} />
      <Modal open={adding} title={t("ts.matrix")} onCancel={() => setAdding(false)} onOk={() => form.submit()} confirmLoading={create.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" initialValues={{ distribution_method: "official", priority: 0 }} onFinish={(v) => create.mutate(v)}>
          <Form.Item name="company" label={t("tr.recipient")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select showSearch optionFilterProp="label" options={cfg.companies.filter((c) => c.is_active).map((c) => ({ value: c.company, label: `${c.company_detail.company_code} — ${c.company_detail.name}` }))} />
          </Form.Item>
          <Form.Item name="user" label={t("member.user")}>
            <Select allowClear options={(members.data ?? []).filter((m) => m.company.id === company && m.is_active).map((m) => ({ value: m.user.id, label: m.user.full_name || m.user.username }))} />
          </Form.Item>
          <Space wrap align="start">
            <Form.Item name="discipline" label={t("mdr.cols.discipline")} style={{ minWidth: 140 }}><Select allowClear placeholder={any} options={cfg.disciplines.map((d) => ({ value: d.id, label: d.code }))} /></Form.Item>
            <Form.Item name="document_type" label={t("mdr.cols.document_type")} style={{ minWidth: 140 }}><Select allowClear placeholder={any} options={cfg.types.map((d) => ({ value: d.id, label: d.code }))} /></Form.Item>
            <Form.Item name="package" label={t("mdr.cols.package")} style={{ minWidth: 140 }}><Select allowClear placeholder={any} options={cfg.packages.map((d) => ({ value: d.id, label: d.code }))} /></Form.Item>
          </Space>
          <Space wrap align="start">
            <Form.Item name="distribution_method" label={t("ts.method")} style={{ minWidth: 160 }}>
              <Select options={(["official", "copy", "information"] as const).map((m) => ({ value: m, label: t(`tr.methods.${m}`) }))} />
            </Form.Item>
            <Form.Item name="priority" label={t("ts.priority")}><InputNumber /></Form.Item>
          </Space>
        </Form>
      </Modal>
    </>
  );
}

function RulesPanel({ project }: { project: Project }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const onError = useErr();
  const pid = project.id;
  const manage = project.my_permissions.includes("project.manage");
  const [form] = Form.useForm();
  const { data } = useQuery({ queryKey: ["transmittal-settings", pid], queryFn: () => transmittalsApi.settings(pid) });
  useEffect(() => { if (data) form.setFieldsValue(data); }, [data, form]);
  const save = useMutation({ mutationFn: (v: Record<string, unknown>) => transmittalsApi.patchSettings(pid, v), onSuccess: () => message.success(t("common.saved")), onError });
  return (
    <Form form={form} layout="vertical" style={{ maxWidth: 520 }} disabled={!manage} onFinish={(v) => save.mutate(v)}>
      <Form.Item name="require_submitted_revision" label={t("ts.requireSubmitted")} valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name="default_response_days" label={t("ts.responseDays")}><InputNumber min={0} max={365} /></Form.Item>
      <Form.Item name="pdf_title" label={t("ts.pdfTitle")}><Input maxLength={80} /></Form.Item>
      <Form.Item name="footer_website" label={t("ts.website")}><Input maxLength={120} /></Form.Item>
      <Typography.Paragraph type="secondary">{t("ts.numberingHint")}</Typography.Paragraph>
      {manage && <Button type="primary" htmlType="submit" loading={save.isPending}>{t("common.save")}</Button>}
    </Form>
  );
}

function AssetPreview({ pid, asset }: { pid: string; asset: BrandingAsset }) {
  const [src, setSrc] = useState<string>();
  useEffect(() => {
    let url: string | undefined;
    void api.get<Blob>(brandingApi.imageUrl(pid, asset.id), { responseType: "blob" }).then((r) => { url = URL.createObjectURL(r.data); setSrc(url); }).catch(() => undefined);
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [pid, asset.id]);
  return src ? <Image src={src} height={60} preview={false} alt={asset.original_filename} /> : null;
}

function BrandingPanel({ project }: { project: Project }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const onError = useErr();
  const pid = project.id;
  const me = useAuth((s) => s.user);
  const manage = project.my_permissions.includes("project.manage");
  const canSign = project.my_permissions.includes("transmittal.send");
  const { data = [] } = useQuery({ queryKey: ["branding", pid], queryFn: () => brandingApi.list(pid) });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["branding", pid] });
  const up = useMutation({ mutationFn: (v: { kind: BrandingAsset["kind"]; file: File }) => brandingApi.upload(pid, v.kind, v.file), onSuccess: refresh, onError });
  const del = useMutation({ mutationFn: (id: string) => brandingApi.remove(pid, id), onSuccess: refresh, onError });
  const slots: { kind: BrandingAsset["kind"]; label: string; allowed: boolean }[] = [
    { kind: "logo_left", label: t("ts.logoLeft"), allowed: manage },
    { kind: "logo_right", label: t("ts.logoRight"), allowed: manage },
    { kind: "signature", label: t("ts.mySignature"), allowed: canSign },
  ];
  return (
    <Space wrap align="start">
      {slots.map((s) => {
        const asset = data.find((a) => a.kind === s.kind && (s.kind !== "signature" || a.user?.id === me?.id));
        return (
          <Card key={s.kind} size="small" title={s.label} style={{ width: 260 }}>
            {asset ? <AssetPreview pid={pid} asset={asset} /> : <Typography.Text type="secondary">{t("ts.noImage")}</Typography.Text>}
            {s.allowed && (
              <Space style={{ marginTop: 12 }}>
                <Upload accept=".png,.jpg,.jpeg" showUploadList={false} beforeUpload={(f) => { up.mutate({ kind: s.kind, file: f }); return false; }}>
                  <Button size="small" icon={<UploadOutlined />} loading={up.isPending && up.variables?.kind === s.kind}>{t("ts.upload")}</Button>
                </Upload>
                {asset && <Button size="small" danger icon={<DeleteOutlined />} onClick={() => del.mutate(asset.id)} aria-label={t("common.delete")} />}
              </Space>)}
          </Card>
        );
      })}
    </Space>
  );
}
