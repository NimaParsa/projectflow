import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, DatePicker, Form, Input, Modal, Select, Space, Table, Tag } from "antd";
import type { Dayjs } from "dayjs";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { sheetsApi, type CommentSheet } from "../../api/comments";
import { revisionsApi, type Doc } from "../../api/engineering";
import type { Project } from "../../api/resources";
import { transmittalsApi } from "../../api/transmittals";
import { useEngConfig } from "../../hooks/useEngineering";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";
import CommentSheetDrawer from "./CommentSheetDrawer";

/** Comment sheets of one document, per revision (Document page → Comments tab). */
export default function DocumentCommentsTab({ pid, project, doc }: { pid: string; project: Project; doc: Doc }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { lang, calendar } = usePreferences();
  const cfg = useEngConfig(pid);
  const revs = useQuery({ queryKey: ["revisions", pid, doc.id], queryFn: () => revisionsApi.list(pid, doc.id) });
  const [revId, setRevId] = useState<string | undefined>();
  const current = revId ?? doc.current_revision?.id;
  const sheets = useQuery({ queryKey: ["comment-sheets", pid, doc.id, current], enabled: !!current,
    queryFn: () => sheetsApi.list(pid, { document_revision: current, page_size: 100 }) });
  const trs = useQuery({ queryKey: ["transmittals", pid, "doc", doc.id], queryFn: () => transmittalsApi.list(pid, { document: doc.id, page_size: 100 }) });
  const [creating, setCreating] = useState(false);
  const [openSheet, setOpenSheet] = useState<string | null>(null);
  const [form] = Form.useForm();
  const create = useMutation({
    mutationFn: (v: { reviewer_company: string; transmittal?: string; due_date?: Dayjs | null; remarks?: string }) =>
      sheetsApi.create(pid, { ...v, document_revision: current, due_date: v.due_date ? v.due_date.format("YYYY-MM-DD") : null }),
    onSuccess: (s) => { void qc.invalidateQueries({ queryKey: ["comment-sheets", pid] }); setCreating(false); form.resetFields(); setOpenSheet(s.id); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  const issuedTrs = (trs.data?.results ?? []).filter((x) => ["sent", "received", "closed"].includes(x.status));

  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        <Select value={current} onChange={setRevId} style={{ minWidth: 180 }} aria-label={t("mdr.cols.revision")}
          options={(revs.data ?? []).map((r) => ({ value: r.id, label: `${t("doc.revisionFor")} ${r.revision_code}` }))} />
        {project.my_permissions.includes("comment.create") && current && <Button type="primary" onClick={() => setCreating(true)}>{t("cm.newSheet")}</Button>}
      </Space>
      <Table<CommentSheet> rowKey="id" size="small" pagination={false} loading={sheets.isLoading} dataSource={sheets.data?.results ?? []}
        locale={{ emptyText: t("cm.noSheets") }} scroll={{ x: "max-content" }}
        columns={[
          { title: t("cm.sheet"), dataIndex: "sheet_number", render: (v: string, s) => <a onClick={() => setOpenSheet(s.id)}>{v}</a> },
          { title: t("cm.reviewer"), render: (_, s) => s.reviewer_company.name },
          { title: t("cm.round"), dataIndex: "review_round" },
          { title: t("cm.transmittal"), render: (_, s) => s.transmittal?.number ?? "" },
          { title: t("cm.counts"), render: (_, s) => `${s.counts.outstanding} / ${s.counts.total}` },
          { title: t("tr.dueDate"), dataIndex: "due_date", render: (v: string | null) => formatDate(v, calendar, lang) },
          { title: t("cm.status"), dataIndex: "status", render: (v: string) => <Tag color={v === "open" ? "blue" : "default"}>{t(`cm.sheetStatuses.${v}`)}</Tag> },
        ]} />
      <Modal open={creating} title={t("cm.newSheet")} onCancel={() => setCreating(false)} onOk={() => form.submit()} confirmLoading={create.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" onFinish={(v) => create.mutate(v)}>
          <Form.Item name="reviewer_company" label={t("cm.reviewer")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select showSearch optionFilterProp="label" options={cfg.companies.filter((c) => c.is_active).map((c) => ({ value: c.company, label: `${c.company_detail.company_code} — ${c.company_detail.name}` }))} />
          </Form.Item>
          <Form.Item name="transmittal" label={t("cm.transmittal")}>
            <Select allowClear options={issuedTrs.map((x) => ({ value: x.id, label: x.transmittal_number }))} />
          </Form.Item>
          <Form.Item name="due_date" label={t("tr.dueDate")}><DatePicker /></Form.Item>
          <Form.Item name="remarks" label={t("tr.message")}><Input.TextArea rows={2} /></Form.Item>
        </Form>
      </Modal>
      {openSheet && <CommentSheetDrawer pid={pid} project={project} sheetId={openSheet} onClose={() => setOpenSheet(null)} />}
    </>
  );
}
