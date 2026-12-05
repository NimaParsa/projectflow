import { DownloadOutlined, PlusOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { App, Button, Input, Select, Space, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { transmittalsApi, type Transmittal } from "../../api/transmittals";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import { STATUS_COLOR } from "./shared";
import TransmittalWizard from "./TransmittalWizard";

const PAGE_SIZE = 50;

export default function TransmittalsPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const project = useCurrentProject();
  const pid = project?.id;
  const { lang, calendar } = usePreferences();
  const canCreate = useCan("transmittal.create");
  const canExport = useCan("report.export");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string | undefined>();
  const [type, setType] = useState<string | undefined>();
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const params = { search: search || undefined, status, transmittal_type: type, page, page_size: PAGE_SIZE };
  const { data, isFetching } = useQuery({ queryKey: ["transmittals", pid, params], queryFn: () => transmittalsApi.list(pid as string, params),
    enabled: !!pid, placeholderData: keepPreviousData });
  if (!pid) return null;

  return (
    <>
      <Space align="center" style={{ display: "flex", justifyContent: "space-between", marginBottom: 16 }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("tr.title")}</Typography.Title>
        <Space wrap>
          {canExport && <Button icon={<DownloadOutlined />} onClick={() => void downloadFile(transmittalsApi.exportUrl(pid), "transmittals.xlsx", { search: search || undefined, status, transmittal_type: type })
            .catch((e: unknown) => message.error(apiErrorText(e, t("common.error"))))}>{t("tr.exportXlsx")}</Button>}
          {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>{t("tr.new")}</Button>}
        </Space>
      </Space>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("tr.search")} style={{ width: 300 }} onSearch={(v) => { setSearch(v.trim()); setPage(1); }} />
        <Select allowClear placeholder={t("tr.status")} style={{ width: 160 }} value={status} onChange={(v) => { setStatus(v); setPage(1); }}
          options={(["draft", "ready", "sent", "received", "closed", "cancelled"] as const).map((s) => ({ value: s, label: t(`tr.statuses.${s}`) }))} />
        <Select allowClear placeholder={t("tr.type")} style={{ width: 140 }} value={type} onChange={(v) => { setType(v); setPage(1); }}
          options={(["outgoing", "incoming", "internal"] as const).map((s) => ({ value: s, label: t(`tr.types.${s}`) }))} />
      </Space>
      <Table<Transmittal> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        pagination={{ current: page, pageSize: PAGE_SIZE, total: data?.count ?? 0, showSizeChanger: false, onChange: setPage }}
        columns={[
          { title: t("tr.number"), dataIndex: "display_number", render: (_: string, r) => <Link to={`/transmittals/${r.id}`}>{r.transmittal_number || <i>{t("tr.statuses.draft")}</i>}</Link> },
          { title: t("tr.type"), dataIndex: "transmittal_type", render: (v: string) => t(`tr.types.${v}`) },
          { title: t("tr.status"), dataIndex: "status", render: (v: Transmittal["status"]) => <Tag color={STATUS_COLOR[v]}>{t(`tr.statuses.${v}`)}</Tag> },
          { title: t("tr.sender"), render: (_, r) => r.sender_company.company_code },
          { title: t("tr.recipient"), render: (_, r) => r.recipient_company.company_code },
          { title: t("tr.purpose"), render: (_, r) => r.purpose.name },
          { title: t("tr.subject"), dataIndex: "subject", ellipsis: true },
          { title: t("tr.documents"), dataIndex: "item_count" },
          { title: t("tr.issueDate"), dataIndex: "issue_date", render: (v: string | null) => formatDate(v, calendar, lang) },
          { title: t("tr.dueDate"), dataIndex: "response_due_date", render: (v: string | null) => formatDate(v, calendar, lang) },
        ]} />
      {creating && <TransmittalWizard pid={pid} onClose={() => setCreating(false)} />}
    </>
  );
}
