import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Modal, Select, Switch, Table } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { companiesApi, projectCompaniesApi, type Project, type ProjectCompany } from "../../api/resources";
import { hasPerm } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";

export const PROJECT_ROLES = ["owner", "pmc", "consultant", "epc_contractor", "subcontractor", "supplier", "vendor", "other"] as const;

export default function CompaniesTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const canManage = hasPerm(project, "project.manage");
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm();
  const key = ["project-companies", project.id];
  const links = useQuery({ queryKey: key, queryFn: () => projectCompaniesApi.list(project.id) });
  const directory = useQuery({ queryKey: ["companies"], queryFn: () => companiesApi.list(), enabled: open });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const done = () => { void qc.invalidateQueries({ queryKey: key }); void qc.invalidateQueries({ queryKey: ["members", project.id] }); };

  const add = useMutation({
    mutationFn: (v: { company: string; project_role: string }) => projectCompaniesApi.add(project.id, v),
    onSuccess: () => { done(); setOpen(false); form.resetFields(); }, onError,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<ProjectCompany> }) => projectCompaniesApi.update(project.id, id, body),
    onSuccess: done, onError,
  });

  return (
    <>
      {canManage && <Button type="primary" icon={<PlusOutlined />} style={{ marginBottom: 16 }} onClick={() => setOpen(true)}>{t("project.addCompany")}</Button>}
      <Table<ProjectCompany> rowKey="id" loading={links.isLoading} dataSource={links.data ?? []} pagination={false} locale={{ emptyText: t("common.empty") }}
        columns={[
          { title: t("company.code"), render: (_, r) => r.company_detail.company_code },
          { title: t("company.name"), render: (_, r) => r.company_detail.name },
          { title: t("company.projectRole"), dataIndex: "project_role", render: (v: string, r) => canManage
            ? <Select size="small" value={v} style={{ minWidth: 160 }} onChange={(project_role) => update.mutate({ id: r.id, body: { project_role } })}
                options={PROJECT_ROLES.map((x) => ({ value: x, label: t(`company.types.${x}`) }))} />
            : t(`company.types.${v}`) },
          { title: t("common.active"), dataIndex: "is_active", render: (v: boolean, r) =>
            <Switch checked={v} disabled={!canManage} onChange={(is_active) => update.mutate({ id: r.id, body: { is_active } })} aria-label={t("common.active")} /> },
        ]} />
      <Modal open={open} title={t("project.addCompany")} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={add.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" initialValues={{ project_role: "other" }} onFinish={(v) => add.mutate(v)}>
          <Form.Item name="company" label={t("company.name")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select showSearch optionFilterProp="label" options={(directory.data ?? []).filter((c) => c.is_active).map((c) => ({ value: c.id, label: `${c.company_code} — ${c.name}` }))} />
          </Form.Item>
          <Form.Item name="project_role" label={t("company.projectRole")}>
            <Select options={PROJECT_ROLES.map((x) => ({ value: x, label: t(`company.types.${x}`) }))} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
