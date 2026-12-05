import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, DatePicker, Descriptions, Form, Input, List, Modal, Select, Space, Steps, Table, Tag, Typography } from "antd";
import type { Dayjs } from "dayjs";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { docsApi, type Doc } from "../../api/engineering";
import { membersApi } from "../../api/resources";
import { purposesApi, transmittalsApi, type Suggestion } from "../../api/transmittals";
import { useEngConfig } from "../../hooks/useEngineering";
import { useAuth } from "../../store/auth";
import { apiErrorText } from "../../utils/errors";

type Method = "official" | "copy" | "information";
interface CopyRow { company: string; label: string; method: Method }
interface Header {
  transmittal_type: "outgoing" | "incoming" | "internal"; sender_company?: string; recipient_company?: string; sender_user?: string; recipient_user?: string;
  attention?: string; purpose?: string; discipline?: string; subject?: string; transmittal_number?: string; issue_date?: Dayjs | null; response_due_date?: Dayjs | null;
}

const day = (v?: Dayjs | null) => (v ? v.format("YYYY-MM-DD") : null);

export default function TransmittalWizard({ pid, onClose, initialDocs = [] }: { pid: string; onClose: () => void; initialDocs?: Doc[] }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useAuth((s) => s.user);
  const cfg = useEngConfig(pid);
  const [form] = Form.useForm<Header>();
  const [step, setStep] = useState(0);
  const [header, setHeader] = useState<Header>({ transmittal_type: "outgoing" });
  const [selected, setSelected] = useState<Record<string, Doc>>(Object.fromEntries(initialDocs.map((d) => [d.id, d])));
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [remarks, setRemarks] = useState("");
  const [copies, setCopies] = useState<CopyRow[]>([]);
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null);

  const purposes = useQuery({ queryKey: ["purposes", pid], queryFn: () => purposesApi.list(pid) });
  const members = useQuery({ queryKey: ["members", pid], queryFn: () => membersApi.list(pid) });
  const docs = useQuery({ queryKey: ["documents", pid, "pick", q, page], queryFn: () => docsApi.list(pid, { q: q || undefined, page, page_size: 20 }),
    enabled: step === 1, placeholderData: keepPreviousData });
  const myCompanies = useMemo(() => new Set((members.data ?? []).filter((m) => m.user.id === me?.id && m.is_active).map((m) => m.company.id)), [members.data, me?.id]);
  const companies = cfg.companies.filter((c) => c.is_active).map((c) => ({ value: c.company, label: `${c.company_detail.company_code} — ${c.company_detail.name}` }));
  const companyLabel = (id?: string) => companies.find((c) => c.value === id)?.label ?? "";
  const usersOf = (company?: string) => (members.data ?? []).filter((m) => m.company.id === company && m.is_active)
    .map((m) => ({ value: m.user.id, label: m.user.full_name || m.user.username }));
  const values = Form.useWatch([], form) as Header | undefined;
  const isIncoming = (values?.transmittal_type ?? header.transmittal_type) === "incoming";

  const save = useMutation({
    mutationFn: async () => {
      const body = { ...header, issue_date: day(header.issue_date), response_due_date: day(header.response_due_date), message: remarks,
        transmittal_number: header.transmittal_number?.trim() || undefined };
      const created = await transmittalsApi.create(pid, body);
      const revs = Object.values(selected).filter((d) => d.current_revision).map((d) => ({ document_revision: d.current_revision!.id }));
      if (revs.length) await transmittalsApi.addItems(pid, created.id, revs);
      if (copies.length) await transmittalsApi.setCopies(pid, created.id, copies.map((c) => ({ company: c.company, method: c.method })));
      return created;
    },
    onSuccess: (created) => { void qc.invalidateQueries({ queryKey: ["transmittals", pid] }); onClose(); navigate(`/transmittals/${created.id}`); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });

  const suggest = useMutation({
    mutationFn: () => transmittalsApi.suggest(pid, Object.values(selected).map((d) => d.current_revision?.id).filter((x): x is string => !!x),
      [header.sender_company, header.recipient_company].filter((x): x is string => !!x)),
    onSuccess: setSuggestions,
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });

  const next = async () => {
    if (step === 0) {
      const v = await form.validateFields();
      setHeader({ ...header, ...v });
    }
    setStep(step + 1);
  };

  const headerStep = (
    <Form form={form} layout="vertical" initialValues={header} onValuesChange={(changed: Partial<Header>) => {
      if (changed.sender_company && !isIncoming && myCompanies.has(changed.sender_company)) form.setFieldValue("sender_user", me?.id);
    }}>
      <Space wrap align="start">
        <Form.Item name="transmittal_type" label={t("tr.type")} style={{ minWidth: 160 }}>
          <Select options={(["outgoing", "incoming", "internal"] as const).map((x) => ({ value: x, label: t(`tr.types.${x}`) }))} />
        </Form.Item>
        <Form.Item name="purpose" label={t("tr.purpose")} rules={[{ required: true, message: t("errors.required") }]} style={{ minWidth: 220 }}>
          <Select options={(purposes.data ?? []).filter((p) => p.is_active).map((p) => ({ value: p.id, label: `${p.code} — ${p.name}` }))} />
        </Form.Item>
        <Form.Item name="discipline" label={t("tr.discipline")} style={{ minWidth: 200 }}>
          <Select allowClear options={cfg.disciplines.filter((d) => d.is_active).map((d) => ({ value: d.id, label: `${d.code} — ${d.name}` }))} />
        </Form.Item>
      </Space>
      <Space wrap align="start">
        <Form.Item name="sender_company" label={t("tr.sender")} rules={[{ required: true, message: t("errors.required") }]} style={{ minWidth: 260 }}>
          <Select showSearch optionFilterProp="label" options={companies} />
        </Form.Item>
        <Form.Item name="sender_user" label={t("tr.senderUser")} style={{ minWidth: 220 }}>
          <Select allowClear showSearch optionFilterProp="label" options={usersOf(values?.sender_company)} />
        </Form.Item>
      </Space>
      <Space wrap align="start">
        <Form.Item name="recipient_company" label={t("tr.recipient")} rules={[{ required: true, message: t("errors.required") }]} style={{ minWidth: 260 }}>
          <Select showSearch optionFilterProp="label" options={companies} />
        </Form.Item>
        <Form.Item name="recipient_user" label={t("tr.recipientUser")} style={{ minWidth: 220 }}>
          <Select allowClear showSearch optionFilterProp="label" options={usersOf(values?.recipient_company)} />
        </Form.Item>
        <Form.Item name="attention" label={t("tr.attention")} style={{ minWidth: 200 }}><Input /></Form.Item>
      </Space>
      <Form.Item name="subject" label={t("tr.subject")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
      <Space wrap align="start">
        <Form.Item name="transmittal_number" label={t("tr.manualNumber")} rules={isIncoming ? [{ required: true, message: t("errors.required") }] : []}
          extra={isIncoming ? undefined : t("tr.draftNumber")} style={{ minWidth: 240 }}><Input /></Form.Item>
        <Form.Item name="issue_date" label={t("tr.issueDate")}><DatePicker /></Form.Item>
        <Form.Item name="response_due_date" label={t("tr.dueDate")}><DatePicker /></Form.Item>
      </Space>
    </Form>
  );

  const docsStep = (
    <>
      <Typography.Paragraph type="secondary">{t("tr.pickDocs")}</Typography.Paragraph>
      <Input.Search allowClear placeholder={t("mdr.search")} style={{ maxWidth: 320, marginBottom: 8 }} onSearch={(v) => { setQ(v.trim()); setPage(1); }} />
      <Table<Doc> rowKey="id" size="small" loading={docs.isFetching} dataSource={docs.data?.results ?? []} scroll={{ x: "max-content" }}
        pagination={{ current: page, pageSize: 20, total: docs.data?.count ?? 0, showSizeChanger: false, onChange: setPage }}
        rowSelection={{
          selectedRowKeys: Object.keys(selected), preserveSelectedRowKeys: true,
          getCheckboxProps: (d) => ({ disabled: !d.current_revision || d.lifecycle_status === "cancelled" }),
          onChange: (keys, rows) => setSelected((prev) => {
            const out: Record<string, Doc> = {};
            for (const k of keys) out[String(k)] = prev[String(k)] ?? rows.find((r) => r?.id === k)!;
            return out;
          }),
        }}
        columns={[
          { title: t("mdr.cols.document_number"), dataIndex: "document_number" },
          { title: t("mdr.cols.title"), dataIndex: "title", ellipsis: true },
          { title: t("mdr.cols.revision"), render: (_, d) => d.current_revision?.revision_code },
          { title: t("mdr.cols.status"), render: (_, d) => (d.current_status ? <Tag color={d.current_status.color}>{d.current_status.code}</Tag> : null) },
        ]} />
      <Typography.Text strong>{Object.keys(selected).length} {t("tr.items")}</Typography.Text>
    </>
  );

  const addCopy = (company: string, method: Method) => setCopies((prev) => (prev.some((c) => c.company === company) ? prev : [...prev, { company, label: companyLabel(company), method }]));
  const messageStep = (
    <>
      <Form layout="vertical">
        <Form.Item label={t("tr.message")}><Input.TextArea rows={4} value={remarks} onChange={(e) => setRemarks(e.target.value)} /></Form.Item>
      </Form>
      <Space style={{ marginBottom: 8 }} wrap>
        <Typography.Text strong>{t("tr.copies")}</Typography.Text>
        <Button size="small" onClick={() => suggest.mutate()} loading={suggest.isPending} disabled={!Object.keys(selected).length}>{t("tr.suggest")}</Button>
        <Select size="small" style={{ minWidth: 240 }} placeholder="+" value={null as unknown as string}
          options={companies.filter((c) => c.value !== header.sender_company && c.value !== header.recipient_company)}
          onChange={(v: string) => addCopy(v, "copy")} />
      </Space>
      {suggestions && suggestions.length === 0 && <Alert type="info" showIcon title={t("tr.noSuggestions")} style={{ marginBottom: 8 }} />}
      {suggestions && suggestions.length > 0 && (
        <List size="small" bordered style={{ marginBottom: 8 }} dataSource={suggestions} renderItem={(s) => (
          <List.Item actions={[<Button key="add" size="small" onClick={() => addCopy(s.company.id, s.method)}>+</Button>]}>
            {s.company.code} — {s.company.name} · <Tag>{t(`tr.methods.${s.method}`)}</Tag> {s.documents.length} {t("tr.items")}
          </List.Item>)} />
      )}
      <Table<CopyRow> rowKey="company" size="small" pagination={false} dataSource={copies} columns={[
        { title: t("tr.recipient"), dataIndex: "label" },
        { title: t("ts.method"), render: (_, c) => (
          <Select size="small" value={c.method} style={{ minWidth: 150 }} onChange={(m: Method) => setCopies((prev) => prev.map((x) => (x.company === c.company ? { ...x, method: m } : x)))}
            options={(["official", "copy", "information"] as const).map((m) => ({ value: m, label: t(`tr.methods.${m}`) }))} />) },
        { title: "", render: (_, c) => <Button size="small" danger onClick={() => setCopies((prev) => prev.filter((x) => x.company !== c.company))}>{t("tr.removeItem")}</Button> },
      ]} />
    </>
  );

  const reviewStep = (
    <>
      <Descriptions size="small" bordered column={1} items={[
        { key: "t", label: t("tr.type"), children: t(`tr.types.${header.transmittal_type}`) },
        { key: "s", label: t("tr.sender"), children: companyLabel(header.sender_company) },
        { key: "r", label: t("tr.recipient"), children: companyLabel(header.recipient_company) },
        { key: "p", label: t("tr.purpose"), children: purposes.data?.find((p) => p.id === header.purpose)?.name },
        { key: "j", label: t("tr.subject"), children: header.subject },
        { key: "n", label: t("tr.number"), children: header.transmittal_number || t("tr.draftNumber") },
        { key: "d", label: t("tr.documents"), children: Object.values(selected).map((d) => `${d.document_number} (${d.current_revision?.revision_code ?? ""})`).join("، ") || "—" },
        { key: "c", label: t("tr.copies"), children: copies.map((c) => `${c.label} (${t(`tr.methods.${c.method}`)})`).join("، ") || "—" },
      ]} />
    </>
  );

  const steps = [headerStep, docsStep, messageStep, reviewStep];
  return (
    <Modal open width={900} title={t("tr.new")} onCancel={onClose} destroyOnHidden mask={{ closable: false }} footer={(
      <Space>
        {step > 0 && <Button onClick={() => setStep(step - 1)}>{t("tr.prev")}</Button>}
        {step < 3 && <Button type="primary" onClick={() => void next()}>{t("tr.next")}</Button>}
        {step === 3 && <Button type="primary" loading={save.isPending} onClick={() => save.mutate()}>{t("tr.createDraft")}</Button>}
      </Space>)}>
      <Steps size="small" current={step} style={{ marginBottom: 16 }}
        items={(["header", "documents", "message", "review"] as const).map((k) => ({ title: t(`tr.steps.${k}`) }))} />
      {steps.map((content, i) => <div key={i} style={{ display: i === step ? "block" : "none" }}>{content}</div>)}
    </Modal>
  );
}
