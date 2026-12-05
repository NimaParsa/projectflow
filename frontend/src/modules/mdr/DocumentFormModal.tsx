import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, DatePicker, Form, Input, InputNumber, Modal, Select, Space } from "antd";
import type { Dayjs } from "dayjs";
import { useTranslation } from "react-i18next";

import { docsApi } from "../../api/engineering";
import { useEngConfig } from "../../hooks/useEngineering";
import { apiErrorText } from "../../utils/errors";

type Cfg = ReturnType<typeof useEngConfig>;
interface FormValues {
  title: string; discipline: string; document_type: string; package?: string; originator_company: string; responsible_company: string;
  planned_date?: Dayjs; forecast_date?: Dayjs; document_priority?: string; document_weight?: number; document_number?: string; revision_code?: string;
}
const fmt = (d?: Dayjs) => d?.format("YYYY-MM-DD");

export default function DocumentFormModal({ pid, open, onClose, cfg, onCreated }: { pid: string; open: boolean; onClose: () => void; cfg: Cfg; onCreated?: (id: string) => void }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<FormValues>();
  const disciplineId = Form.useWatch("discipline", form);

  const create = useMutation({
    mutationFn: (v: FormValues) => docsApi.create(pid, {
      ...v, planned_date: fmt(v.planned_date), forecast_date: fmt(v.forecast_date),
      document_number: v.document_number?.trim() || undefined, revision_code: v.revision_code?.trim() || undefined,
    }),
    onSuccess: (doc) => {
      void qc.invalidateQueries({ queryKey: ["documents", pid] });
      message.success(`${t("common.saved")} ${doc.document_number}`);
      form.resetFields();
      onClose();
      onCreated?.(doc.id);
    },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });

  const typeOptions = cfg.types.filter((x) => x.is_active && (!x.discipline || !disciplineId || x.discipline === disciplineId));
  const companyOptions = cfg.companies.filter((c) => c.is_active).map((c) => ({ value: c.company, label: `${c.company_detail.company_code} — ${c.company_detail.name}` }));
  const required = [{ required: true, message: t("errors.required") }];

  return (
    <Modal open={open} title={t("mdr.newDoc")} onCancel={onClose} onOk={() => form.submit()} confirmLoading={create.isPending} destroyOnHidden width={680}>
      <Form form={form} layout="vertical" initialValues={{ document_priority: "normal" }} onFinish={(v) => create.mutate(v)}>
        <Form.Item name="title" label={t("mdr.cols.title")} rules={required}><Input /></Form.Item>
        <Space style={{ display: "flex" }} align="start" wrap>
          <Form.Item name="discipline" label={t("mdr.cols.discipline")} rules={required} style={{ minWidth: 220 }}>
            <Select showSearch optionFilterProp="label" options={cfg.disciplines.filter((d) => d.is_active).map((d) => ({ value: d.id, label: `${d.code} — ${d.name}` }))} />
          </Form.Item>
          <Form.Item name="document_type" label={t("mdr.cols.document_type")} rules={required} style={{ minWidth: 260 }}>
            <Select showSearch optionFilterProp="label" options={typeOptions.map((x) => ({ value: x.id, label: `${x.code} — ${x.name}` }))} />
          </Form.Item>
        </Space>
        <Space style={{ display: "flex" }} align="start" wrap>
          <Form.Item name="originator_company" label={t("mdr.cols.originator")} rules={required} style={{ minWidth: 260 }}><Select showSearch optionFilterProp="label" options={companyOptions} /></Form.Item>
          <Form.Item name="responsible_company" label={t("mdr.cols.responsible")} rules={required} style={{ minWidth: 260 }}><Select showSearch optionFilterProp="label" options={companyOptions} /></Form.Item>
        </Space>
        <Space style={{ display: "flex" }} align="start" wrap>
          <Form.Item name="package" label={t("mdr.cols.package")} style={{ minWidth: 200 }}>
            <Select allowClear options={cfg.packages.filter((p) => p.is_active).map((p) => ({ value: p.id, label: `${p.code} — ${p.name}` }))} />
          </Form.Item>
          <Form.Item name="planned_date" label={t("mdr.cols.planned")}><DatePicker /></Form.Item>
          <Form.Item name="forecast_date" label={t("mdr.cols.forecast")}><DatePicker /></Form.Item>
        </Space>
        <Space style={{ display: "flex" }} align="start" wrap>
          <Form.Item name="document_priority" label={t("mdr.cols.priority")} style={{ minWidth: 140 }}>
            <Select options={(["low", "normal", "high", "critical"] as const).map((p) => ({ value: p, label: t(`mdr.priorities.${p}`) }))} />
          </Form.Item>
          <Form.Item name="document_weight" label={t("mdr.cols.weight")}><InputNumber min={0} step={0.5} /></Form.Item>
          <Form.Item name="document_number" label={t("mdr.cols.document_number")}><Input placeholder={t("mdr.autoNumber")} style={{ minWidth: 260 }} /></Form.Item>
          <Form.Item name="revision_code" label={t("doc.revisionCode")}><Input style={{ width: 120 }} /></Form.Item>
        </Space>
      </Form>
    </Modal>
  );
}
