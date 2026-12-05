import { DeleteOutlined, PlusOutlined, UploadOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Drawer, Empty, Form, Input, InputNumber, Modal, Popconfirm, Select, Space, Table, Tag, Typography, Upload } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { materialsApi, mtoApi, type Material, type MTOLine } from "../../api/procurement";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";
import { EditModal, ExportButton, PageHeader, RevisionSelect, statusColor, useDisciplineOptions, usePackageOptions } from "./shared";

const STATUSES = ["active", "on_hold", "obsolete"];
const num = (v: string | null | undefined) => (v == null ? "" : Number(v).toLocaleString());

export default function MaterialsPage() {
  const { t } = useTranslation();
  const project = useCurrentProject();
  const pid = project?.id;
  const qc = useQueryClient();
  const canView = useCan("material.view");
  const canCreate = useCan("material.create");
  const canEdit = useCan("material.edit");
  const [search, setSearch] = useState("");
  const [pkg, setPkg] = useState<string>();
  const [editing, setEditing] = useState<Material | "new" | null>(null);
  const [mtoFor, setMtoFor] = useState<Material | null>(null);
  const [importing, setImporting] = useState(false);
  const disciplines = useDisciplineOptions(pid);
  const packages = usePackageOptions(pid);
  const params = { search: search || undefined, package: pkg };
  const { data, isFetching } = useQuery({ queryKey: ["proc-materials", pid, params], queryFn: () => materialsApi.list(pid!, params), enabled: !!pid && canView });
  if (!pid || !canView) return <Empty description={t("common.notFound")} />;
  const isNew = editing === "new";
  return (
    <>
      <PageHeader title={t("nav4.materials")}>
        <ExportButton url={materialsApi.exportUrl(pid)} name="materials" params={params} />
        {canCreate && <Button icon={<UploadOutlined />} onClick={() => setImporting(true)}>{t("proc.importMto")}</Button>}
        {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>{t("proc.newMaterial")}</Button>}
      </PageHeader>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("proc.search")} style={{ width: 260 }} onSearch={(v) => setSearch(v.trim())} />
        <Select allowClear placeholder={t("proc.package")} style={{ width: 240 }} value={pkg} onChange={setPkg} options={packages} />
      </Space>
      <Table<Material> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        columns={[
          { title: t("proc.code"), dataIndex: "material_code", render: (v: string, r) => <a onClick={() => setMtoFor(r)}>{v}</a> },
          { title: t("proc.description"), dataIndex: "description", ellipsis: true },
          { title: t("proc.type"), dataIndex: "material_type" },
          { title: t("proc.tag"), dataIndex: "tag_number" },
          { title: t("proc.discipline"), dataIndex: "discipline_code" },
          { title: t("proc.unit"), dataIndex: "unit" },
          { title: t("proc.designQty"), dataIndex: "quantity", render: num },
          { title: t("proc.mtoQty"), dataIndex: "mto_quantity", render: num },
          { title: t("proc.requestedQty"), dataIndex: "requested_quantity", render: num },
          { title: t("proc.package"), dataIndex: "package_number" },
          { title: t("proc.status"), dataIndex: "status", render: (v: string) => <Tag color={statusColor[v]}>{t(`proc.matStatus.${v}`)}</Tag> },
          { title: "", render: (_, r) => (
            <Space>
              <Button size="small" onClick={() => setMtoFor(r)}>{t("proc.mto")}</Button>
              {canEdit && <Button size="small" onClick={() => setEditing(r)}>{t("common.edit")}</Button>}
            </Space>) },
        ]} />
      <EditModal open={editing !== null} title={isNew ? t("proc.newMaterial") : t("common.edit")} onCancel={() => setEditing(null)}
        initial={isNew || !editing ? { status: "active", quantity: 0 } : { ...editing }}
        onSubmit={async (v) => {
          if (isNew) await materialsApi.create(pid, v); else if (editing) await materialsApi.update(pid, editing.id, v);
          await qc.invalidateQueries({ queryKey: ["proc-materials", pid] });
        }}>
        <Space wrap>
          <Form.Item name="material_code" label={t("proc.code")} rules={[{ required: true }]}><Input style={{ width: 220 }} /></Form.Item>
          <Form.Item name="tag_number" label={t("proc.tag")}><Input style={{ width: 180 }} /></Form.Item>
          <Form.Item name="material_type" label={t("proc.type")}><Input style={{ width: 160 }} /></Form.Item>
        </Space>
        <Form.Item name="description" label={t("proc.description")} rules={[{ required: true }]}><Input /></Form.Item>
        <Space wrap>
          <Form.Item name="discipline" label={t("proc.discipline")}><Select allowClear style={{ width: 200 }} options={disciplines} /></Form.Item>
          <Form.Item name="unit" label={t("proc.unit")}><Input style={{ width: 100 }} /></Form.Item>
          <Form.Item name="quantity" label={t("proc.designQty")}><InputNumber min={0} style={{ width: 140 }} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="package" label={t("proc.package")}><Select allowClear style={{ width: 280 }} options={packages} /></Form.Item>
          <Form.Item name="status" label={t("proc.status")}><Select style={{ width: 140 }} options={STATUSES.map((s) => ({ value: s, label: t(`proc.matStatus.${s}`) }))} /></Form.Item>
        </Space>
      </EditModal>
      {mtoFor && <MtoDrawer pid={pid} material={mtoFor} canEdit={canCreate} onClose={() => setMtoFor(null)} />}
      {importing && <ImportMtoModal pid={pid} onClose={() => setImporting(false)} />}
    </>
  );
}

function MtoDrawer({ pid, material, canEdit, onClose }: { pid: string; material: Material; canEdit: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm();
  const { data, refetch } = useQuery({ queryKey: ["proc-mto", pid, material.id], queryFn: () => mtoApi.list(pid, { material: material.id }) });
  const done = async () => { await refetch(); await qc.invalidateQueries({ queryKey: ["proc-materials", pid] }); };
  return (
    <Drawer open width={760} title={`${t("proc.mto")} — ${material.material_code}`} onClose={onClose}>
      <Typography.Paragraph type="secondary">{material.description}</Typography.Paragraph>
      <Table<MTOLine> rowKey="id" size="small" pagination={false} dataSource={data?.results ?? []}
        columns={[
          { title: t("proc.sourceDoc"), render: (_, r) => r.document ? `${r.document.document_number} Rev ${r.document.revision_code}` : "—" },
          { title: t("proc.quantity"), dataIndex: "quantity", render: num },
          { title: t("proc.unit"), dataIndex: "unit" },
          { title: t("proc.sourceRef"), dataIndex: "source_reference" },
          { title: t("proc.remarks"), dataIndex: "remarks", ellipsis: true },
          ...(canEdit ? [{ title: "", render: (_: unknown, r: MTOLine) => (
            <Popconfirm title={t("common.delete")} onConfirm={() => mtoApi.remove(pid, r.id).then(done).catch((e: unknown) => message.error(apiErrorText(e, t("common.error"))))}>
              <Button size="small" danger icon={<DeleteOutlined />} />
            </Popconfirm>) }] : []),
        ]} />
      {canEdit && (
        <Form form={form} layout="vertical" style={{ marginTop: 16 }} onFinish={(v: Record<string, unknown>) =>
          mtoApi.create(pid, { ...v, material: material.id, document_revision: v.document_revision ?? null, source_reference: v.source_reference ?? "", remarks: v.remarks ?? "" })
            .then(() => { form.resetFields(); return done(); }).catch((e: unknown) => message.error(apiErrorText(e, t("common.error"))))}>
          <Typography.Title level={5}>{t("proc.addMto")}</Typography.Title>
          <Form.Item name="document_revision" label={t("proc.sourceDoc")}><RevisionSelect pid={pid} /></Form.Item>
          <Space wrap>
            <Form.Item name="quantity" label={t("proc.quantity")} rules={[{ required: true }]}><InputNumber min={0} style={{ width: 140 }} /></Form.Item>
            <Form.Item name="source_reference" label={t("proc.sourceRef")}><Input style={{ width: 220 }} /></Form.Item>
            <Form.Item name="remarks" label={t("proc.remarks")}><Input style={{ width: 220 }} /></Form.Item>
          </Space>
          <Button type="primary" htmlType="submit" icon={<PlusOutlined />}>{t("proc.addMto")}</Button>
        </Form>
      )}
    </Drawer>
  );
}

function ImportMtoModal({ pid, onClose }: { pid: string; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Awaited<ReturnType<typeof materialsApi.importMto>> | null>(null);
  const run = async (dry: boolean) => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await materialsApi.importMto(pid, file, dry);
      setResult(r);
      if (!dry && r.imported) {
        message.success(t("proc.importOk", { rows: r.rows, n: r.new_materials }));
        await qc.invalidateQueries({ queryKey: ["proc-materials", pid] });
        onClose();
      }
    } catch (e) { message.error(apiErrorText(e, t("common.error"))); } finally { setBusy(false); }
  };
  return (
    <Modal open width={720} title={t("proc.importMto")} onCancel={onClose} footer={[
      <Button key="c" disabled={!file} loading={busy} onClick={() => void run(true)}>{t("proc.check")}</Button>,
      <Button key="i" type="primary" disabled={!file || (result?.errors.length ?? 0) > 0} loading={busy} onClick={() => void run(false)}>{t("proc.runImport")}</Button>,
    ]}>
      <Alert type="info" showIcon message={t("proc.importHint")} style={{ marginBottom: 12 }} />
      <Upload accept=".xlsx,.csv" maxCount={1} beforeUpload={(f) => { setFile(f); setResult(null); return false; }} onRemove={() => { setFile(null); setResult(null); }}>
        <Button icon={<UploadOutlined />}>{t("proc.importMto")}</Button>
      </Upload>
      {result && (
        <>
          <Alert style={{ marginTop: 12 }} type={result.errors.length ? "warning" : "success"}
            message={t("proc.importCheck", { rows: result.rows, n: result.new_materials, e: result.errors.length })} />
          {result.errors.length > 0 && <Table size="small" rowKey={(r) => `${r.row}-${r.field}`} pagination={{ pageSize: 10 }} dataSource={result.errors}
            columns={[{ title: "#", dataIndex: "row" }, { title: "field", dataIndex: "field" }, { title: "", dataIndex: "message" }]} />}
        </>
      )}
    </Modal>
  );
}
