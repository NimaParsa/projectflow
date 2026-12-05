import { useQuery } from "@tanstack/react-query";
import { Input, Select, Space, Table, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { auditApi, type AuditEntry } from "../../api/resources";
import { useProjects } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDateTime } from "../../utils/date";

const PAGE_SIZE = 50;

export default function AuditPage() {
  const { t } = useTranslation();
  const { lang, calendar } = usePreferences();
  const projects = useProjects();
  const [page, setPage] = useState(1);
  const [project, setProject] = useState<string | undefined>();
  const [action, setAction] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["audit", page, project, action],
    queryFn: () => auditApi.list({ page, page_size: PAGE_SIZE, project, action: action || undefined }),
  });
  return (
    <>
      <Typography.Title level={3}>{t("nav.audit")}</Typography.Title>
      <Space style={{ marginBottom: 16 }} wrap>
        <Select allowClear style={{ minWidth: 220 }} placeholder={t("nav.projects")} value={project} onChange={(v) => { setProject(v); setPage(1); }}
          options={(projects.data ?? []).map((p) => ({ value: p.id, label: p.project_code }))} />
        <Input.Search allowClear placeholder={t("audit.action")} onSearch={(v) => { setAction(v); setPage(1); }} style={{ width: 240 }} />
      </Space>
      <Table<AuditEntry> rowKey="id" loading={isLoading} dataSource={data?.results ?? []} scroll={{ x: "max-content" }} locale={{ emptyText: t("common.empty") }}
        pagination={{ current: page, pageSize: PAGE_SIZE, total: data?.count ?? 0, showSizeChanger: false, onChange: setPage }}
        columns={[
          { title: t("audit.time"), dataIndex: "timestamp", render: (v: string) => formatDateTime(v, calendar, lang) },
          { title: t("audit.actor"), dataIndex: "actor_username", render: (v: string | null) => v ?? "—" },
          { title: t("audit.action"), dataIndex: "action" },
          { title: t("nav.projects"), dataIndex: "project_code", render: (v: string | null) => v ?? "—" },
          { title: t("audit.entity"), dataIndex: "entity_type" },
          { title: "IP", dataIndex: "ip_address", render: (v: string | null) => v ?? "—" },
        ]}
        expandable={{ expandedRowRender: (r) => <pre style={{ margin: 0, direction: "ltr", textAlign: "left" }}>{JSON.stringify({ old: r.old_values, new: r.new_values, metadata: r.metadata }, null, 2)}</pre> }} />
    </>
  );
}
