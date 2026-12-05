import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal, Radio, Typography } from "antd";
import { useTranslation } from "react-i18next";

import { workflowApi, type WfTask } from "../../api/workflow";
import { apiErrorText } from "../../utils/errors";
import { resultColor, useResultLabel } from "../workflow/shared";

/** Complete a workflow task: choose one of the allowed decisions and add comments. */
export default function TaskActionModal({ task, onClose }: { task: WfTask | null; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm();
  const label = useResultLabel(task?.project.id);
  const done = useMutation({
    mutationFn: (v: { decision: string; comments?: string }) => workflowApi.complete(task!.project.id, task!.id, v.decision, v.comments ?? ""),
    onSuccess: () => { message.success(t("common.saved")); void qc.invalidateQueries(); onClose(); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  return (
    <Modal open={!!task} title={task ? `${task.step_name} — ${task.instance.entity}` : ""} onCancel={onClose} onOk={() => form.submit()}
      okText={t("wf.complete")} confirmLoading={done.isPending} destroyOnHidden>
      {task && (
        <Form form={form} layout="vertical" onFinish={(v) => done.mutate(v)}>
          <Typography.Paragraph type="secondary">{task.instance.workflow}</Typography.Paragraph>
          <Form.Item name="decision" label={t("wf.decision")} rules={[{ required: true, message: t("errors.required") }]}>
            <Radio.Group>
              {task.allowed_decisions.map((d) => <Radio.Button key={d} value={d} style={{ borderColor: resultColor(d) === "red" ? "#ff4d4f" : undefined }}>{label(d)}</Radio.Button>)}
            </Radio.Group>
          </Form.Item>
          <Form.Item name="comments" label={t("wf.comments")}><Input.TextArea rows={3} /></Form.Item>
        </Form>
      )}
    </Modal>
  );
}
