import { DownloadOutlined, PlusOutlined, UploadOutlined } from "@ant-design/icons";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Checkbox, Input, Modal, Popconfirm, Popover, Select, Space, Switch, Table, Tag, Typography } from "antd";
import type { ColumnsType, TablePaginationConfig } from "antd/es/table";
import type { SorterResult } from "antd/es/table/interface";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { docsApi, importsApi, settingsApi, type Doc, type DocParams } from "../../api/engineering";
import { useEngConfig } from "../../hooks/useEngineering";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { selectProjectView, useMdrView, type SavedView } from "../../store/mdrView";
import { formatDate } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import DocumentFormModal from "./DocumentFormModal";
import ImportWizard from "./ImportWizard";

const ORDER_FIELD: Record<string, string> = {
  document_number: "document_number", title: "title", discipline: "discipline__code", document_type: "document_type__code", package: "package__code",
  originator: "originator_company__company_code", responsible: "responsible_company__company_code", revision: "current_revision__revision_code",
  status: "current_status__code", planned: "planned_date", forecast: "forecast_date", actual: "actual_date", priority: "document_priority",
  weight: "document_weight", updated: "updated_at",
};
const COLUMN_KEYS = ["document_number", "title", "discipline", "document_type", "package", "originator", "responsible", "revision", "status", "planned", "forecast",
  "actual", "priority", "weight", "progress", "overdue", "updated"];
const DEFAULT_HIDDEN = ["package", "originator", "forecast", "actual", "weight", "updated"];
const PAGE_SIZE = 50;

interface Filters { q: string; discipline?: string; document_type?: string; current_status?: string; package?: string; overdue?: boolean; incomplete?: boolean }

export default function MdrPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const project = useCurrentProject();
  const pid = project?.id;
  const { lang, calendar } = usePreferences();
  const canCreate = useCan("document.create");
  const canImport = useCan("document.import");
  const canExport = useCan("report.export");
  const canManage = useCan("project.manage");
  const cfg = useEngConfig(pid);

  const [filters, setFilters] = useState<Filters>({ q: "" });
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("document_number");
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const [viewName, setViewName] = useState("");
  const [savingView, setSavingView] = useState(false);
  const [activeView, setActiveView] = useState<string | undefined>();

  const pv = useMdrView((s) => selectProjectView(s, pid ?? ""));
  const { setHidden, saveView, deleteView } = useMdrView.getState();
  const hidden = pv.hidden ?? DEFAULT_HIDDEN;

  const params: DocParams = useMemo(() => ({
    page, page_size: PAGE_SIZE, ordering: ordering || undefined, q: filters.q || undefined, discipline: filters.discipline, document_type: filters.document_type,
    current_status: filters.current_status, package: filters.package, overdue: filters.overdue ? true : undefined, incomplete: filters.incomplete ? true : undefined,
  }), [page, ordering, filters]);

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["documents", pid, params], queryFn: () => docsApi.list(pid as string, params), enabled: !!pid, placeholderData: keepPreviousData,
  });
  const seed = useMutation({
    mutationFn: () => settingsApi.seed(pid as string),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["cfg", pid] }); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });

  const sortOf = (key: string) => {
    const f = ORDER_FIELD[key];
    return ordering.split(",").map((o) => o.trim()).map((o) => (o.startsWith("-") ? { f: o.slice(1), d: "descend" as const } : { f: o, d: "ascend" as const }))
      .find((o) => o.f === f)?.d ?? null;
  };
  const sorted = (key: string, n: number) => (ORDER_FIELD[key] ? { sorter: { multiple: n }, sortOrder: sortOf(key) } : {});
  const render = (key: string, fn: (d: Doc) => React.ReactNode) => ({ key, title: t(`mdr.cols.${key}`), render: (_: unknown, d: Doc) => fn(d) });

  const allColumns: ColumnsType<Doc> = [
    { ...render("document_number", (d) => <Space size={4}><Link to={`/mdr/${d.id}`}>{d.document_number}</Link>{d.is_incomplete && <Tag color="orange">{t("mdr.incomplete")}</Tag>}</Space>), ...sorted("document_number", 16), fixed: "left" },
    { ...render("title", (d) => d.title), ...sorted("title", 15), ellipsis: true, width: 280 },
    { ...render("discipline", (d) => d.discipline?.code ?? ""), ...sorted("discipline", 14) },
    { ...render("document_type", (d) => d.document_type?.code ?? ""), ...sorted("document_type", 13) },
    { ...render("package", (d) => d.package?.code ?? ""), ...sorted("package", 12) },
    { ...render("originator", (d) => d.originator_company?.company_code ?? ""), ...sorted("originator", 11) },
    { ...render("responsible", (d) => d.responsible_company?.company_code ?? ""), ...sorted("responsible", 10) },
    { ...render("revision", (d) => d.current_revision?.revision_code ?? ""), ...sorted("revision", 9) },
    { ...render("status", (d) => (d.current_status ? <Tag color={d.current_status.color}>{d.current_status.code}</Tag> : "")), ...sorted("status", 8) },
    { ...render("planned", (d) => formatDate(d.planned_date, calendar, lang)), ...sorted("planned", 7) },
    { ...render("forecast", (d) => formatDate(d.forecast_date, calendar, lang)), ...sorted("forecast", 6) },
    { ...render("actual", (d) => formatDate(d.actual_date, calendar, lang)), ...sorted("actual", 5) },
    { ...render("priority", (d) => t(`mdr.priorities.${d.document_priority}`)), ...sorted("priority", 4) },
    { ...render("weight", (d) => d.document_weight), ...sorted("weight", 3) },
    { ...render("progress", (d) => (d.current_status ? `${Number(d.current_status.progress_contribution)}%` : "")) },
    { ...render("overdue", (d) => (d.is_overdue ? <Tag color="red">{t("mdr.cols.overdue")}</Tag> : "")) },
    { ...render("updated", (d) => formatDate(d.updated_at, calendar, lang)), ...sorted("updated", 2) },
  ];
  const columns = allColumns.filter((c) => !hidden.includes(String(c.key)));

  const onTableChange = (pag: TablePaginationConfig, _f: unknown, sorter: SorterResult<Doc> | SorterResult<Doc>[]) => {
    setPage(pag.current ?? 1);
    const list = (Array.isArray(sorter) ? sorter : [sorter]).filter((s) => s.order && s.columnKey);
    setOrdering(list.map((s) => (s.order === "descend" ? "-" : "") + (ORDER_FIELD[String(s.columnKey)] ?? "")).join(","));
    setActiveView(undefined);
  };
  const setFilter = <K extends keyof Filters>(k: K, v: Filters[K]) => { setFilters((f) => ({ ...f, [k]: v })); setPage(1); setActiveView(undefined); };
  const applyView = (name?: string) => {
    setActiveView(name);
    const v = pv.views.find((x) => x.name === name);
    if (!v || !pid) return;
    setFilters({ q: String(v.filters.q ?? ""), discipline: v.filters.discipline as string | undefined, document_type: v.filters.document_type as string | undefined,
      current_status: v.filters.current_status as string | undefined, package: v.filters.package as string | undefined, overdue: v.filters.overdue as boolean | undefined,
      incomplete: v.filters.incomplete as boolean | undefined });
    setOrdering(v.ordering);
    setHidden(pid, v.hidden);
    setPage(1);
  };
  const doSaveView = () => {
    if (!pid || !viewName.trim()) return;
    const view: SavedView = { name: viewName.trim(), filters: { ...filters }, hidden, ordering };
    saveView(pid, view);
    setActiveView(view.name);
    setSavingView(false);
    setViewName("");
  };
  const doExport = (file_format: "csv" | "xlsx") => pid && downloadFile(importsApi.exportUrl(pid), `MDR.${file_format}`, { ...params, page: undefined, page_size: undefined, file_format })
    .catch((e) => message.error(apiErrorText(e, t("common.error"))));

  if (!project || !pid) return <Typography.Text type="secondary">{t("common.empty")}</Typography.Text>;
  const noConfig = !cfg.loading && cfg.disciplines.length === 0;

  return (
    <>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 12 }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("mdr.title")}</Typography.Title>
        <Space wrap>
          {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>{t("mdr.newDoc")}</Button>}
          {canImport && <Button icon={<UploadOutlined />} onClick={() => setImporting(true)}>{t("mdr.importMdr")}</Button>}
          {canExport && <Button icon={<DownloadOutlined />} onClick={() => void doExport("csv")}>{t("mdr.exportCsv")}</Button>}
          {canExport && <Button icon={<DownloadOutlined />} onClick={() => void doExport("xlsx")}>{t("mdr.exportXlsx")}</Button>}
        </Space>
      </Space>

      {noConfig && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} title={t("mdr.noEngConfig")}
          action={canManage ? <Button size="small" loading={seed.isPending} onClick={() => seed.mutate()}>{t("mdr.seed")}</Button> : undefined} />
      )}

      <Space style={{ marginBottom: 12 }} wrap>
        <Input.Search allowClear placeholder={t("mdr.search")} style={{ width: 260 }} onSearch={(v) => setFilter("q", v)} />
        <Select allowClear placeholder={t("mdr.cols.discipline")} style={{ width: 150 }} value={filters.discipline} onChange={(v) => setFilter("discipline", v)}
          options={cfg.disciplines.map((d) => ({ value: d.id, label: d.code }))} showSearch optionFilterProp="label" />
        <Select allowClear placeholder={t("mdr.cols.document_type")} style={{ width: 160 }} value={filters.document_type} onChange={(v) => setFilter("document_type", v)}
          options={cfg.types.map((x) => ({ value: x.id, label: x.code }))} showSearch optionFilterProp="label" />
        <Select allowClear placeholder={t("mdr.cols.status")} style={{ width: 130 }} value={filters.current_status} onChange={(v) => setFilter("current_status", v)}
          options={cfg.statuses.map((s) => ({ value: s.id, label: s.code }))} />
        <Select allowClear placeholder={t("mdr.cols.package")} style={{ width: 140 }} value={filters.package} onChange={(v) => setFilter("package", v)}
          options={cfg.packages.map((p) => ({ value: p.id, label: p.code }))} />
        <Space><Switch checked={!!filters.overdue} onChange={(v) => setFilter("overdue", v)} aria-label={t("mdr.overdue")} />{t("mdr.overdue")}</Space>
        <Space><Switch checked={!!filters.incomplete} onChange={(v) => setFilter("incomplete", v)} aria-label={t("mdr.incompleteOnly")} />{t("mdr.incompleteOnly")}</Space>
        <Button onClick={() => { setFilters({ q: "" }); setPage(1); setActiveView(undefined); }}>{t("mdr.clear")}</Button>
        <Popover trigger="click" title={t("mdr.columns")} content={
          <Checkbox.Group style={{ display: "grid", gap: 4 }} value={COLUMN_KEYS.filter((k) => !hidden.includes(k))}
            onChange={(vals) => setHidden(pid, COLUMN_KEYS.filter((k) => !(vals as string[]).includes(k)))}
            options={COLUMN_KEYS.map((k) => ({ value: k, label: t(`mdr.cols.${k}`), disabled: k === "document_number" }))} />}>
          <Button>{t("mdr.columns")}</Button>
        </Popover>
        <Select allowClear placeholder={t("mdr.views")} style={{ width: 180 }} value={activeView} onChange={applyView} options={pv.views.map((v) => ({ value: v.name, label: v.name }))} />
        <Button onClick={() => setSavingView(true)}>{t("mdr.saveView")}</Button>
        {activeView && <Popconfirm title={t("doc.deleteConfirm")} onConfirm={() => { deleteView(pid, activeView); setActiveView(undefined); }}><Button danger>{t("common.delete")}</Button></Popconfirm>}
      </Space>

      <Table<Doc> rowKey="id" size="small" loading={isLoading || isFetching} columns={columns} dataSource={data?.results ?? []} sticky scroll={{ x: "max-content" }}
        locale={{ emptyText: t("common.empty") }} onChange={(p, f, s) => onTableChange(p, f, s as SorterResult<Doc> | SorterResult<Doc>[])}
        pagination={{ current: page, pageSize: PAGE_SIZE, total: data?.count ?? 0, showSizeChanger: false, showTotal: (n) => `${n} ${t("mdr.total")}` }} />

      <DocumentFormModal pid={pid} open={creating} onClose={() => setCreating(false)} cfg={cfg} />
      <ImportWizard pid={pid} open={importing} canManage={canManage} onClose={() => setImporting(false)} />
      <Modal open={savingView} title={t("mdr.saveView")} onCancel={() => setSavingView(false)} onOk={doSaveView} okButtonProps={{ disabled: !viewName.trim() }}>
        <Input placeholder={t("mdr.viewName")} value={viewName} onChange={(e) => setViewName(e.target.value)} onPressEnter={doSaveView} />
      </Modal>
    </>
  );
}
