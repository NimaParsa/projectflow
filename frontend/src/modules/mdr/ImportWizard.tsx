import { InboxOutlined } from "@ant-design/icons";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Modal, Result, Select, Space, Statistic, Steps, Table, Tag, Typography, Upload } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { importsApi, type ImportJobItem } from "../../api/engineering";
import { downloadFile } from "../../utils/download";
import { apiErrorText } from "../../utils/errors";
import { IMPORT_FIELDS, REQUIRED_FIELDS, autoMap } from "./autoMap";

type Mode = "create" | "update" | "upsert";

export default function ImportWizard({ pid, open, onClose, canManage = false }: { pid: string; open: boolean; onClose: () => void; canManage?: boolean }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [job, setJob] = useState<ImportJobItem | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [mode, setMode] = useState<Mode>("create");
  const [busy, setBusy] = useState(false);

  const reset = () => { setStep(0); setJob(null); setMapping({}); setMode("create"); };
  const close = () => { reset(); onClose(); };
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e) { message.error(apiErrorText(e, t("common.error"))); } finally { setBusy(false); }
  };

  const upload = (file: File) => run(async () => {
    const j = await importsApi.upload(pid, file);
    setJob(j);
    setMapping(autoMap(j.summary.headers ?? []));
    setStep(1);
  });
  const validate = (createMissing = false) => job && run(async () => {
    setJob(await importsApi.validate(pid, job.id, { mapping, mode, create_missing_codes: createMissing }));
    setStep(2);
  });
  const execute = () => job && run(async () => {
    const j = await importsApi.execute(pid, job.id);
    setJob(j);
    setStep(3);
    void qc.invalidateQueries({ queryKey: ["documents", pid] });
  });

  const needed: string[] = mode === "update" ? ["document_number"] : [...REQUIRED_FIELDS];
  const missing = needed.filter((f) => !mapping[f]);
  const headers = job?.summary.headers ?? [];
  const errors = job?.errors ?? [];
  const missingCodes = job?.summary.missing_codes;
  const missingDisc = missingCodes?.discipline ?? [];
  const missingTypes = missingCodes?.document_type ?? [];
  const missingTotal = missingDisc.length + missingTypes.length;
  const willCreateCodes = !!job?.summary.create_missing;
  const codeList = (label: string, items: { code: string; rows: number }[]) => items.length > 0 && (
    <div style={{ marginTop: 6 }}>
      <Typography.Text strong>{label}: </Typography.Text>
      {items.map((c) => <Tag key={c.code} title={`${c.rows} ${t("imp.rows")}`}>{c.code}</Tag>)}
    </div>
  );

  return (
    <Modal open={open} title={t("imp.title")} onCancel={close} footer={null} width={820} destroyOnHidden>
      <Steps size="small" current={step} style={{ marginBottom: 24 }} items={[{ title: t("imp.step1") }, { title: t("imp.step2") }, { title: t("imp.step3") }, { title: t("imp.step4") }]} />

      {step === 0 && (
        <>
          <Upload.Dragger accept=".csv,.xlsx" multiple={false} showUploadList={false} disabled={busy} beforeUpload={(f) => { void upload(f); return false; }}>
            <p className="ant-upload-drag-icon"><InboxOutlined /></p>
            <p>.xlsx / .csv</p>
          </Upload.Dragger>
          <Button type="link" onClick={() => void downloadFile(importsApi.templateUrl(pid), "mdr-import-template.csv")}>{t("mdr.template")}</Button>
        </>
      )}

      {step === 1 && job && (
        <>
          <Typography.Paragraph type="secondary">{t("imp.mapHint")} {t("imp.datesHint")}</Typography.Paragraph>
          <Space style={{ marginBottom: 12 }}>
            <span>{t("imp.mode")}:</span>
            <Select<Mode> value={mode} onChange={setMode} style={{ minWidth: 200 }} options={(["create", "update", "upsert"] as const).map((m) => ({ value: m, label: t(`imp.modes.${m}`) }))} />
            <Typography.Text type="secondary">{job.original_filename} — {job.summary.rows} {t("imp.rows")}</Typography.Text>
          </Space>
          <Table size="small" pagination={false} rowKey="field" dataSource={IMPORT_FIELDS.map((field) => ({ field }))} scroll={{ y: 340 }}
            columns={[
              { title: "", dataIndex: "field", render: (f: string) => <span>{f}{needed.includes(f) ? " *" : ""}</span> },
              { title: "", render: (_, r) => (
                <Select allowClear style={{ width: 280 }} placeholder={t("imp.noColumn")} value={mapping[r.field]} aria-label={r.field}
                  onChange={(v) => setMapping((m) => { const n = { ...m }; if (v) n[r.field] = v; else delete n[r.field]; return n; })}
                  options={headers.map((h) => ({ value: h, label: h }))} />) },
            ]} />
          <Space style={{ marginTop: 16 }}>
            <Button onClick={() => setStep(0)}>{t("common.view")}…</Button>
            <Button type="primary" disabled={missing.length > 0} loading={busy} onClick={() => void validate(false)}>{t("imp.validate")}</Button>
            {missing.length > 0 && <Typography.Text type="danger">{missing.join(", ")}</Typography.Text>}
          </Space>
        </>
      )}

      {step === 2 && job && (
        <>
          <Space size="large" style={{ marginBottom: 16 }}>
            <Statistic title={t("imp.rows")} value={job.summary.rows ?? 0} />
            <Statistic title={t("imp.willCreate")} value={job.summary.create ?? 0} />
            <Statistic title={t("imp.willUpdate")} value={job.summary.update ?? 0} />
            <Statistic title={t("imp.errorsFound")} value={job.summary.errors ?? 0} styles={{ content: { color: errors.length ? "#cf1322" : undefined } }} />
          </Space>
          {missingTotal > 0 && (
            <Alert style={{ marginBottom: 16 }} showIcon type={willCreateCodes ? "info" : "warning"}
              title={willCreateCodes ? t("imp.codesWillBeCreated", { count: missingTotal }) : t("imp.codesMissing", { count: missingTotal })}
              description={
                <>
                  {codeList(t("imp.disciplines"), missingDisc)}
                  {codeList(t("imp.documentTypes"), missingTypes)}
                  {!willCreateCodes && (canManage ? (
                    <Button style={{ marginTop: 12 }} type="primary" loading={busy} onClick={() => void validate(true)}>
                      {t("imp.createCodes", { count: missingTotal })}
                    </Button>
                  ) : <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>{t("imp.codesNeedAdmin")}</Typography.Paragraph>)}
                  {willCreateCodes && (
                    <Button style={{ marginTop: 12 }} type="link" onClick={() => void validate(false)}>{t("imp.dontCreateCodes")}</Button>
                  )}
                </>
              } />
          )}
          {errors.length > 0 && (
            <>
              <Table size="small" rowKey={(e) => `${e.row}-${e.field}-${e.message}`} dataSource={errors.slice(0, 100)} pagination={{ pageSize: 8 }}
                columns={[{ title: "#", dataIndex: "row", width: 70 }, { title: "Field", dataIndex: "field", width: 170 }, { title: "", dataIndex: "message" }]} />
              <Button onClick={() => void downloadFile(importsApi.errorsUrl(pid, job.id), "import-errors.csv")}>{t("imp.downloadErrors")}</Button>
            </>
          )}
          <Space style={{ marginTop: 16 }}>
            <Button onClick={() => setStep(1)}>←</Button>
            <Button type="primary" disabled={errors.length > 0} loading={busy} onClick={() => void execute()}>{t("imp.execute")}</Button>
          </Space>
        </>
      )}

      {step === 3 && job && (
        job.status === "completed" ? (
          <Result status="success" title={t("imp.done")}
            subTitle={`${t("imp.willCreate")}: ${job.summary.create ?? 0} · ${t("imp.willUpdate")}: ${job.summary.update ?? 0}`
              + ((job.summary.codes_created?.discipline || job.summary.codes_created?.document_type)
                ? ` · ${t("imp.codesCreated", { disc: job.summary.codes_created?.discipline ?? 0, types: job.summary.codes_created?.document_type ?? 0 })}` : "")}
            extra={<Button type="primary" onClick={close}>OK</Button>} />
        ) : job.status === "queued" || job.status === "running" ? (
          <Alert type="info" showIcon title={t("imp.queued")} />
        ) : (
          <Result status="error" title={t("imp.failed")} subTitle={job.errors[0]?.message ?? job.summary.failed} extra={<Button onClick={close}>OK</Button>} />
        )
      )}
    </Modal>
  );
}
