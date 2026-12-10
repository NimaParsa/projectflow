import { DownloadOutlined, FileExcelOutlined, FilePdfOutlined, FileTextOutlined, FolderOpenOutlined, ReloadOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Col, DatePicker, Empty, Form, Input, List, Modal, Radio, Row, Select, Space, Table, Tag, Typography } from "antd";
import type { Dayjs } from "dayjs";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { configApi, type DocType, type PackageCfg } from "../../api/engineering";
import { reportsApi, type ReportDef } from "../../api/reports";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDateTime } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import { PageHeader, useCompanyOptions, useDisciplineOptions } from "../procurement/shared";

const GROUPS = ["engineering", "transmittals", "comments", "tq", "procurement", "audit"];
const FB_COLOR: Record<string, string> = { queued: "default", running: "processing", ready: "green", failed: "red" };

export default function ReportsPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const project = useCurrentProject();
  const pid = project?.id;
  const { lang, calendar } = usePreferences();
  const canView = useCan("report.view");
  const canExport = useCan("report.export");
  const [selected, setSelected] = useState<ReportDef | null>(null);
  const [filters, setFilters] = useState<Record<string, string | undefined>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const disciplines = useDisciplineOptions(pid);
  const companies = useCompanyOptions(pid);
  const { data: packages } = useQuery({ queryKey: ["cfg", pid, "packages"], queryFn: () => configApi.list<PackageCfg>(pid!, "packages"), enabled: !!pid });
  const { data: types } = useQuery({ queryKey: ["cfg", pid, "document-types"], queryFn: () => configApi.list<DocType>(pid!, "document-types"), enabled: !!pid });
  const { data: catalog } = useQuery({ queryKey: ["reports", pid], queryFn: () => reportsApi.catalog(pid!), enabled: !!pid && canView });
  const clean = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  const { data: preview, isFetching } = useQuery({ queryKey: ["report", pid, selected?.key, clean], queryFn: () => reportsApi.preview(pid!, selected!.key, clean),
    enabled: !!pid && !!selected });
  if (!pid || !canView) return <Empty description={t("common.notFound")} />;
  const title = (r: { title: string; title_fa: string }) => (lang === "fa" ? r.title_fa : r.title);
  const doExport = async (fmt: "xlsx" | "csv" | "pdf") => {
    if (!selected) return;
    setBusy(fmt);
    try { await downloadFile(reportsApi.exportUrl(pid, selected.key), `${selected.key}.${fmt}`, { ...clean, file_format: fmt, lang }); }
    catch (e) { message.error(apiErrorText(e, t("rep.exportFailed"))); }
    finally { setBusy(null); }
  };
  const opt = (arr: { id: string; code: string; name: string; is_active: boolean }[] | undefined) =>
    (Array.isArray(arr) ? arr : []).filter((x) => x.is_active).map((x) => ({ value: x.id, label: `${x.code} — ${x.name}` }));
  const has = (f: string) => selected?.filters.includes(f);
  const setDate = (k: string) => (d: Dayjs | null) => setFilters((s) => ({ ...s, [k]: d ? d.format("YYYY-MM-DD") : undefined }));
  return (
    <>
      <PageHeader title={t("rep.title")} />
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={7}>
          <Card size="small" title={t("rep.catalog")}>
            {GROUPS.map((g) => {
              const items = (catalog ?? []).filter((r) => r.group === g);
              return items.length ? (
                <div key={g} style={{ marginBottom: 12 }}>
                  <Typography.Text strong>{t(`rep.groups.${g}`)}</Typography.Text>
                  <List size="small" dataSource={items} renderItem={(r) => (
                    <List.Item style={{ cursor: "pointer", background: selected?.key === r.key ? "rgba(22,119,255,0.08)" : undefined, paddingInline: 8 }}
                      onClick={() => { setSelected(r); setFilters({}); }}>{title(r)}</List.Item>)} />
                </div>
              ) : null;
            })}
          </Card>
        </Col>
        <Col xs={24} lg={17}>
          {selected ? (
            <Card size="small" title={title(selected)} extra={canExport && (
              <Space wrap>
                <Button icon={<FileExcelOutlined />} loading={busy === "xlsx"} onClick={() => void doExport("xlsx")}>Excel</Button>
                <Button icon={<FileTextOutlined />} loading={busy === "csv"} onClick={() => void doExport("csv")}>CSV</Button>
                <Button icon={<FilePdfOutlined />} loading={busy === "pdf"} onClick={() => void doExport("pdf")}>PDF</Button>
              </Space>)}>
              <Space wrap style={{ marginBottom: 12 }}>
                {has("discipline") && <Select allowClear placeholder={t("tq.discipline")} style={{ width: 180 }} value={filters.discipline} onChange={(v) => setFilters((s) => ({ ...s, discipline: v }))} options={disciplines} />}
                {has("package") && <Select allowClear placeholder={t("tq.package")} style={{ width: 180 }} value={filters.package} onChange={(v) => setFilters((s) => ({ ...s, package: v }))} options={opt(packages)} />}
                {has("document_type") && <Select allowClear placeholder={t("rep.docType")} style={{ width: 180 }} value={filters.document_type} onChange={(v) => setFilters((s) => ({ ...s, document_type: v }))} options={opt(types)} />}
                {has("responsible_company") && <Select allowClear placeholder={t("rep.responsible")} style={{ width: 200 }} value={filters.responsible_company} onChange={(v) => setFilters((s) => ({ ...s, responsible_company: v }))} options={companies} />}
                {has("date_from") && <DatePicker placeholder={t("rep.from")} onChange={setDate("date_from")} />}
                {has("date_to") && <DatePicker placeholder={t("rep.to")} onChange={setDate("date_to")} />}
              </Space>
              <Table size="small" loading={isFetching} scroll={{ x: "max-content" }} pagination={{ pageSize: 25 }}
                rowKey={(_, i) => String(i)} dataSource={(preview?.rows ?? []).map((r) => Object.fromEntries(r.map((c, i) => [String(i), c])))}
                columns={(preview?.headers ?? []).map((h, i) => ({ title: h, dataIndex: String(i), ellipsis: true }))} />
              {preview?.truncated && <Typography.Text type="secondary">{t("rep.truncated")}</Typography.Text>}
            </Card>
          ) : <Card><Empty description={t("rep.pick")} /></Card>}
          {canExport && <FinalBookCard pid={pid} calendar={calendar} lang={lang} disciplines={disciplines} packages={opt(packages)} />}
        </Col>
      </Row>
    </>
  );
}

function FinalBookCard({ pid, calendar, lang, disciplines, packages }: {
  pid: string; calendar: "jalali" | "gregorian"; lang: "fa" | "en"; disciplines: { value: string; label: string }[]; packages: { value: string; label: string }[];
}) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm();
  const { data, refetch, isFetching } = useQuery({ queryKey: ["final-books", pid], queryFn: () => reportsApi.finalBooks(pid),
    refetchInterval: (q) => (q.state.data?.some((b) => b.status === "queued" || b.status === "running") ? 5000 : false) });
  return (
    <Card size="small" style={{ marginTop: 16 }} title={<Space><FolderOpenOutlined />{t("rep.finalBook")}</Space>}
      extra={<Space><Button size="small" icon={<ReloadOutlined />} loading={isFetching} onClick={() => void refetch()} /><Button size="small" type="primary" onClick={() => setOpen(true)}>{t("rep.newFinalBook")}</Button></Space>}>
      <Typography.Paragraph type="secondary">{t("rep.finalBookHint")}</Typography.Paragraph>
      <Table size="small" rowKey="id" pagination={false} dataSource={data ?? []} locale={{ emptyText: t("common.empty") }}
        columns={[
          { title: t("rep.name"), dataIndex: "name" },
          { title: t("tq.status"), dataIndex: "status", render: (v: string, r) => <Tag color={FB_COLOR[v]} title={r.error}>{t(`rep.fbStatus.${v}`)}</Tag> },
          { title: t("rep.docs"), dataIndex: "document_count" }, { title: t("rep.files"), dataIndex: "file_count" },
          { title: t("tq.size"), dataIndex: "file_size", render: (v: number | null) => (v ? `${(v / 1024 / 1024).toFixed(1)} MB` : "") },
          { title: t("rep.created"), render: (_, r) => `${formatDateTime(r.created_at, calendar, lang)} · ${r.created_by ?? ""}` },
          { title: "", render: (_, r) => r.status === "ready" && (
            <Space>
              <Button size="small" icon={<DownloadOutlined />} onClick={() => void downloadFile(reportsApi.finalBookUrl(pid, r.id), `${r.name}.zip`)} />
              {r.missing_files.length > 0 && <Tag color="orange">{t("rep.missing")}: {r.missing_files.length}</Tag>}
            </Space>) },
        ]} />
      <Modal open={open} title={t("rep.newFinalBook")} destroyOnHidden onCancel={() => setOpen(false)}
        onOk={() => form.validateFields().then(async (v: { name?: string; revision_mode: string; discipline?: string; package?: string }) => {
          try {
            await reportsApi.createFinalBook(pid, { name: v.name, revision_mode: v.revision_mode, filters: { discipline: v.discipline ?? "", package: v.package ?? "" } });
            message.success(t("rep.fbQueued")); setOpen(false); await qc.invalidateQueries({ queryKey: ["final-books", pid] });
          } catch (e) { message.error(apiErrorText(e, t("common.error"))); }
        })}>
        <Form form={form} layout="vertical" preserve={false} initialValues={{ revision_mode: "current" }}>
          <Form.Item name="name" label={t("rep.name")}><Input placeholder="FinalBook-PROJECT-date" /></Form.Item>
          <Form.Item name="revision_mode" label={t("rep.revisions")}>
            <Radio.Group options={[{ value: "current", label: t("rep.currentRev") }, { value: "all", label: t("rep.allRevs") }]} />
          </Form.Item>
          <Form.Item name="discipline" label={t("tq.discipline")}><Select allowClear options={disciplines} /></Form.Item>
          <Form.Item name="package" label={t("tq.package")}><Select allowClear options={packages} /></Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
