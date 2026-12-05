import { Tabs, Typography } from "antd";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";

import { useProjects } from "../../hooks/useProjects";
import CompaniesTab from "./CompaniesTab";
import EngineeringTab from "./EngineeringTab";
import MembersTab from "./MembersTab";
import OverviewTab from "./OverviewTab";
import RolesTab from "./RolesTab";
import TransmittalSettingsTab from "./TransmittalSettingsTab";
import WorkflowTab from "./WorkflowTab";

export default function ProjectDetailPage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const { data, isLoading } = useProjects();
  const project = data?.find((p) => p.id === id);
  if (isLoading) return null;
  if (!project) return <Typography.Text type="danger">{t("common.notFound")}</Typography.Text>;
  return (
    <>
      <Typography.Title level={3}>{project.project_code} — {project.name}</Typography.Title>
      <Tabs
        items={[
          { key: "overview", label: t("project.tabs.overview"), children: <OverviewTab project={project} /> },
          { key: "companies", label: t("project.tabs.companies"), children: <CompaniesTab project={project} /> },
          { key: "members", label: t("project.tabs.members"), children: <MembersTab project={project} /> },
          { key: "roles", label: t("project.tabs.roles"), children: <RolesTab project={project} /> },
          { key: "engineering", label: t("eng.title"), children: <EngineeringTab project={project} /> },
          { key: "transmittals", label: t("ts.title"), children: <TransmittalSettingsTab project={project} /> },
          { key: "workflow", label: t("wf.workflows"), children: <WorkflowTab project={project} /> },
        ]}
      />
    </>
  );
}
