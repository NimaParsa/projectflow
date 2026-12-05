import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, DatePicker, Drawer, Empty, Form, Input, List, Popconfirm, Select, Space, Table, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { mrApi, poApi, type Milestone, type PurchaseOrder } from "../../api/procurement";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate, formatDateTime } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";
import { EditModal, ExportButton, PageHeader, statusColor, toBody, toForm, useCompanyOptions, useMemberOptions, usePackageOptions } from "./shared";

const STATUSES = ["draft", "issued", "in_progress", "shipped", "delivered", "closed", "cancelled"];
const DATES = ["issue_date", "delivery_date", "forecast_delivery_date", "actual_delivery_date"];

export default function POPage() {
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
  const [editing, setEditing] = useState<PurchaseOrder | "new" | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const companies = useCompanyOptions(pid);
  const packages = usePackageOptions(pid);
  const members = useMemberOptions(project);
  const { data: mrs } = useQuery({ queryKey: ["proc-mr", pid, "pick"], queryFn: () => mrApi.list(pid!), enabled: !!pid && canView });
  const params = { search: search || undefined, status };
  const { data, isFetching } = useQuery({ queryKey: ["proc-po", pid, params], queryFn: () => poApi.list(pid!, params), enabled: !!pid && canView });
  if (!pid || !canView) return <Empty description={t("common.notFound")} />;
  const isNew = editing === "new";
  const fd = (v: string | null) => formatDate(v, calendar, lang);
  return (
    <>
      <PageHeader title={t("nav4.po")}>
        <ExportButton url={poApi.exportUrl(pid)} name="purchase-orders" params={params} />
        {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>{t("proc.newPo")}</Button>}
      </PageHeader>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("proc.search")} style={{ width: 260 }} onSearch={(v) => setSearch(v.trim())} />
        <Select allowClear placeholder={t("proc.status")} style={{ width: 170 }} value={status} onChange={setStatus}
          options={STATUSES.map((s) => ({ value: s, label: t(`proc.poStatus.${s}`) }))} />
      </Space>
      <Table<PurchaseOrder> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        columns={[
          { title: t("proc.poNumber"), dataIndex: "po_number", render: (v: string, r) => <a onClick={() => setOpenId(r.id)}>{v}</a> },
          { title: t("proc.title"), dataIndex: "title", ellipsis: true },
          { title: t("proc.vendor"), render: (_, r) => r.vendor_detail?.name },
          { title: t("proc.package"), dataIndex: "package_number" },
          { title: t("proc.requisition"), dataIndex: "requisition_number" },
          { title: t("proc.status"), dataIndex: "status", render: (v: string) => <Tag color={statusColor[v]}>{t(`proc.poStatus.${v}`)}</Tag> },
          { title: t("proc.issueDate"), dataIndex: "issue_date", render: fd },
          { title: t("proc.contractDelivery"), dataIndex: "delivery_date", render: fd },
          { title: t("proc.forecastDelivery"), dataIndex: "forecast_delivery_date", render: fd },
          { title: t("proc.actualDelivery"), dataIndex: "actual_delivery_date", render: fd },
          { title: t("proc.delay"), dataIndex: "delivery_delay_days", render: (v: number | null) => (v && v > 0 ? <Tag color="red">{v}</Tag> : v ?? "") },
          { title: t("proc.milestones"), render: (_, r) => <span>{r.milestone_summary.done}/{r.milestone_summary.total}{r.milestone_summary.delayed > 0 && <Tag color="red" style={{ marginInlineStart: 6 }}>{r.milestone_summary.delayed}</Tag>}</span> },
          ...(canEdit ? [{ title: "", render: (_: unknown, r: PurchaseOrder) => <Button size="small" onClick={() => setEditing(r)}>{t("common.edit")}</Button> }] : []),
        ]} />
      <EditModal open={editing !== null} width={760} title={isNew ? t("proc.newPo") : t("common.edit")} onCancel={() => setEditing(null)}
        initial={isNew || !editing ? { status: "draft" } : toForm(editing, DATES)}
        onSubmit={async (v) => {
          if (isNew) { const po = await poApi.create(pid, v); setOpenId(po.id); } else if (editing) await poApi.update(pid, editing.id, v);
          await qc.invalidateQueries({ queryKey: ["proc-po", pid] });
        }}>
        <Space wrap>
          <Form.Item name="po_number" label={t("proc.poNumber")} rules={[{ required: true }]}><Input style={{ width: 200 }} /></Form.Item>
          <Form.Item name="title" label={t("proc.title")} rules={[{ required: true }]}><Input style={{ width: 460 }} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="vendor" label={t("proc.vendor")} rules={[{ required: true }]}><Select showSearch optionFilterProp="label" style={{ width: 320 }} options={companies} /></Form.Item>
          <Form.Item name="status" label={t("proc.status")}><Select style={{ width: 160 }} options={STATUSES.map((s) => ({ value: s, label: t(`proc.poStatus.${s}`) }))} /></Form.Item>
          <Form.Item name="currency" label={t("proc.currency")}><Input style={{ width: 90 }} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="purchase_package" label={t("proc.package")}><Select allowClear style={{ width: 300 }} options={packages} /></Form.Item>
          <Form.Item name="requisition" label={t("proc.requisition")}><Select allowClear showSearch optionFilterProp="label" style={{ width: 300 }}
            options={(mrs?.results ?? []).map((m) => ({ value: m.id, label: `${m.mr_number} — ${m.title}` }))} /></Form.Item>
        </Space>
        <Space wrap>
          <Form.Item name="issue_date" label={t("proc.issueDate")}><DatePicker /></Form.Item>
          <Form.Item name="delivery_date" label={t("proc.contractDelivery")}><DatePicker /></Form.Item>
          <Form.Item name="forecast_delivery_date" label={t("proc.forecastDelivery")}><DatePicker /></Form.Item>
          <Form.Item name="actual_delivery_date" label={t("proc.actualDelivery")}><DatePicker /></Form.Item>
        </Space>
        <Form.Item name="responsible_user" label={t("proc.responsibleUser")}><Select allowClear showSearch optionFilterProp="label" options={members} /></Form.Item>
      </EditModal>
      {openId && <PODrawer pid={pid} id={openId} canEdit={canEdit} onClose={() => setOpenId(null)} />}
    </>
  );
}

function PODrawer({ pid, id, canEdit, onClose }: { pid: string; id: string; canEdit: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { calendar, lang } = usePreferences();
  const [msForm] = Form.useForm();
  const [noteForm] = Form.useForm();
  const key = ["proc-po", pid, "one", id];
  const { data: po } = useQuery({ queryKey: key, queryFn: () => poApi.get(pid, id) });
  const run = async (fn: () => Promise<PurchaseOrder>) => {
    try { qc.setQueryData(key, await fn()); await qc.invalidateQueries({ queryKey: ["proc-po", pid], exact: false, predicate: (q) => q.queryKey[2] !== "one" }); return true; }
    catch (e) { message.error(apiErrorText(e, t("common.error"))); return false; }
  };
  const setDate = (m: Milestone, field: string, v: dayjs.Dayjs | null) => void run(() => poApi.milestone(pid, id, m.id, { [field]: v ? v.format("YYYY-MM-DD") : null }));
  const dp = (m: Milestone, field: "planned_date" | "forecast_date" | "actual_date") => canEdit
    ? <DatePicker size="small" value={m[field] ? dayjs(m[field]) : null} onChange={(v) => setDate(m, field, v)} />
    : formatDate(m[field], calendar, lang);
  return (
    <Drawer open width={980} onClose={onClose} title={po ? `${po.po_number} — ${po.title}` : ""}>
      {po && (
        <>
          <Typography.Paragraph>
            {t("proc.vendor")}: <b>{po.vendor_detail?.name}</b> · {t("proc.status")}: <Tag color={statusColor[po.status]}>{t(`proc.poStatus.${po.status}`)}</Tag>
            {po.delivery_delay_days && po.delivery_delay_days > 0 ? <Tag color="red">{t("proc.delay")}: {po.delivery_delay_days}</Tag> : null}
          </Typography.Paragraph>
          <Space style={{ marginBottom: 8 }}>
            <Typography.Title level={5} style={{ margin: 0 }}>{t("proc.milestones")}</Typography.Title>
            {canEdit && (po.milestones?.length ?? 0) === 0 && <Button size="small" onClick={() => void run(() => poApi.action(pid, id, "default-milestones"))}>{t("proc.defaultMilestones")}</Button>}
          </Space>
          <Table<Milestone> size="small" rowKey="id" pagination={false} dataSource={po.milestones ?? []}
            rowClassName={(m) => (m.delay_days && m.delay_days > 0 ? "row-late" : "")}
            columns={[
              { title: "#", dataIndex: "sort_order", width: 50 },
              { title: t("proc.milestones"), dataIndex: "name" },
              { title: t("proc.planned"), render: (_, m) => dp(m, "planned_date") },
              { title: t("proc.forecast"), render: (_, m) => dp(m, "forecast_date") },
              { title: t("proc.actual"), render: (_, m) => dp(m, "actual_date") },
              { title: t("proc.delay"), dataIndex: "delay_days", render: (v: number | null) => (v && v > 0 ? <Tag color="red">{v}</Tag> : v ?? "") },
              ...(canEdit ? [{ title: "", render: (_: unknown, m: Milestone) => (
                <Popconfirm title={t("common.delete")} onConfirm={() => void run(() => poApi.milestone(pid, id, m.id, null))}><Button size="small" danger icon={<DeleteOutlined />} /></Popconfirm>) }] : []),
            ]} />
          {canEdit && (
            <Form form={msForm} layout="inline" style={{ marginTop: 8 }} onFinish={(v: Record<string, unknown>) =>
              void run(() => poApi.action(pid, id, "milestones", toBody(v))).then((ok) => ok && msForm.resetFields())}>
              <Form.Item name="name" rules={[{ required: true }]}><Input placeholder={t("proc.milestones")} style={{ width: 220 }} /></Form.Item>
              <Form.Item name="planned_date"><DatePicker placeholder={t("proc.planned")} /></Form.Item>
              <Button htmlType="submit" icon={<PlusOutlined />}>{t("proc.addMilestone")}</Button>
            </Form>
          )}
          <Typography.Title level={5} style={{ marginTop: 24 }}>{t("proc.notes")}</Typography.Title>
          <List size="small" dataSource={po.notes ?? []} locale={{ emptyText: t("common.empty") }} renderItem={(n) => (
            <List.Item>
              <List.Item.Meta title={<span>{n.author?.full_name || n.author?.username} · <small>{formatDateTime(n.created_at, calendar, lang)}</small></span>}
                description={<>{n.text}{n.follow_up_date && <Tag style={{ marginInlineStart: 8 }}>{t("proc.followUp")}: {formatDate(n.follow_up_date, calendar, lang)}</Tag>}</>} />
            </List.Item>
          )} />
          {canEdit && (
            <Form form={noteForm} layout="inline" style={{ marginTop: 8 }} onFinish={(v: Record<string, unknown>) =>
              void run(() => poApi.action(pid, id, "add-note", toBody(v))).then((ok) => ok && noteForm.resetFields())}>
              <Form.Item name="text" rules={[{ required: true }]}><Input.TextArea rows={1} placeholder={t("proc.addNote")} style={{ width: 380 }} /></Form.Item>
              <Form.Item name="follow_up_date"><DatePicker placeholder={t("proc.followUp")} /></Form.Item>
              <Button htmlType="submit" icon={<PlusOutlined />}>{t("proc.addNote")}</Button>
            </Form>
          )}
        </>
      )}
    </Drawer>
  );
}
