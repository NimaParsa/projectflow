import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Col, Empty, Progress, Row, Select, Space, Statistic, Table, Tag, Typography } from "antd";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { configApi, type PackageCfg } from "../../api/engineering";
import { reportsApi, type ProgressGroup } from "../../api/reports";
import EChart, { type ChartOption } from "../../components/EChart";
import { useCan, useCurrentProject } from "../../hooks/useProjects";
import { useAuth } from "../../store/auth";
import { usePreferences } from "../../store/preferences";
import { formatDate, formatDateTime } from "../../utils/date";
import { useDisciplineOptions } from "../procurement/shared";
import { TQ_STATUS_COLOR } from "../tq/shared";

function barOption(groups: ProgressGroup[]): ChartOption {
  return {
    tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    xAxis: { type: "value", max: 100 },
    yAxis: { type: "category", data: groups.map((g) => g.code), inverse: true },
    series: [{ type: "bar", data: groups.map((g) => g.progress), itemStyle: { color: "#1677ff" }, label: { show: true, position: "right", formatter: "{c}%" } }],
  };
}

export default function DashboardPage() {
  const { t } = useTranslation();
  const user = useAuth((s) => s.user);
  const project = useCurrentProject();
  const pid = project?.id;
  const { calendar, lang, dark } = usePreferences();
  const canDocs = useCan("document.view");
  const [discipline, setDiscipline] = useState<string>();
  const [pkg, setPkg] = useState<string>();
  const disciplines = useDisciplineOptions(pid);
  const params = { discipline, package: pkg };
  const { data, isError } = useQuery({ queryKey: ["dashboard", pid, params], queryFn: () => reportsApi.dashboard(pid!, params), enabled: !!pid });
  const { data: curve } = useQuery({ queryKey: ["s-curve", pid, params], queryFn: () => reportsApi.sCurve(pid!, params), enabled: !!pid && canDocs });
  const { data: engPackages } = useQuery({ queryKey: ["cfg", pid, "packages"], queryFn: () => configApi.list<PackageCfg>(pid!, "packages"), enabled: !!pid && canDocs });

  const sOption = useMemo<ChartOption>(() => ({
    tooltip: { trigger: "axis", valueFormatter: (v: unknown) => (v == null ? "—" : `${v}%`) },
    legend: { top: 0, data: [t("dash.planned"), t("dash.forecast"), t("dash.actual")] },
    grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
    xAxis: { type: "category", data: curve?.points.map((p) => p.month) ?? [] },
    yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value}%" } },
    series: [
      { name: t("dash.planned"), type: "line", smooth: true, data: curve?.points.map((p) => p.planned) ?? [], lineStyle: { type: "dashed" } },
      { name: t("dash.forecast"), type: "line", smooth: true, data: curve?.points.map((p) => p.forecast) ?? [], lineStyle: { type: "dotted" } },
      { name: t("dash.actual"), type: "line", smooth: true, data: curve?.points.map((p) => p.actual) ?? [], areaStyle: { opacity: 0.15 } },
    ],
  }), [curve, t]);
  const pieOption = useMemo<ChartOption>(() => ({
    tooltip: { trigger: "item" },
    series: [{ type: "pie", radius: ["38%", "62%"], label: { formatter: "{b}: {c}" }, data: (data?.by_status ?? []).map((s) => ({ name: s.code ?? "—", value: s.count, itemStyle: s.color ? { color: s.color } : undefined })) }],
  }), [data]);

  const welcome = <Typography.Title level={3}>{t("dashboard.welcome")}{user ? ` ${user.first_name || user.username}` : ""}</Typography.Title>;
  if (!pid) return <>{welcome}<Typography.Paragraph type="secondary">{t("dash.noProject")}</Typography.Paragraph></>;
  if (isError) return <>{welcome}<Alert type="warning" showIcon message={t("common.notFound")} /></>;
  const tagList = (obj: Record<string, number> | undefined, ns: string, colors?: Record<string, string>) =>
    Object.entries(obj ?? {}).map(([k, n]) => <Tag key={k} color={colors?.[k]}>{t(`${ns}.${k}`, { defaultValue: k })}: {n}</Tag>);
  const pva = data?.planned_vs_actual;
  return (
    <>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        {welcome}
        {canDocs && (
          <Space wrap>
            <Select allowClear placeholder={t("tq.discipline")} style={{ width: 200 }} value={discipline} onChange={setDiscipline} options={disciplines} />
            <Select allowClear placeholder={t("tq.package")} style={{ width: 200 }} value={pkg} onChange={setPkg}
              options={(Array.isArray(engPackages) ? engPackages : []).filter((p) => p.is_active).map((p) => ({ value: p.id, label: `${p.code} — ${p.name}` }))} />
          </Space>
        )}
      </Space>
      <Typography.Paragraph type="secondary">{project.project_code} — {project.name}</Typography.Paragraph>
      <Row gutter={[16, 16]}>
        {data?.progress && (
          <>
            <Col xs={24} md={6}><Card><Space direction="vertical" align="center" style={{ width: "100%" }}>
              <Typography.Text type="secondary">{t("dash.engProgress")}</Typography.Text>
              <Progress type="dashboard" percent={Math.round(data.progress.overall * 10) / 10} />
              <Typography.Text type="secondary">{data.progress.documents} {t("dash.documents")}</Typography.Text>
            </Space></Card></Col>
            <Col xs={12} md={6}><Card><Statistic title={t("dash.plannedToDate")} value={pva?.planned_to_date ?? 0} suffix={<small> / {t("dash.completed")} {pva?.completed_of_planned ?? 0}</small>} /></Card></Col>
            <Col xs={12} md={6}><Card><Statistic title={<Link to="/mdr">{t("dash.overdueDocs")}</Link>} value={pva?.overdue ?? 0} valueStyle={{ color: pva?.overdue ? "#cf1322" : undefined }} /></Card></Col>
            <Col xs={12} md={6}><Card><Statistic title={<Link to="/tasks">{t("dash.openTasks")}</Link>} value={data.workflow?.open_tasks ?? 0}
              suffix={data.workflow?.overdue_tasks ? <small style={{ color: "#cf1322" }}> ({data.workflow.overdue_tasks} {t("dash.late")})</small> : null} /></Card></Col>
            <Col xs={24} lg={16}><Card size="small" title={t("dash.sCurve")}>{curve?.points.length ? <EChart option={sOption} height={320} dark={dark} /> : <Empty />}</Card></Col>
            <Col xs={24} lg={8}><Card size="small" title={t("dash.byStatus")}>{data.by_status?.length ? <EChart option={pieOption} height={320} dark={dark} /> : <Empty />}</Card></Col>
            <Col xs={24} lg={12}><Card size="small" title={t("dash.byDiscipline")}>
              {data.progress.by_discipline.length ? <EChart option={barOption(data.progress.by_discipline)} height={Math.max(160, data.progress.by_discipline.length * 32)} dark={dark} /> : <Empty />}
            </Card></Col>
            <Col xs={24} lg={12}><Card size="small" title={t("dash.byPackage")}>
              {data.progress.by_package.length ? <EChart option={barOption(data.progress.by_package)} height={Math.max(160, data.progress.by_package.length * 32)} dark={dark} /> : <Empty />}
            </Card></Col>
            <Col xs={24} md={8}><Card size="small" title={<Link to="/transmittals">{t("nav3.transmittals")}</Link>}>
              {Object.keys(data.transmittals?.by_status ?? {}).length ? tagList(data.transmittals?.by_status, "dash.trStatus") : <Typography.Text type="secondary">{t("common.empty")}</Typography.Text>}
              {!!data.transmittals?.awaiting_response && <div style={{ marginTop: 8 }}><Tag color="red">{t("dash.awaitingResponse")}: {data.transmittals.awaiting_response}</Tag></div>}
            </Card></Col>
            <Col xs={24} md={8}><Card size="small" title={<Link to="/comments">{t("nav3.comments")}</Link>}>
              <Statistic title={t("dash.outstandingComments")} value={data.comments?.outstanding ?? 0} />
            </Card></Col>
            <Col xs={24} md={8}><Card size="small" title={t("dash.reviews")}>
              <Statistic title={t("dash.pendingReviews")} value={data.workflow?.pending_reviews ?? 0} />
              <Typography.Text type="secondary">{t("dash.avgReview")}: {data.workflow?.avg_review_days ?? "—"} {t("dash.days")}</Typography.Text>
            </Card></Col>
          </>
        )}
        {data?.tq && (
          <Col xs={24} md={12}><Card size="small" title={<Link to="/tq">{t("tq.register")}</Link>}>
            <Space size="large" wrap>
              <Statistic title={t("dash.openTq")} value={data.tq.open} />
              <Statistic title={t("tq.overdue")} value={data.tq.overdue} valueStyle={{ color: data.tq.overdue ? "#cf1322" : undefined }} />
              <Statistic title={t("dash.avgTqResponse")} value={data.tq.avg_response_days ?? "—"} suffix={data.tq.avg_response_days != null ? t("dash.days") : ""} />
            </Space>
            <div style={{ marginTop: 8 }}>{tagList(data.tq.by_status, "tq.statuses", TQ_STATUS_COLOR)}</div>
          </Card></Col>
        )}
        {data?.procurement && (
          <Col xs={24} md={12}><Card size="small" title={<Link to="/procurement">{t("nav4.procurement")}</Link>}>
            <Space size="large" wrap>
              <Statistic title={t("proc.lateOrders")} value={data.procurement.late_orders} valueStyle={{ color: data.procurement.late_orders ? "#cf1322" : undefined }} />
              <Statistic title={t("proc.overdueVdrl")} value={data.procurement.vendor_documents_overdue} valueStyle={{ color: data.procurement.vendor_documents_overdue ? "#cf1322" : undefined }} />
            </Space>
            <div style={{ marginTop: 8 }}>{tagList(data.procurement.purchase_orders, "proc.poStatus")}</div>
          </Card></Col>
        )}
        {!!data?.overdue_documents?.length && (
          <Col xs={24} lg={12}><Card size="small" title={t("dash.overdueDocs")}>
            <Table size="small" rowKey="id" pagination={false} dataSource={data.overdue_documents}
              columns={[{ title: t("mdr.cols.document_number"), dataIndex: "number", render: (v: string, r) => <Link to={`/mdr/${r.id}`}>{v}</Link> },
                { title: t("mdr.cols.title"), dataIndex: "title", ellipsis: true }, { title: t("mdr.cols.status"), dataIndex: "status" },
                { title: t("dash.due"), dataIndex: "due", render: (v: string) => formatDate(v, calendar, lang) }]} />
          </Card></Col>
        )}
        {!!data?.recent_activity?.length && (
          <Col xs={24} lg={12}><Card size="small" title={<Link to="/audit">{t("dash.recent")}</Link>}>
            <Table size="small" rowKey={(r) => `${r.at}${r.action}`} pagination={false} dataSource={data.recent_activity}
              columns={[{ title: t("audit.time"), dataIndex: "at", render: (v: string) => formatDateTime(v, calendar, lang) },
                { title: t("audit.actor"), dataIndex: "user" }, { title: t("audit.action"), dataIndex: "action" }]} />
          </Card></Col>
        )}
      </Row>
    </>
  );
}
