import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Select } from "antd";
import { useTranslation } from "react-i18next";

import { projectsApi, type Project } from "../../api/resources";
import { hasPerm } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";

export default function OverviewTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const canManage = hasPerm(project, "project.manage");
  const save = useMutation({
    mutationFn: (v: Partial<Project>) => projectsApi.update(project.id, v),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["projects"] }); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  return (
    <Form layout="vertical" style={{ maxWidth: 560 }} disabled={!canManage} initialValues={project} onFinish={(v) => save.mutate(v)}>
      <Form.Item label={t("project.code")}><Input value={project.project_code} disabled /></Form.Item>
      <Form.Item name="name" label={t("project.name")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
      <Form.Item name="description" label={t("project.description")}><Input.TextArea rows={3} /></Form.Item>
      <Form.Item name="status" label={t("project.status")}>
        <Select options={(["active", "on_hold", "completed", "archived"] as const).map((s) => ({ value: s, label: t(`project.statuses.${s}`) }))} />
      </Form.Item>
      <Form.Item name="timezone" label={t("project.timezone")}><Input /></Form.Item>
      {canManage && <Button type="primary" htmlType="submit" loading={save.isPending}>{t("common.save")}</Button>}
    </Form>
  );
}
