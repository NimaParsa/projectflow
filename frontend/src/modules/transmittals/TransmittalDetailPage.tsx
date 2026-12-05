import { DeleteOutlined, FilePdfOutlined, PaperClipOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Descriptions, Form, Input, Modal, Popconfirm, Space, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";

import { attachmentsApi } from "../../api/engineering";
import { transmittalsApi, type TransmittalDetail, type TransmittalItem } from "../../api/transmittals";
import { useCurrentProject } from "../../hooks/useProjects";
import { usePreferences } from "../../store/preferences";
import { formatDate, formatDateTime } from "../../utils/date";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import { STATUS_COLOR } from "./shared";

type Act = "ready" | "to-draft" | "send" | "register" | "acknowledge" | "close" | "cancel";

/** Which lifecycle actions the UI offers (the backend re-checks everything). */
export function availableActions(tr: TransmittalDetail, can: (code: string) => boolean): Act[] {
  const out: Act[] = [];
  const editable = tr.status === "draft" || tr.status === "ready";
  if (tr.status === "draft" && can("transmittal.create")) out.push("ready");
  if (tr.status === "ready" && can("transmittal.create")) out.push("to-draft");
  if (editable && tr.transmittal_type !== "incoming" && can("transmittal.send")) out.push("send");
  if (editable && tr.transmittal_type === "incoming" && can("transmittal.receive")) out.push("register");
  if (tr.status === "sent" && can("transmittal.receive")) out.push("acknowledge");
  if (tr.status === "received" && can("transmittal.close")) out.push("close");
  if ((editable && can("transmittal.create")) || (tr.status === "sent" && can("transmittal.close"))) out.push("cancel");
  return out;
}

export default function TransmittalDetailPage() {
  const { t } = useTranslation();
  const { message, modal } = App.useApp();
  const { trId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const project = useCurrentProject();
  const pid = project?.id;
  const { lang, calendar } = usePreferences();
  const canCode = (code: string) => !!project?.my_permissions.includes(code);
  const key = ["transmittal", pid, trId];
  const { data: tr, isLoading, isError } = useQuery({ queryKey: key, queryFn: () => transmittalsApi.get(pid as string, trId as string), enabled: !!pid && !!trId });
  const { data: files } = useQuery({ queryKey: ["transmittal-files", pid, trId], queryFn: () => transmittalsApi.files(pid as string, trId as string), enabled: !!pid && !!trId });
  const [reasonFor, setReasonFor] = useState<"cancel" | "acknowledge" | null>(null);
  const [respondTo, setRespondTo] = useState<TransmittalItem | null>(null);
  const [reasonForm] = Form.useForm();
  const [respForm] = Form.useForm();
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const refresh = (d?: TransmittalDetail) => { if (d) qc.setQueryData(key, d); void qc.invalidateQueries({ queryKey: ["transmittals", pid] }); };

  const act = useMutation({ mutationFn: (v: { action: Act; body?: Record<string, unknown> }) => transmittalsApi.action(pid as string, trId as string, v.action, v.body),
    onSuccess: (d) => { refresh(d); setReasonFor(null); reasonForm.resetFields(); }, onError });
  const removeItem = useMutation({ mutationFn: (id: string) => transmittalsApi.removeItem(pid as string, trId as string, id), onSuccess: refresh, onError });
  const respond = useMutation({ mutationFn: (v: { response_code: string; response_note: string }) => transmittalsApi.respondItem(pid as string, trId as string, respondTo!.id, v),
    onSuccess: (d) => { refresh(d); setRespondTo(null); respForm.resetFields(); }, onError });
  const del = useMutation({ mutationFn: () => transmittalsApi.remove(pid as string, trId as string),
    onSuccess: () => { refresh(); navigate("/transmittals"); }, onError });

  if (!pid || isLoading) return null;
  if (isError || !tr) return <Typography.Text type="danger">{t("common.notFound")}</Typography.Text>;
  const editable = tr.status === "draft" || tr.status === "ready";
  const issued = tr.status === "sent" || tr.status === "received" || tr.status === "closed";

  const run = (a: Act) => {
    if (a === "cancel" || a === "acknowledge") { setReasonFor(a); return; }
    if (a === "send") { modal.confirm({ title: t("tr.sendConfirm"), onOk: () => act.mutateAsync({ action: a }) }); return; }
    act.mutate({ action: a });
  };

  return (
    <>
      <Link to="/transmittals">← {t("tr.back")}</Link>
      <Space align="center" style={{ display: "flex", margin: "8px 0 16px" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{tr.transmittal_number || t("tr.statuses.draft")}</Typography.Title>
        <Tag color={STATUS_COLOR[tr.status]}>{t(`tr.statuses.${tr.status}`)}</Tag>
        <Tag>{t(`tr.types.${tr.transmittal_type}`)}</Tag>
      </Space>
      <Space wrap style={{ marginBottom: 16 }}>
        {availableActions(tr, canCode).map((a) => (
          <Button key={a} type={a === "send" || a === "register" ? "primary" : "default"} danger={a === "cancel"} loading={act.isPending && act.variables?.action === a}
            onClick={() => run(a)}>{t(`tr.actions.${a}`)}</Button>))}
        <Button icon={<FilePdfOutlined />} onClick={() => void downloadFile(transmittalsApi.pdfUrl(pid, tr.id), `${tr.transmittal_number || "draft"}.pdf`).catch(onError)}>{t("tr.pdf")}</Button>
        {tr.status === "draft" && canCode("transmittal.create") && (
          <Popconfirm title={t("tr.deleteConfirm")} onConfirm={() => del.mutate()}><Button danger icon={<DeleteOutlined />}>{t("tr.delete")}</Button></Popconfirm>)}
      </Space>
      {issued && <Alert type="info" showIcon title={t("tr.frozen")} style={{ marginBottom: 16 }} />}
      <Descriptions size="small" bordered column={{ xs: 1, md: 2 }} style={{ marginBottom: 16 }} items={[
        { key: "s", label: t("tr.sender"), children: `${tr.sender_company.company_code} — ${tr.sender_company.name}` },
        { key: "r", label: t("tr.recipient"), children: `${tr.recipient_company.company_code} — ${tr.recipient_company.name}` },
        { key: "su", label: t("tr.senderUser"), children: tr.sender_user?.name ?? "—" },
        { key: "ru", label: t("tr.recipientUser"), children: tr.recipient_user?.name ?? "—" },
        { key: "p", label: t("tr.purpose"), children: tr.purpose.name },
        { key: "d", label: t("tr.discipline"), children: tr.discipline?.name ?? "—" },
        { key: "a", label: t("tr.attention"), children: tr.attention || "—" },
        { key: "i", label: t("tr.issueDate"), children: formatDate(tr.issue_date, calendar, lang) || "—" },
        { key: "due", label: t("tr.dueDate"), children: formatDate(tr.response_due_date, calendar, lang) || "—" },
        { key: "rv", label: t("tr.revision"), children: `${tr.revision_code} — ${tr.revision_issue}` },
        { key: "sa", label: t("tr.sentAt"), children: formatDateTime(tr.sent_at, calendar, lang) || "—" },
        { key: "ra", label: t("tr.receivedAt"), children: tr.received_at ? `${formatDateTime(tr.received_at, calendar, lang)} · ${tr.received_by?.name ?? ""}` : "—" },
        { key: "j", label: t("tr.subject"), children: tr.subject, span: 2 },
        { key: "m", label: t("tr.message"), children: <span style={{ whiteSpace: "pre-wrap" }}>{tr.message || "—"}</span>, span: 2 },
        ...(tr.receipt_note ? [{ key: "rn", label: t("tr.receiptNote"), children: tr.receipt_note, span: 2 }] : []),
        ...(tr.cancel_reason ? [{ key: "cr", label: t("tr.cancelReason"), children: tr.cancel_reason, span: 2 }] : []),
      ]} />

      <Typography.Title level={5}>{t("tr.documents")} ({tr.items.length})</Typography.Title>
      <Table<TransmittalItem> rowKey="id" size="small" pagination={false} dataSource={tr.items} scroll={{ x: "max-content" }} style={{ marginBottom: 16 }}
        columns={[
          { title: "#", dataIndex: "sequence" },
          { title: t("mdr.cols.document_number"), render: (_, i) => <Link to={`/mdr/${i.document.id}`}>{i.document.document_number}</Link> },
          { title: t("mdr.cols.title"), render: (_, i) => i.document.title, ellipsis: true },
          { title: t("mdr.cols.revision"), render: (_, i) => i.revision.revision_code },
          { title: t("mdr.cols.status"), render: (_, i) => i.revision.status },
          { title: t("tr.dueDate"), dataIndex: "response_due_date", render: (v: string | null) => formatDate(v, calendar, lang) },
          { title: t("tr4.files"), render: (_, i) => (
            <Space direction="vertical" size={0}>
              {((Array.isArray(files) ? files : []).find((f) => f.item === i.id)?.attachments ?? []).map((a) => (
                <a key={a.id} onClick={() => void downloadFile(attachmentsApi.downloadUrl(pid, a.id), a.original_filename).catch(onError)}><PaperClipOutlined /> {a.original_filename}</a>
              ))}
            </Space>) },
          { title: t("tr.response"), render: (_, i) => (i.response_code ? <span><Tag>{i.response_code}</Tag>{i.response_note}</span> : "") },
          { title: "", render: (_, i) => (
            <Space>
              {editable && canCode("transmittal.create") && <Button size="small" danger onClick={() => removeItem.mutate(i.id)}>{t("tr.removeItem")}</Button>}
              {(tr.status === "sent" || tr.status === "received") && canCode("transmittal.receive") && <Button size="small" onClick={() => setRespondTo(i)}>{t("tr.record")}</Button>}
            </Space>) },
        ]} />

      {tr.copies.length > 0 && (<>
        <Typography.Title level={5}>{t("tr.copies")}</Typography.Title>
        <ul>{tr.copies.map((c) => <li key={c.id}>{c.company.company_code} — {c.company.name} ({t(`tr.methods.${c.method}`)})</li>)}</ul>
      </>)}
      {tr.comment_sheets.length > 0 && (<>
        <Typography.Title level={5}>{t("tr.commentSheets")}</Typography.Title>
        <ul>{tr.comment_sheets.map((s) => <li key={s.id}>{s.sheet_number} ({t(`cm.sheetStatuses.${s.status}`)})</li>)}</ul>
      </>)}

      <Modal open={!!reasonFor} title={reasonFor ? t(`tr.actions.${reasonFor}`) : ""} onCancel={() => setReasonFor(null)} onOk={() => reasonForm.submit()}
        confirmLoading={act.isPending} destroyOnHidden>
        <Form form={reasonForm} layout="vertical" onFinish={(v: { text?: string }) => reasonFor && act.mutate({ action: reasonFor,
          body: reasonFor === "cancel" ? { reason: v.text ?? "" } : { note: v.text ?? "" } })}>
          <Form.Item name="text" label={reasonFor === "cancel" ? t("tr.cancelReason") : t("tr.receiptNote")}
            rules={reasonFor === "cancel" && tr.status === "sent" ? [{ required: true, message: t("errors.required") }] : []}>
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal open={!!respondTo} title={`${t("tr.record")} — ${respondTo?.document.document_number ?? ""}`} onCancel={() => setRespondTo(null)}
        onOk={() => respForm.submit()} confirmLoading={respond.isPending} destroyOnHidden>
        <Form form={respForm} layout="vertical" initialValues={{ response_code: respondTo?.response_code, response_note: respondTo?.response_note }}
          onFinish={(v: { response_code: string; response_note?: string }) => respond.mutate({ response_code: v.response_code, response_note: v.response_note ?? "" })}>
          <Form.Item name="response_code" label={t("tr.responseCode")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="response_note" label={t("tr.responseNote")}><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}
