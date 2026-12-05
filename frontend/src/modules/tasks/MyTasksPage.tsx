import { useQuery } from "@tanstack/react-query";
import { Button, Segmented, Space, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { workflowApi, type WfTask } from "../../api/workflow";
import { useCurrentProjectId } from "../../store/project";
import { usePreferences } from "../../store/preferences";
import { formatDateTime } from "../../utils/date";
import { assigneeText, ResultTag, useResultLabel } from "../workflow/shared";
import TaskActionModal from "./TaskActionModal";

export default function MyTasksPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { calendar, lang } = usePreferences();
  const setProject = useCurrentProjectId((s) => s.setProjectId);
  const [mode, setMode] = useState<"open" | "completed">("open");
  const [acting, setActing] = useState<WfTask | null>(null);
  const { data = [], isLoading } = useQuery({ queryKey: ["my-tasks", mode], queryFn: () => workflowApi.myTasks(mode === "completed" ? "completed" : undefined) });
  const label = useResultLabel(data[0]?.project.id);
  const open = (task: WfTask) => { setProject(task.project.id); if (task.instance.link) navigate(task.instance.link); };

  return (
    <>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 16 }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("nav4.tasks")}</Typography.Title>
        <Segmented value={mode} onChange={(v) => setMode(v as "open" | "completed")} options={[{ value: "open", label: t("wf.myOpen") }, { value: "completed", label: t("wf.myDone") }]} />
      </Space>
      <Table<WfTask> rowKey="id" loading={isLoading} dataSource={data} pagination={{ pageSize: 50 }} scroll={{ x: "max-content" }} locale={{ emptyText: t("wf.noTasks") }}
        columns={[
          { title: t("wf.project"), render: (_, x) => x.project.project_code },
          { title: t("wf.entity"), render: (_, x) => <a onClick={() => open(x)}>{x.instance.entity}</a> },
          { title: t("wf.step"), dataIndex: "step_name" },
          { title: t("wf.assignee"), render: (_, x) => assigneeText(x) },
          { title: t("wf.due"), render: (_, x) => <Space>{formatDateTime(x.due_date, calendar, lang)}{x.is_overdue && <Tag color="red">{t("wf.overdue")}</Tag>}{x.escalated_at && <Tag color="volcano">{t("wf.escalated")}</Tag>}</Space> },
          ...(mode === "completed"
            ? [{ title: t("wf.decision"), render: (_: unknown, x: WfTask) => <ResultTag code={x.decision} label={label} /> }]
            : [{ title: "", render: (_: unknown, x: WfTask) => x.can_act && <Button type="primary" size="small" onClick={() => setActing(x)}>{t("wf.act")}</Button> }]),
        ]} />
      <TaskActionModal task={acting} onClose={() => setActing(null)} />
    </>
  );
}
