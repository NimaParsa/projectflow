import { CheckCircleTwoTone, CloseCircleTwoTone, WarningTwoTone } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Card, Descriptions, Empty, Table, Tag } from "antd";
import { useTranslation } from "react-i18next";

import { reportsApi } from "../../api/reports";
import { useAuth } from "../../store/auth";
import { PageHeader } from "../procurement/shared";

const ICON = { ok: <CheckCircleTwoTone twoToneColor="#52c41a" />, warning: <WarningTwoTone twoToneColor="#faad14" />, error: <CloseCircleTwoTone twoToneColor="#ff4d4f" /> };

/** System administrators: configuration checks, outbox backlog and the last periodic run (the same checks as `manage.py pmis_doctor`). */
export default function SystemStatusPage() {
  const { t } = useTranslation();
  const user = useAuth((s) => s.user);
  const { data, isFetching } = useQuery({ queryKey: ["system-status"], queryFn: reportsApi.systemStatus, enabled: !!user?.is_superuser, refetchInterval: 60_000 });
  if (!user?.is_superuser) return <Empty description={t("common.notFound")} />;
  return (
    <>
      <PageHeader title={t("sys.title")} />
      <Card size="small" style={{ marginBottom: 16 }}>
        <Descriptions size="small" column={{ xs: 1, md: 3 }} items={[
          { key: "v", label: t("sys.version"), children: data?.version },
          { key: "p", label: t("sys.lastRun"), children: data?.last_periodic_run ?? "—" },
          { key: "o", label: t("sys.outbox"), children: Object.entries(data?.outbox ?? {}).map(([k, n]) => <Tag key={k} color={k === "dead" || k === "failed" ? "red" : undefined}>{k}: {n}</Tag>) },
        ]} />
      </Card>
      <Table size="small" rowKey="name" loading={isFetching} pagination={false} dataSource={data?.checks ?? []}
        columns={[{ title: "", dataIndex: "level", width: 40, render: (v: "ok" | "warning" | "error") => ICON[v] },
          { title: t("sys.check"), dataIndex: "name" }, { title: t("sys.detail"), dataIndex: "detail" }]} />
    </>
  );
}
