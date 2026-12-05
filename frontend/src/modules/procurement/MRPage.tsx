import { MinusCircleOutlined, PlusOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, DatePicker, Descriptions, Drawer, Empty, Form, Input, InputNumber, Modal, Select, Space, Table, Tag } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";

import { materialsApi, mrApi, type Requisition } from "../../api/procurement";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";
import WorkflowPanel from "../workflow/WorkflowPanel";
import { ResultTag, useResultLabel } from "../workflow/shared";
import { EditModal, ExportButton, PageHeader, statusColor, toBody, toForm, useDisciplineOptions, usePackageOptions } from "./shared";

const STATUSES = ["draft", "under_review", "approved", "returned", "issued", "cancelled"];
/** Which manual actions each status offers (the server re-checks; approve/return are refused while a workflow runs). */
const ACTIONS: Record<string, string[]> = {
  draft: ["submit", "cancel"], returned: ["submit", "revise", "cancel"], under_review: ["approve", "return", "cancel"],
  approved: ["issue", "revise", "cancel"], issued: ["revise", "cancel"], cancelled: [],
};
const NEEDS_REASON = new Set(["return", "cancel"]);

export default function MRPage() {
  const { t } = useTranslation();
  const project = useCurrentProject();
  const pid = project?.id;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { mrId } = useParams();
  const { calendar, lang } = usePreferences();
  const label = useResultLabel(pid);
  const canView = useCan("material.view");
  const canCreate = useCan("material.create");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>();
  const [creating, setCreating] = useState(false);
  const disciplines = useDisciplineOptions(pid);
  const packages = usePackageOptions(pid);
  const params = { search: search || undefined, status };
  const { data, isFetching } = useQuery({ queryKey: ["proc-mr", pid, params], queryFn: () => mrApi.list(pid!, params), enabled: !!pid && canView });
  if (!pid || !project || !canView) return <Empty description={t("common.notFound")} />;
  return (
    <>
      <PageHeader title={t("nav4.mr")}>
        <ExportButton url={mrApi.exportUrl(pid)} name="material-requisitions" params={params} />
        {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>{t("proc.newMr")}</Button>}
      </PageHeader>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("proc.search")} style={{ width: 260 }} onSearch={(v) => setSearch(v.trim())} />
        <Select allowClear placeholder={t("proc.status")} style={{ width: 170 }} value={status} onChange={setStatus}
          options={STATUSES.map((s) => ({ value: s, label: t(`proc.mrStatus.${s}`) }))} />
      </Space>
      <Table<Requisition> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        columns={[
          { title: t("proc.mrNumber"), dataIndex: "mr_number", render: (v: string, r) => <a onClick={() => navigate(`/procurement/mr/${r.id}`)}>{v}</a> },
          { title: t("proc.rev"), dataIndex: "revision_code" },
          { title: t("proc.title"), dataIndex: "title", ellipsis: true },
          { title: t("proc.discipline"), dataIndex: "discipline_code" },
          { title: t("proc.package"), dataIndex: "package_number" },
          { title: t("proc.status"), dataIndex: "status", render: (v: string) => <Tag color={statusColor[v]}>{t(`proc.mrStatus.${v}`)}</Tag> },
          { title: t("proc.reviewResult"), dataIndex: "review_result", render: (v: string) => (v ? <ResultTag code={v} label={label} /> : null) },
          { title: t("proc.requested"), dataIndex: "requested_date", render: (v: string) => formatDate(v, calendar, lang) },
          { title: t("proc.required"), dataIndex: "required_date", render: (v: string | null) => formatDate(v, calendar, lang) },
          { title: t("proc.lines"), dataIndex: "item_count" },
        ]} />
      <EditModal open={creating} width={900} title={t("proc.newMr")} onCancel={() => setCreating(false)} initial={{ items: [{}] }}
        onSubmit={async (v) => {
          const mr = await mrApi.create(pid, { ...v, items: linesBody(v.items) });
          await qc.invalidateQueries({ queryKey: ["proc-mr", pid] });
          navigate(`/procurement/mr/${mr.id}`);
        }}>
        <MrFields pid={pid} disciplines={disciplines} packages={packages} isNew />
      </EditModal>
      {mrId && <MrDrawer pid={pid} id={mrId} onClose={() => navigate("/procurement/mr")} />}
    </>
  );
}

function linesBody(items: unknown): Record<string, unknown>[] {
  return ((items as Record<string, unknown>[] | null) ?? []).filter(Boolean).map((l) => toBody(l));
}

function MrFields({ pid, disciplines, packages, isNew }: { pid: string; disciplines: { value: string; label: string }[]; packages: { value: string; label: string }[]; isNew?: boolean }) {
  const { t } = useTranslation();
  const { data: mats } = useQuery({ queryKey: ["proc-materials", pid, "pick"], queryFn: () => materialsApi.list(pid) });
  const matOptions = (mats?.results ?? []).map((m) => ({ value: m.id, label: `${m.material_code} — ${m.description}` }));
  return (
    <>
      <Space wrap>
        <Form.Item name="mr_number" label={t("proc.mrNumber")}><Input style={{ width: 200 }} placeholder={isNew ? t("proc.autoNumber") : undefined} disabled={!isNew} /></Form.Item>
        <Form.Item name="title" label={t("proc.title")} rules={[{ required: true }]}><Input style={{ width: 420 }} /></Form.Item>
      </Space>
      <Space wrap>
        <Form.Item name="discipline" label={t("proc.discipline")}><Select allowClear style={{ width: 200 }} options={disciplines} /></Form.Item>
        <Form.Item name="package" label={t("proc.package")}><Select allowClear style={{ width: 260 }} options={packages} /></Form.Item>
        <Form.Item name="required_date" label={t("proc.required")}><DatePicker /></Form.Item>
      </Space>
      <Form.Item name="remarks" label={t("proc.remarks")}><Input.TextArea rows={2} /></Form.Item>
      <Form.List name="items">
        {(fields, { add, remove }) => (
          <>
            {fields.map(({ key, name }) => (
              <Space key={key} align="baseline" wrap>
                <Form.Item name={[name, "material"]}><Select allowClear showSearch optionFilterProp="label" style={{ width: 260 }} placeholder={t("proc.material")} options={matOptions} /></Form.Item>
                <Form.Item name={[name, "description"]}><Input style={{ width: 200 }} placeholder={t("proc.description")} /></Form.Item>
                <Form.Item name={[name, "quantity"]} rules={[{ required: true }]}><InputNumber min={0} style={{ width: 110 }} placeholder={t("proc.quantity")} /></Form.Item>
                <Form.Item name={[name, "unit"]}><Input style={{ width: 70 }} placeholder={t("proc.unit")} /></Form.Item>
                <Form.Item name={[name, "specification"]}><Input style={{ width: 160 }} placeholder={t("proc.specification")} /></Form.Item>
                <MinusCircleOutlined onClick={() => remove(name)} />
              </Space>
            ))}
            <Button type="dashed" icon={<PlusOutlined />} onClick={() => add({})}>{t("proc.addLine")}</Button>
          </>
        )}
      </Form.List>
    </>
  );
}

function MrDrawer({ pid, id, onClose }: { pid: string; id: string; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const project = useCurrentProject();
  const { calendar, lang } = usePreferences();
  const label = useResultLabel(pid);
  const canEdit = useCan("material.edit");
  const disciplines = useDisciplineOptions(pid);
  const packages = usePackageOptions(pid);
  const [editing, setEditing] = useState(false);
  const [acting, setActing] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const { data: mr } = useQuery({ queryKey: ["proc-mr", pid, "one", id], queryFn: () => mrApi.get(pid, id) });
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["proc-mr", pid] }), qc.invalidateQueries({ queryKey: ["wf"] })]);
  const act = async (a: string, why = "") => {
    try { await mrApi.action(pid, id, a, { reason: why }); message.success(t("common.saved")); setActing(null); setReason(""); await refresh(); }
    catch (e) { message.error(apiErrorText(e, t("common.error"))); }
  };
  const editable = mr && (mr.status === "draft" || mr.status === "returned");
  return (
    <Drawer open width={980} onClose={onClose} title={mr ? `${mr.mr_number} Rev ${mr.revision_code} — ${mr.title}` : ""}
      extra={mr && canEdit && (
        <Space wrap>
          {editable && <Button onClick={() => setEditing(true)}>{t("common.edit")}</Button>}
          {(ACTIONS[mr.status] ?? []).map((a) => (
            <Button key={a} danger={a === "cancel" || a === "return"} type={a === "submit" || a === "approve" || a === "issue" ? "primary" : "default"}
              onClick={() => (NEEDS_REASON.has(a) || a === "revise" ? setActing(a) : void act(a))}>{t(`proc.mrActions.${a}`)}</Button>
          ))}
        </Space>
      )}>
      {mr && (
        <>
          <Descriptions size="small" bordered column={{ xs: 1, md: 3 }} items={[
            { key: "s", label: t("proc.status"), children: <Tag color={statusColor[mr.status]}>{t(`proc.mrStatus.${mr.status}`)}</Tag> },
            { key: "r", label: t("proc.reviewResult"), children: mr.review_result ? <ResultTag code={mr.review_result} label={label} /> : "—" },
            { key: "d", label: t("proc.discipline"), children: mr.discipline_code ?? "—" },
            { key: "p", label: t("proc.package"), children: mr.package_number ?? "—" },
            { key: "q", label: t("proc.requested"), children: formatDate(mr.requested_date, calendar, lang) },
            { key: "n", label: t("proc.required"), children: formatDate(mr.required_date, calendar, lang) },
            { key: "m", label: t("proc.remarks"), children: mr.remarks || "—", span: 3 },
          ]} />
          <Table size="small" rowKey="id" style={{ marginTop: 16 }} pagination={false} dataSource={mr.items}
            columns={[
              { title: "#", dataIndex: "line_no" },
              { title: t("proc.code"), dataIndex: "material_code" },
              { title: t("proc.description"), dataIndex: "description" },
              { title: t("proc.quantity"), dataIndex: "quantity", render: (v: string) => Number(v).toLocaleString() },
              { title: t("proc.unit"), dataIndex: "unit" },
              { title: t("proc.specification"), dataIndex: "specification" },
            ]} />
          {project && <div style={{ marginTop: 16 }}><WorkflowPanel project={project} entityType="material_requisition" entityId={mr.id} canStart={mr.status === "under_review"} /></div>}
          <EditModal open={editing} width={900} title={t("common.edit")} onCancel={() => setEditing(false)}
            initial={{ ...toForm(mr, ["required_date"]), items: mr.items.map((l) => ({ ...l })) }}
            onSubmit={async (v) => { await mrApi.update(pid, id, { ...v, mr_number: undefined, items: linesBody(v.items) }); await refresh(); }}>
            <MrFields pid={pid} disciplines={disciplines} packages={packages} />
          </EditModal>
          <Modal open={acting !== null} title={acting ? t(`proc.mrActions.${acting}`) : ""} onCancel={() => setActing(null)}
            okButtonProps={{ disabled: acting !== null && NEEDS_REASON.has(acting) && !reason.trim() }} onOk={() => acting && void act(acting, reason)}>
            <Input.TextArea rows={3} placeholder={t("wf.reason")} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Modal>
        </>
      )}
    </Drawer>
  );
}
