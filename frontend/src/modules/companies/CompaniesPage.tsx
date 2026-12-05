import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Modal, Select, Space, Switch, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { companiesApi, type Company } from "../../api/resources";
import { useCanCreateCompany } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";
import { PROJECT_ROLES } from "../projects/CompaniesTab";

export default function CompaniesPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const canCreate = useCanCreateCompany();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Company | "new" | null>(null);
  const [form] = Form.useForm();
  const { data = [], isLoading } = useQuery({ queryKey: ["companies", search], queryFn: () => companiesApi.list({ search }) });
  const save = useMutation({
    mutationFn: (v: Partial<Company>) => editing === "new" || editing === null ? companiesApi.create(v) : companiesApi.update(editing.id, v),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["companies"] }); setEditing(null); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });
  const open = (c: Company | "new") => { setEditing(c); form.resetFields(); if (c !== "new") form.setFieldsValue(c); };

  return (
    <>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 16 }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("nav.companies")}</Typography.Title>
        <Space>
          <Input.Search allowClear placeholder={t("common.search")} onSearch={setSearch} style={{ width: 240 }} />
          {canCreate && <Button type="primary" icon={<PlusOutlined />} onClick={() => open("new")}>{t("company.new")}</Button>}
        </Space>
      </Space>
      <Table<Company> rowKey="id" loading={isLoading} dataSource={data} pagination={{ pageSize: 20 }} scroll={{ x: "max-content" }} locale={{ emptyText: t("common.empty") }}
        columns={[
          { title: t("company.code"), dataIndex: "company_code" },
          { title: t("company.name"), dataIndex: "name" },
          { title: t("company.type"), dataIndex: "company_type", render: (v: string) => t(`company.types.${v}`) },
          { title: t("common.active"), dataIndex: "is_active", render: (v: boolean) => <Tag color={v ? "green" : "default"}>{v ? t("common.yes") : t("common.no")}</Tag> },
          ...(canCreate ? [{ title: "", render: (_: unknown, c: Company) => <Button size="small" onClick={() => open(c)}>{t("common.edit")}</Button> }] : []),
        ]} />
      <Modal open={editing !== null} destroyOnHidden title={editing === "new" ? t("company.new") : t("common.edit")} onCancel={() => setEditing(null)} onOk={() => form.submit()} confirmLoading={save.isPending}>
        <Form form={form} layout="vertical" initialValues={{ company_type: "other", is_active: true }} onFinish={(v) => save.mutate(v)}>
          <Form.Item name="company_code" label={t("company.code")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="name" label={t("company.name")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="legal_name" label={t("company.legalName")}><Input /></Form.Item>
          <Form.Item name="company_type" label={t("company.type")}><Select options={PROJECT_ROLES.map((x) => ({ value: x, label: t(`company.types.${x}`) }))} /></Form.Item>
          <Form.Item name="email" label="Email"><Input type="email" /></Form.Item>
          <Form.Item name="phone" label={t("company.phone")}><Input /></Form.Item>
          <Form.Item name="is_active" label={t("common.active")} valuePropName="checked"><Switch /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}
