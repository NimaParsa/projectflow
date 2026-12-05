import { DownloadOutlined, HistoryOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Drawer, Form, Input, Modal, Select, Space, Table, Tag, Timeline, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { commentsApi, sheetsApi, type CommentAction, type CommentItem, type CommentSheetDetail } from "../../api/comments";
import { revisionsApi } from "../../api/engineering";
import { useEngConfig } from "../../hooks/useEngineering";
import type { Project } from "../../api/resources";
import { useAuth } from "../../store/auth";
import { usePreferences } from "../../store/preferences";
import { formatDateTime } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";

export const RESOLUTION_COLOR: Record<string, string> = { open: "red", answered: "orange", resolved: "green", closed: "default", rejected: "purple" };

/** Actions offered for a comment (UI hint only; the backend enforces the rules). */
export function commentActions(c: CommentItem, can: (code: string) => boolean): CommentAction[] {
  const out: CommentAction[] = [];
  const s = c.resolution_status;
  if ((s === "open" || s === "answered") && can("comment.reply")) out.push("respond");
  if ((s === "open" || s === "answered") && can("comment.resolve")) out.push("resolve", "reject");
  if ((s === "resolved" || s === "rejected") && can("comment.resolve")) out.push("close");
  if (s !== "open" && can("comment.resolve")) out.push("reopen");
  return out;
}

export default function CommentSheetDrawer({ pid, project, sheetId, onClose }: { pid: string; project: Project; sheetId: string; onClose: () => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const me = useAuth((s) => s.user);
  const { lang, calendar } = usePreferences();
  const cfg = useEngConfig(pid);
  const can = (code: string) => project.my_permissions.includes(code);
  const key = ["comment-sheet", pid, sheetId];
  const { data: sheet } = useQuery({ queryKey: key, queryFn: () => sheetsApi.get(pid, sheetId) });
  const revs = useQuery({ queryKey: ["revisions", pid, sheet?.document.id], queryFn: () => revisionsApi.list(pid, sheet!.document.id), enabled: !!sheet });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<CommentItem | null>(null);
  const [acting, setActing] = useState<{ c: CommentItem; action: CommentAction } | null>(null);
  const [sheetAct, setSheetAct] = useState<"reopen" | "carry" | null>(null);
  const [historyOf, setHistoryOf] = useState<CommentItem | null>(null);
  const [form] = Form.useForm();
  const [actForm] = Form.useForm();
  const [sheetForm] = Form.useForm();
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const refresh = (d?: CommentSheetDetail) => {
    if (d && d.id === sheetId) qc.setQueryData(key, d); else void qc.invalidateQueries({ queryKey: key });
    void qc.invalidateQueries({ queryKey: ["comment-sheets", pid] });
    void qc.invalidateQueries({ queryKey: ["comments", pid] });
  };

  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => (editing ? commentsApi.update(pid, editing.id, v) : sheetsApi.addComment(pid, sheetId, v)),
    onSuccess: () => { refresh(); setAdding(false); setEditing(null); form.resetFields(); }, onError });
  const doAct = useMutation({ mutationFn: (v: { id: string; action: CommentAction; text: string }) => commentsApi.act(pid, v.id, v.action, v.text),
    onSuccess: () => { refresh(); setActing(null); actForm.resetFields(); }, onError });
  const closeSheet = useMutation({ mutationFn: () => sheetsApi.close(pid, sheetId), onSuccess: refresh, onError });
  const sheetOp = useMutation({
    mutationFn: (v: { text?: string; target?: string }) => (sheetAct === "reopen" ? sheetsApi.reopen(pid, sheetId, v.text ?? "") : sheetsApi.carryForward(pid, sheetId, v.target ?? "")),
    onSuccess: (d) => { refresh(d); setSheetAct(null); sheetForm.resetFields(); if (d.id !== sheetId) message.success(d.sheet_number); }, onError });
  const history = useQuery({ queryKey: ["comment-history", pid, historyOf?.id], queryFn: () => commentsApi.history(pid, historyOf!.id), enabled: !!historyOf });

  const open = sheet?.status === "open";
  const needsText = (a: CommentAction) => a === "respond" || a === "reject" || a === "reopen";
  const later = (revs.data ?? []).filter((r) => sheet && r.revision_sequence > (revs.data?.find((x) => x.id === sheet.document.revision_id)?.revision_sequence ?? 0));

  return (
    <Drawer open size={1000} onClose={onClose} title={sheet ? `${sheet.sheet_number}` : ""} destroyOnHidden
      extra={sheet && (
        <Space wrap>
          <Tag color={open ? "blue" : "default"}>{t(`cm.sheetStatuses.${sheet.status}`)}</Tag>
          {can("report.export") && <Button icon={<DownloadOutlined />} onClick={() => void downloadFile(sheetsApi.exportUrl(pid, sheetId), `${sheet.sheet_number}.xlsx`).catch(onError)}>{t("cm.export")}</Button>}
        </Space>)}>
      {sheet && (<>
        <Typography.Paragraph>
          {sheet.document.document_number} · {t("mdr.cols.revision")} {sheet.document.revision_code} · {t("cm.reviewer")}: {sheet.reviewer_company.name} · {t("cm.round")} {sheet.review_round}
          {sheet.transmittal ? ` · ${t("cm.transmittal")} ${sheet.transmittal.number}` : ""}
        </Typography.Paragraph>
        {sheet.remarks && <Typography.Paragraph type="secondary">{sheet.remarks}</Typography.Paragraph>}
        <Space wrap style={{ marginBottom: 12 }}>
          {open && can("comment.create") && <Button type="primary" onClick={() => setAdding(true)}>{t("cm.add")}</Button>}
          {open && can("comment.resolve") && <Button onClick={() => closeSheet.mutate()} loading={closeSheet.isPending}>{t("cm.closeSheet")}</Button>}
          {!open && can("comment.resolve") && <Button onClick={() => setSheetAct("reopen")}>{t("cm.reopenSheet")}</Button>}
          {can("comment.create") && sheet.counts.outstanding > 0 && later.length > 0 && <Button onClick={() => setSheetAct("carry")}>{t("cm.carry")}</Button>}
        </Space>
        <Table<CommentItem> rowKey="id" size="small" pagination={false} dataSource={sheet.comments} scroll={{ x: "max-content" }}
          columns={[
            { title: "#", dataIndex: "comment_number", width: 50 },
            { title: t("cm.text"), dataIndex: "comment_text", render: (v: string, c) => (
              <div style={{ whiteSpace: "pre-wrap", maxWidth: 360 }}>{v}{c.carried_from_label && <div><Typography.Text type="secondary">{t("cm.carriedFrom")}: {c.carried_from_label}</Typography.Text></div>}</div>) },
            { title: t("cm.priority"), dataIndex: "priority", render: (v: string) => t(`cm.priorities.${v}`) },
            { title: t("cm.page"), render: (_, c) => [c.page_number, c.drawing_reference].filter(Boolean).join(" / ") },
            { title: t("cm.response"), dataIndex: "response_text", render: (v: string) => <div style={{ whiteSpace: "pre-wrap", maxWidth: 300 }}>{v}</div> },
            { title: t("cm.status"), dataIndex: "resolution_status", render: (v: string) => <Tag color={RESOLUTION_COLOR[v]}>{t(`cm.statuses.${v}`)}</Tag> },
            { title: "", render: (_, c) => (
              <Space wrap size={4}>
                {open && commentActions(c, can).map((a) => <Button key={a} size="small" onClick={() => (needsText(a) ? setActing({ c, action: a }) : doAct.mutate({ id: c.id, action: a, text: "" }))}>{t(`cm.actions.${a}`)}</Button>)}
                {open && c.resolution_status === "open" && !c.responded_at && c.created_by?.id === me?.id && (
                  <Button size="small" onClick={() => { setEditing(c); form.setFieldsValue({ ...c }); }}>{t("common.edit")}</Button>)}
                <Button size="small" icon={<HistoryOutlined />} aria-label={t("cm.history")} onClick={() => setHistoryOf(c)} />
              </Space>) },
          ]} />
      </>)}

      <Modal open={adding || !!editing} title={editing ? t("cm.edit") : t("cm.add")} onCancel={() => { setAdding(false); setEditing(null); form.resetFields(); }}
        onOk={() => form.submit()} confirmLoading={save.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" initialValues={{ comment_type: "technical", priority: "medium" }} onFinish={(v) => save.mutate(v)}>
          <Form.Item name="comment_text" label={t("cm.text")} rules={[{ required: true, message: t("errors.required") }]}><Input.TextArea rows={4} /></Form.Item>
          <Space wrap align="start">
            <Form.Item name="comment_type" label={t("cm.type")} style={{ minWidth: 150 }}>
              <Select options={(["technical", "general", "editorial", "safety", "design", "other"] as const).map((x) => ({ value: x, label: t(`cm.types.${x}`) }))} />
            </Form.Item>
            <Form.Item name="priority" label={t("cm.priority")} style={{ minWidth: 130 }}>
              <Select options={(["low", "medium", "high", "critical"] as const).map((x) => ({ value: x, label: t(`cm.priorities.${x}`) }))} />
            </Form.Item>
            <Form.Item name="discipline" label={t("mdr.cols.discipline")} style={{ minWidth: 160 }}>
              <Select allowClear options={cfg.disciplines.map((d) => ({ value: d.id, label: d.code }))} />
            </Form.Item>
          </Space>
          <Space wrap align="start">
            <Form.Item name="page_number" label={t("cm.page")}><Input /></Form.Item>
            <Form.Item name="drawing_reference" label={t("cm.drawingRef")}><Input /></Form.Item>
          </Space>
        </Form>
      </Modal>

      <Modal open={!!acting} title={acting ? t(`cm.actions.${acting.action}`) : ""} onCancel={() => setActing(null)} onOk={() => actForm.submit()} confirmLoading={doAct.isPending} destroyOnHidden>
        <Form form={actForm} layout="vertical" onFinish={(v: { text: string }) => acting && doAct.mutate({ id: acting.c.id, action: acting.action, text: v.text })}>
          <Typography.Paragraph type="secondary" style={{ whiteSpace: "pre-wrap" }}>{acting?.c.comment_text}</Typography.Paragraph>
          <Form.Item name="text" label={acting?.action === "respond" ? t("cm.response") : t("cm.reason")} rules={[{ required: true, message: t("errors.required") }]}>
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal open={!!sheetAct} title={sheetAct === "reopen" ? t("cm.reopenSheet") : t("cm.carry")} onCancel={() => setSheetAct(null)} onOk={() => sheetForm.submit()}
        confirmLoading={sheetOp.isPending} destroyOnHidden>
        <Form form={sheetForm} layout="vertical" onFinish={(v) => sheetOp.mutate(v)}>
          {sheetAct === "reopen" ? (
            <Form.Item name="text" label={t("cm.reason")} rules={[{ required: true, message: t("errors.required") }]}><Input.TextArea rows={3} /></Form.Item>
          ) : (
            <Form.Item name="target" label={t("cm.target")} rules={[{ required: true, message: t("errors.required") }]}>
              <Select options={later.map((r) => ({ value: r.id, label: `${t("mdr.cols.revision")} ${r.revision_code}` }))} />
            </Form.Item>
          )}
        </Form>
      </Modal>

      <Modal open={!!historyOf} title={`${t("cm.history")} #${historyOf?.comment_number ?? ""}`} footer={null} onCancel={() => setHistoryOf(null)} destroyOnHidden>
        <Timeline items={(history.data ?? []).map((h) => ({
          children: `${formatDateTime(h.at, calendar, lang)} · ${h.actor?.name ?? ""} · ${h.action}${h.new_status ? ` → ${t(`cm.statuses.${h.new_status}`)}` : ""}${h.text ? ` — ${h.text}` : ""}`,
        }))} />
      </Modal>
    </Drawer>
  );
}
