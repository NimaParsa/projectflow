import { useQuery } from "@tanstack/react-query";
import { Card, Col, Empty, Progress, Row, Statistic, Table, Tag } from "antd";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { procurementDashboardApi } from "../../api/procurement";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { useResultLabel, resultColor } from "../workflow/shared";
import { PageHeader, statusColor } from "./shared";

export default function ProcurementDashboard() {
  const { t } = useTranslation();
  const project = useCurrentProject();
  const can = useCan("material.view");
  const { calendar, lang } = usePreferences();
  const label = useResultLabel(project?.id);
  const { data } = useQuery({ queryKey: ["proc-dash", project?.id], queryFn: () => procurementDashboardApi.get(project!.id), enabled: !!project && can });
  if (!project || !can) return <Empty description={t("common.notFound")} />;
  const counts = (obj: Record<string, number> | undefined, ns: string) =>
    Object.entries(obj ?? {}).map(([k, n]) => <Tag key={k} color={statusColor[k] ?? resultColor(k)}>{t(`${ns}.${k}`, { defaultValue: label(k) })}: {n}</Tag>);
  return (
    <>
      <PageHeader title={t("proc.dashboard")} />
      <Row gutter={[16, 16]}>
        <Col xs={24} md={6}><Card><Statistic title={t("proc.materials")} value={data?.materials.total ?? 0} suffix={<small>({data?.materials.with_mto ?? 0} {t("proc.withMto")})</small>} /></Card></Col>
        <Col xs={24} md={6}><Card title={t("proc.coverage")} size="small"><Progress type="circle" size={80} percent={data?.materials.coverage_percent ?? 0} /></Card></Col>
        <Col xs={24} md={6}><Card><Statistic title={t("proc.lateOrders")} value={data?.purchase_orders_late ?? 0} valueStyle={{ color: data?.purchase_orders_late ? "#cf1322" : undefined }} /></Card></Col>
        <Col xs={24} md={6}><Card><Statistic title={t("proc.overdueVdrl")} value={data?.vendor_documents_overdue ?? 0} valueStyle={{ color: data?.vendor_documents_overdue ? "#cf1322" : undefined }} /></Card></Col>
        <Col xs={24} md={12}><Card size="small" title={<Link to="/procurement/mr">{t("nav4.mr")}</Link>}>{counts(data?.requisitions, "proc.mrStatus")}</Card></Col>
        <Col xs={24} md={12}><Card size="small" title={<Link to="/procurement/po">{t("nav4.po")}</Link>}>{counts(data?.purchase_orders, "proc.poStatus")}</Card></Col>
        <Col xs={24} md={12}><Card size="small" title={<Link to="/procurement/vdrl">{t("nav4.vdrl")}</Link>}>{counts(data?.vendor_documents, "proc.vdStatus")}</Card></Col>
        <Col xs={24} md={12}><Card size="small" title={t("proc.results")}>{counts(data?.vendor_review_results, "__none")}</Card></Col>
        <Col xs={24} md={12}><Card size="small" title={t("proc.delayedMilestones")}>
          <Table size="small" rowKey={(r) => `${r.po_id}${r.milestone}`} pagination={false} dataSource={data?.delayed_milestones ?? []} locale={{ emptyText: t("common.empty") }}
            columns={[{ title: t("proc.poNumber"), dataIndex: "po" }, { title: t("proc.vendor"), dataIndex: "vendor" }, { title: t("proc.milestones"), dataIndex: "milestone" },
              { title: t("proc.planned"), render: (_, r) => formatDate(r.planned, calendar, lang) }, { title: t("proc.forecast"), render: (_, r) => formatDate(r.forecast, calendar, lang) }]} />
        </Card></Col>
        <Col xs={24} md={12}><Card size="small" title={t("proc.overdueVdrl")}>
          <Table size="small" rowKey="id" pagination={false} dataSource={data?.overdue_vendor_documents ?? []} locale={{ emptyText: t("common.empty") }}
            columns={[{ title: t("proc.vdNumber"), dataIndex: "number" }, { title: t("proc.title"), dataIndex: "title" }, { title: t("proc.vendor"), dataIndex: "vendor" },
              { title: t("proc.plannedSubmission"), render: (_, r) => formatDate(r.planned, calendar, lang) }]} />
        </Card></Col>
      </Row>
    </>
  );
}
