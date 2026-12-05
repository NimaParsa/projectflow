import { Select } from "antd";
import { useTranslation } from "react-i18next";

import { useCurrentProject, useProjects } from "../hooks/useProjects";
import { useCurrentProjectId } from "../store/project";

export default function ProjectSelector() {
  const { t } = useTranslation();
  const { data = [], isLoading } = useProjects();
  const current = useCurrentProject();
  const setProjectId = useCurrentProjectId((s) => s.setProjectId);
  return (
    <Select
      style={{ minWidth: 220 }}
      loading={isLoading}
      value={current?.id}
      placeholder={t("project.select")}
      onChange={setProjectId}
      aria-label={t("project.select")}
      options={data.map((p) => ({ value: p.id, label: `${p.project_code} — ${p.name}` }))}
      showSearch
      optionFilterProp="label"
    />
  );
}
