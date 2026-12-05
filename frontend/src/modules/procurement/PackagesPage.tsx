import { PlusOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, DatePicker, Empty, Form, Input, Select, Space, Table, Tag } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { packagesApi, type PurchasePackage } from "../../api/procurement";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { EditModal, ExportButton, PageHeader, statusColor, toForm, useCompanyOptions, useDisciplineOptions, useMemberOptions } from "./shared";

const STATUSES = ["planning", "rfq", "bid_evaluation", "awarded", "closed", "cancelled"];
const TYPES = ["equipment", "bulk", "service", "other"];

export default function PackagesPage() {
  const { t } = useTranslation();
  const project = useCurrentProject();
  const pid = project?.id;
  const qc = useQueryClient();
  const { calendar, lang } = usePreferences();
  const canView = useCan("material.view");
  const canCreate = useCan("material.create");
  const canEdit = useCan("material.edit");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>();
  const [editing, setEditing] = useState<PurchasePackage | "new" | null>(null);
  const disciplines = useDisciplineOptions(pid);
  const companies = useCompanyOptions(pid);
  const members = useMemberOptions(project);
  const params = { search: search || undefined, status };
  const { data, isFetching } = useQuery({ queryKey: ["proc-packages", pid, params], queryFn: () => packagesApi.list(pid!, params), enabled: !!pid && canView });
  if (!pid || !canView) return <Empty description={t("common.notFound")} />;
  const isNew = editing === "new";
  return (
    <>
      <PageHeader title={t("nav4.packages")}>
        <ExportButton url={packagesApi.exportUrl(pid)} name="purchase-packages" params={params} />
        {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>{t("proc.newPackage")}</Button>}
      </PageHeader>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("proc.search")} style={{ width: 260 }} onSearch={(v) => setSearch(v.trim())} />
        <Select allowClear placeholder={t("proc.status")} style={{ width: 170 }} value={status} onChange={setStatus}
          options={STATUSES.map((s) => ({ value: s, label: t(`proc.pkgStatus.${s}`) }))} />
      </Space>
      <Table<PurchasePackage> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        onRow={(r) => ({ onClick: () => canEdit && setEditing(r), style: { cursor: canEdit ? "pointer" : undefined } })}
        columns={[
          { title: t("proc.pkgNumber"), dataIndex: "package_number" },
          { title: t("proc.title"), dataIndex: "title" },
          { title: t("proc.type"), dataIndex: "package_type", render: (v: string) => t(`proc.pkgTypes.${v}`, { defaultValue: v }) },
          { title: t("proc.discipline"), dataIndex: "discipline_code" },
          { title: t("proc.status"), dataIndex: "status", render: (v: string) => <Tag color={statusColor[v]}>{t(`proc.pkgStatus.${v}`)}</Tag> },
          { title: t("proc.responsibleCompany"), render: (_, r) => r.responsible_company_detail?.company_code },
          { title: t("proc.responsibleUser"), render: (_, r) => r.responsible_user_detail?.full_name || r.responsible_user_detail?.username },
          { title: t("proc.plannedAward"), dataIndex: "planned_award_date", render: (v: string | null) => formatDate(v, calendar, lang) },
          { title: t("proc.materials"), render: (_, r) => r.counts?.materials ?? 0 },
        ]} />
      <EditModal open={editing !== null} title={isNew ? t("proc.newPackage") : t("common.edit")} onCancel={() => setEditing(null)}
        initial={isNew || !editing ? { package_type: "equipment", status: "planning" } : toForm(editing, ["planned_award_date"])}
        onSubmit={async (v) => {
          if (isNew) await packagesApi.create(pid, v); else if (editing) await packagesApi.update(pid, editing.id, v);
          await qc.invalidateQueries({ queryKey: ["proc-packages", pid] });
        }}>
        <Form.Item name="package_number" label={t("proc.pkgNumber")} rules={[{ required: true }]}><Input /></Form.Item>
        <Form.Item name="title" label={t("proc.title")} rules={[{ required: true }]}><Input /></Form.Item>
        <Space wrap>
          <Form.Item name="package_type" label={t("proc.type")}><Select style={{ width: 170 }} options={TYPES.map((s) => ({ value: s, label: t(`proc.pkgTypes.${s}`) }))} /></Form.Item>
          <Form.Item name="status" label={t("proc.status")}><Select style={{ width: 170 }} options={STATUSES.map((s) => ({ value: s, label: t(`proc.pkgStatus.${s}`) }))} /></Form.Item>
          <Form.Item name="discipline" label={t("proc.discipline")}><Select allowClear style={{ width: 200 }} options={disciplines} /></Form.Item>
        </Space>
        <Form.Item name="responsible_company" label={t("proc.responsibleCompany")}><Select allowClear showSearch optionFilterProp="label" options={companies} /></Form.Item>
        <Form.Item name="responsible_user" label={t("proc.responsibleUser")}><Select allowClear showSearch optionFilterProp="label" options={members} /></Form.Item>
        <Form.Item name="planned_award_date" label={t("proc.plannedAward")}><DatePicker /></Form.Item>
        <Form.Item name="description" label={t("proc.description")}><Input.TextArea rows={2} /></Form.Item>
      </EditModal>
    </>
  );
}
