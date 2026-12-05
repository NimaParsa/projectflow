import { DownloadOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { App, Button, Input, Select, Space, Switch, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { commentsApi, type CommentItem } from "../../api/comments";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import CommentSheetDrawer, { RESOLUTION_COLOR } from "./CommentSheetDrawer";

const PAGE_SIZE = 50;

export default function CommentsRegisterPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const project = useCurrentProject();
  const pid = project?.id;
  const canExport = useCan("report.export");
  const [outstanding, setOutstanding] = useState(true);
  const [search, setSearch] = useState("");
  const [priority, setPriority] = useState<string | undefined>();
  const [page, setPage] = useState(1);
  const [sheet, setSheet] = useState<string | null>(null);
  const params = { outstanding: outstanding ? "true" : undefined, search: search || undefined, priority, page, page_size: PAGE_SIZE };
  const { data, isFetching } = useQuery({ queryKey: ["comments", pid, params], queryFn: () => commentsApi.list(pid as string, params), enabled: !!pid,
    placeholderData: keepPreviousData });
  if (!pid || !project) return null;
  return (
    <>
      <Space align="center" style={{ display: "flex", justifyContent: "space-between", marginBottom: 16 }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("cm.register")}</Typography.Title>
        {canExport && <Button icon={<DownloadOutlined />} onClick={() => void downloadFile(commentsApi.exportUrl(pid), "comments.xlsx",
          { outstanding: params.outstanding, search: params.search, priority }).catch((e: unknown) => message.error(apiErrorText(e, t("common.error"))))}>{t("cm.export")}</Button>}
      </Space>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search allowClear placeholder={t("common.search")} style={{ width: 280 }} onSearch={(v) => { setSearch(v.trim()); setPage(1); }} />
        <Select allowClear placeholder={t("cm.priority")} style={{ width: 140 }} value={priority} onChange={(v) => { setPriority(v); setPage(1); }}
          options={(["low", "medium", "high", "critical"] as const).map((x) => ({ value: x, label: t(`cm.priorities.${x}`) }))} />
        <Space><Switch checked={outstanding} onChange={(v) => { setOutstanding(v); setPage(1); }} aria-label={t("cm.outstanding")} />{t("cm.outstanding")}</Space>
      </Space>
      <Table<CommentItem> rowKey="id" size="small" loading={isFetching} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
        pagination={{ current: page, pageSize: PAGE_SIZE, total: data?.count ?? 0, showSizeChanger: false, onChange: setPage }}
        columns={[
          { title: t("mdr.cols.document_number"), render: (_, c) => <Link to={`/mdr/${c.document.id}`}>{c.document.document_number}</Link> },
          { title: t("mdr.cols.revision"), render: (_, c) => c.document.revision_code },
          { title: t("cm.sheet"), render: (_, c) => <a onClick={() => setSheet(c.sheet)}>{c.sheet_number}</a> },
          { title: "#", dataIndex: "comment_number" },
          { title: t("cm.text"), dataIndex: "comment_text", ellipsis: true },
          { title: t("cm.priority"), dataIndex: "priority", render: (v: string) => t(`cm.priorities.${v}`) },
          { title: t("cm.status"), dataIndex: "resolution_status", render: (v: string) => <Tag color={RESOLUTION_COLOR[v]}>{t(`cm.statuses.${v}`)}</Tag> },
        ]} />
      {sheet && <CommentSheetDrawer pid={pid} project={project} sheetId={sheet} onClose={() => setSheet(null)} />}
    </>
  );
}
