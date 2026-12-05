import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Empty, Form, Input, Modal, Select, Space, Steps, Table, Tag, Timeline, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { membersApi, rolesApi, type Project } from "../../api/resources";
import { workflowApi, type WfInstance, type WfTask } from "../../api/workflow";
import { hasPerm } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDateTime } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";
import TaskActionModal from "../tasks/TaskActionModal";
import { assigneeText, ResultTag, useResultLabel } from "./shared";

const STATUS_COLOR: Record<string, string> = { running: "processing", completed: "success", cancelled: "default" };

/** Workflow of one item (document revision or MR): diagram, tasks with actions, history; start/cancel for workflow.assign. */
export default function WorkflowPanel({ project, entityType, entityId, canStart = true }: { project: Project; entityType: string; entityId: string; canStart?: boolean }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const pid = project.id;
  const label = useResultLabel(pid);
  const { calendar, lang } = usePreferences();
  const canAssign = hasPerm(project, "workflow.assign");
  const [selected, setSelected] = useState<string | null>(null);
  const [acting, setActing] = useState<WfTask | null>(null);
  const [reassigning, setReassigning] = useState<WfTask | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [form] = Form.useForm();
  const list = useQuery({ queryKey: ["wf", "instances", pid, entityId], queryFn: () => workflowApi.instances(pid, { entity_type: entityType, entity_id: entityId }) });
  const current = selected ?? list.data?.results[0]?.id ?? null;
  const detail = useQuery({ queryKey: ["wf", "instance", pid, current], queryFn: () => workflowApi.instance(pid, current!), enabled: !!current });
  const members = useQuery({ queryKey: ["members", pid], queryFn: () => membersApi.list(pid), enabled: !!reassigning });
  const roles = useQuery({ queryKey: ["roles", pid], queryFn: () => rolesApi.list(pid), enabled: !!reassigning });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["wf"] });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const start = useMutation({ mutationFn: () => workflowApi.start(pid, { entity_type: entityType, entity_id: entityId }), onSuccess: (i) => { setSelected(i.id); refresh(); }, onError });
  const cancel = useMutation({ mutationFn: (reason: string) => workflowApi.cancel(pid, current!, reason), onSuccess: () => { setCancelling(false); refresh(); }, onError });
  const reassign = useMutation({
    mutationFn: (v: { user?: string; role?: string; reason?: string }) => workflowApi.reassign(pid, reassigning!.id, { user: v.user ?? null, role: v.role ?? null, reason: v.reason }),
    onSuccess: () => { setReassigning(null); form.resetFields(); refresh(); }, onError,
  });
  const inst: WfInstance | undefined = detail.data;
  const running = list.data?.results.some((i) => i.status === "running");

  return (
    <>
      <Space style={{ marginBottom: 12 }} wrap>
        {(list.data?.results.length ?? 0) > 1 && (
          <Select style={{ minWidth: 280 }} value={current} onChange={setSelected}
            options={list.data!.results.map((i) => ({ value: i.id, label: `${i.workflow.name} v${i.workflow.version} — ${t(`wf.status.${i.status}`)} — ${formatDateTime(i.started_at, calendar, lang)}` }))} />
        )}
        {canAssign && canStart && !running && <Button onClick={() => start.mutate()} loading={start.isPending}>{t("wf.start")}</Button>}
        {canAssign && inst?.status === "running" && <Button danger onClick={() => setCancelling(true)}>{t("wf.cancel")}</Button>}
      </Space>
      {!inst ? <Empty description={t("wf.noWorkflow")} /> : (
        <>
          <Card size="small" style={{ marginBottom: 16 }}
            title={<Space wrap>{inst.workflow.name}<Tag>{t("wf.version")} {inst.workflow.version}</Tag><Tag color={STATUS_COLOR[inst.status]}>{t(`wf.status.${inst.status}`)}</Tag>
              {inst.outcome && <>{t("wf.outcome")}: <ResultTag code={inst.outcome} label={label} /></>}</Space>}
            extra={<Typography.Text type="secondary">{t("wf.startedBy")}: {inst.started_by?.full_name || inst.started_by?.username || "—"} · {formatDateTime(inst.started_at, calendar, lang)}</Typography.Text>}>
            <Steps size="small" current={inst.steps.findIndex((s) => s.state === "current")}
              items={inst.steps.map((s) => ({ title: s.name, description: s.mode === "all" ? "∥" : undefined,
                status: s.state === "done" ? "finish" : s.state === "current" ? "process" : "wait" }))} />
          </Card>
          <Table<WfTask> rowKey="id" size="small" pagination={false} dataSource={inst.tasks ?? []} scroll={{ x: "max-content" }} style={{ marginBottom: 16 }}
            columns={[
              { title: t("wf.step"), render: (_, x) => `${x.step_name}${x.visit > 1 ? ` (${x.visit})` : ""}` },
              { title: t("wf.assignee"), render: (_, x) => assigneeText(x) },
              { title: t("wf.due"), render: (_, x) => <Space>{formatDateTime(x.due_date, calendar, lang)}{x.is_overdue && <Tag color="red">{t("wf.overdue")}</Tag>}</Space> },
              { title: t("common.active"), render: (_, x) => <Tag>{t(`wf.taskStatus.${x.status}`)}</Tag> },
              { title: t("wf.decision"), render: (_, x) => <ResultTag code={x.decision} label={label} /> },
              { title: t("wf.completedBy"), render: (_, x) => x.completed_by ? `${x.completed_by.full_name || x.completed_by.username} · ${formatDateTime(x.completed_at, calendar, lang)}` : "" },
              { title: t("wf.comments"), dataIndex: "comments", ellipsis: true },
              { title: "", render: (_, x) => <Space>
                {x.can_act && <Button type="primary" size="small" onClick={() => setActing({ ...x, project: { id: pid, project_code: project.project_code } })}>{t("wf.act")}</Button>}
                {canAssign && x.status === "open" && <Button size="small" onClick={() => setReassigning(x)}>{t("wf.reassign")}</Button>}
              </Space> },
            ]} />
          <Typography.Title level={5}>{t("wf.history")}</Typography.Title>
          <Timeline items={(inst.history ?? []).map((h) => ({
            children: <><b>{t(`wf.actions.${h.action}`, { defaultValue: h.action })}</b> {h.new_state && h.new_state !== "@end" ? `→ ${h.new_state}` : ""}
              {typeof h.metadata.decision === "string" && <> · {label(h.metadata.decision)}</>}{typeof h.metadata.result === "string" && <> · {label(h.metadata.result)}</>}
              {typeof h.metadata.reason === "string" && h.metadata.reason && <> · {h.metadata.reason}</>}
              <Typography.Text type="secondary"> — {h.actor?.full_name || h.actor?.username || "system"}, {formatDateTime(h.timestamp, calendar, lang)}</Typography.Text></>,
          }))} />
        </>
      )}
      <TaskActionModal task={acting} onClose={() => { setActing(null); refresh(); }} />
      <Modal open={!!reassigning} title={t("wf.reassign")} onCancel={() => setReassigning(null)} onOk={() => form.submit()} confirmLoading={reassign.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" onFinish={(v) => reassign.mutate(v)}>
          <Form.Item name="user" label={t("wf.user")}>
            <Select allowClear showSearch optionFilterProp="label" options={(members.data ?? []).filter((m) => m.is_active).map((m) => ({ value: m.user.id, label: `${m.user.full_name || m.user.username} — ${m.role.name}` }))} />
          </Form.Item>
          <Form.Item name="role" label={t("wf.role")}><Select allowClear options={(roles.data ?? []).map((r) => ({ value: r.id, label: r.name }))} /></Form.Item>
          <Form.Item name="reason" label={t("wf.reason")}><Input /></Form.Item>
        </Form>
      </Modal>
      <Modal open={cancelling} title={t("wf.cancel")} onCancel={() => setCancelling(false)} footer={null} destroyOnHidden>
        <Form layout="vertical" onFinish={(v: { reason: string }) => cancel.mutate(v.reason)}>
          <Form.Item name="reason" label={t("wf.reason")} rules={[{ required: true, message: t("errors.required") }]}><Input.TextArea rows={2} /></Form.Item>
          <Button danger htmlType="submit" loading={cancel.isPending}>{t("wf.cancel")}</Button>
        </Form>
      </Modal>
    </>
  );
}
