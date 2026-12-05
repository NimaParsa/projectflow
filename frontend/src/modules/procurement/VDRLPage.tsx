import { PlusOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, DatePicker, Empty, Form, Input, Select, Space, Table, Tag } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { configApi, type DocType } from "../../api/engineering";
import { poApi, vdrlApi, type VendorDoc } from "../../api/procurement";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";
import { ResultTag, useResultLabel } from "../workflow/shared";
import { EditModal, ExportButton, PageHeader, statusColor, toForm, useCompanyOptions, useDisciplineOptions, useMemberOptions, usePackageOptions } from "./shared";

const STATUSES = ["planned", "submitted", "under_review", "reviewed", "void"];

export default function VDRLPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const project = useCurrentProject();
  const pid = project?.id;
  const qc = useQueryClient();
  const { calendar, lang } = usePreferences();
  const label = useResultLabel(pid);
  const canView = useCan("material.view");
  const canCreate = useCan("material.create");
  const canEdit = useCan("material.edit");
  const canCreateDoc = useCan("document.create");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>();
  const [overdue, setOverdue] = useState(false);
  const [editing, setEditing] = useState<VendorDoc | "new" | null>(null);
  const companies = useCompanyOptions(pid);
  const packages = usePackageOptions(pid);
  const disciplines = useDisciplineOptions(pid);
  const members = useMemberOptions(project);
  const { data: types } = useQuery({ queryKey: ["cfg", pid, "document-types"], queryFn: () => configApi.list<DocType>(pid!, "document-types"), enabled: !!pid });
  const { data: pos } = useQuery({ queryKey: ["proc-po", pid, "pick"], queryFn: () => poApi.list(pid!), enabled: !!pid && canView });
  const params = { search: search || undefined, status, overdue: overdue ? 1 : undefined };
  const { data, isFetching } = useQuery({ queryKey: ["proc-vdrl", pid, params], queryFn: () => vdrlApi.list(pid!, params), enabled: !!pid && canView });
  if (!pid || !canView) return <Empty description={t("common.notFound")} />;
  const isNew = editing === "new";
  const fd = (v: string | null) => formatDate(v, calendar, lang);
  const createDoc = async (r: VendorDoc) => {
    try { await vdrlApi.action(pid, r.id, "create-document"); message.success(t("common.saved")); await qc.invalidateQueries({ queryKey: ["proc-vdrl", pid] }); }
    catch (e) { message.error(apiErrorText(e, t("common.error"))); }
  };
  return (
    <>
      <PageHeader title={t("nav4.vdrl")}>
        <ExportButton url={vdrlApi.exportUrl(pid)} name="vdrl" params={params} />
        {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>{t("proc.newVd")}</Button>}
      </PageHeader>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("proc.search")} style={{ width: 260 }} onSearch={(v) => setSearch(v.trim())} />
        <Select allowClear placeholder={t("proc.status")} style={{ width: 170 }} value={status} onChange={setStatus}
          options={STATUSES.map((s) => ({ value: s, label: t(`proc.vdStatus.${s}`) }))} />
        <Checkbox checked={overdue} onChange={(e) => setOverdue(e.target.checked)}>{t("proc.overdueOnly")}</Checkbox>
      </Space>
      <Table<VendorDoc> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        columns={[
          { title: t("proc.vdNumber"), dataIndex: "vendor_document_number" },
          { title: t("proc.title"), dataIndex: "document_title", ellipsis: true },
          { title: t("proc.vendor"), render: (_, r) => r.vendor_detail?.name },
          { title: t("proc.poNumber"), dataIndex: "po_number" },
          { title: t("proc.documentType"), dataIndex: "document_type_code" },
          { title: t("proc.status"), dataIndex: "status", render: (v: string, r) => <Space size={4}><Tag color={statusColor[v]}>{t(`proc.vdStatus.${v}`)}</Tag>{r.is_overdue && <Tag color="red">!</Tag>}</Space> },
          { title: t("proc.reviewResult"), dataIndex: "review_result", render: (v: string) => (v ? <ResultTag code={v} label={label} /> : null) },
          { title: t("proc.plannedSubmission"), dataIndex: "planned_submission_date", render: fd },
          { title: t("proc.actualSubmission"), dataIndex: "actual_submission_date", render: fd },
          { title: t("proc.mdrDoc"), render: (_, r) => r.document_detail
            ? <Link to={`/mdr/${r.document_detail.id}`}>{r.document_detail.document_number}{r.document_detail.revision_code ? ` Rev ${r.document_detail.revision_code}` : ""}</Link>
            : canCreateDoc && r.status !== "void" ? <Button size="small" onClick={() => void createDoc(r)}>{t("proc.createDoc")}</Button> : "—" },
          ...(canEdit ? [{ title: "", render: (_: unknown, r: VendorDoc) => <Button size="small" onClick={() => setEditing(r)}>{t("common.edit")}</Button> }] : []),
        ]} />
      <EditModal open={editing !== null} width={760} title={isNew ? t("proc.newVd") : t("common.edit")} onCancel={() => setEditing(null)}
        initial={isNew || !editing ? { status: "planned" } : toForm(editing, ["planned_submission_date"])}
        onSubmit={async (v) => {
          if (isNew) await vdrlApi.create(pid, v); else if (editing) await vdrlApi.update(pid, editing.id, v);
          await qc.invalidateQueries({ queryKey: ["proc-vdrl", pid] });
        }}>
        <Space wrap>
          <Form.Item name="vendor_document_number" label={t("proc.vdNumber")}><Input style={{ width: 240 }} /></Form.Item>
          <Form.Item name="document_title" label={t("proc.title")} rules={[{ required: true }]}><Input style={{ width: 420 }} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="vendor" label={t("proc.vendor")} rules={[{ required: true }]}><Select showSearch optionFilterProp="label" style={{ width: 320 }} options={companies} /></Form.Item>
          <Form.Item name="purchase_order" label={t("proc.poNumber")}><Select allowClear style={{ width: 220 }} options={(pos?.results ?? []).map((p) => ({ value: p.id, label: p.po_number }))} /></Form.Item>
          <Form.Item name="purchase_package" label={t("proc.package")}><Select allowClear style={{ width: 260 }} options={packages} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="document_type" label={t("proc.documentType")}><Select allowClear style={{ width: 220 }}
            options={(Array.isArray(types) ? types : []).filter((x) => x.is_active).map((x) => ({ value: x.id, label: `${x.code} — ${x.name}` }))} /></Form.Item>
          <Form.Item name="discipline" label={t("proc.discipline")}><Select allowClear style={{ width: 200 }} options={disciplines} /></Form.Item>
          <Form.Item name="status" label={t("proc.status")}><Select style={{ width: 160 }} options={STATUSES.map((s) => ({ value: s, label: t(`proc.vdStatus.${s}`) }))} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="planned_submission_date" label={t("proc.plannedSubmission")}><DatePicker /></Form.Item>
          <Form.Item name="responsible_user" label={t("proc.responsibleUser")}><Select allowClear showSearch optionFilterProp="label" style={{ width: 320 }} options={members} /></Form.Item>
        </Space>
        <Form.Item name="remarks" label={t("proc.remarks")}><Input.TextArea rows={2} /></Form.Item>
      </EditModal>
    </>
  );
}
