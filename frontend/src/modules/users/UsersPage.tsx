import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, Modal, Select, Space, Switch, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { companiesApi, membersApi, projectCompaniesApi, rolesApi, usersAdminApi, type UserAdmin } from "../../api/resources";
import { useProjects } from "../../hooks/useProjects";
import { useAuth } from "../../store/auth";
import { apiErrorText } from "../../utils/errors";

/** System administrators create people here and give them project access. */
export default function UsersPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const me = useAuth((s) => s.user);
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<UserAdmin | "new" | null>(null);
  const [adding, setAdding] = useState<UserAdmin | null>(null);
  const [form] = Form.useForm();
  const [memberForm] = Form.useForm();
  const isAdmin = !!me?.is_superuser;
  const users = useQuery({ queryKey: ["users-admin", search], queryFn: () => usersAdminApi.list({ search }), enabled: isAdmin });
  const companies = useQuery({ queryKey: ["companies", ""], queryFn: () => companiesApi.list(), enabled: isAdmin });
  const projects = useProjects();
  const projectId = Form.useWatch("project", memberForm) as string | undefined;
  const pCompanies = useQuery({ queryKey: ["project-companies", projectId], queryFn: () => projectCompaniesApi.list(projectId!), enabled: !!projectId });
  const roles = useQuery({ queryKey: ["roles", projectId], queryFn: () => rolesApi.list(projectId!), enabled: !!projectId });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const companyName = (id: string | null) => companies.data?.find((c) => c.id === id)?.name ?? "";

  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => {
      const body = { ...v };
      if (!body.password) delete body.password;
      return editing === "new" ? usersAdminApi.create(body) : usersAdminApi.update((editing as UserAdmin).id, body);
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["users-admin"] }); void qc.invalidateQueries({ queryKey: ["users"] }); setEditing(null); message.success(t("common.saved")); },
    onError,
  });
  const addMember = useMutation({
    mutationFn: (v: { project: string; company: string; role: string }) => membersApi.add(v.project, { user: adding!.id, company: v.company, role: v.role }),
    onSuccess: (_, v) => { void qc.invalidateQueries({ queryKey: ["members", v.project] }); setAdding(null); message.success(t("users.added")); },
    onError,
  });
  const open = (u: UserAdmin | "new") => { setEditing(u); form.resetFields(); if (u !== "new") form.setFieldsValue({ ...u, password: "" }); };
  const openAdd = (u: UserAdmin) => { setAdding(u); memberForm.resetFields(); if (u.company) memberForm.setFieldsValue({ company: u.company }); };

  if (!isAdmin) return <Alert type="info" message={t("users.onlyAdmins")} />;
  return (
    <>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 12 }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("users.title")}</Typography.Title>
        <Space>
          <Input.Search allowClear placeholder={t("common.search")} onSearch={setSearch} style={{ width: 240 }} />
          <Button type="primary" icon={<PlusOutlined />} onClick={() => open("new")}>{t("users.new")}</Button>
        </Space>
      </Space>
      <Alert type="info" showIcon message={t("users.hint")} style={{ marginBottom: 16 }} />
      <Table<UserAdmin> rowKey="id" loading={users.isLoading} dataSource={users.data ?? []} pagination={{ pageSize: 25 }} scroll={{ x: "max-content" }}
        columns={[
          { title: t("users.username"), dataIndex: "username" },
          { title: t("users.firstName"), render: (_, u) => `${u.first_name} ${u.last_name}`.trim() },
          { title: t("users.email"), dataIndex: "email" },
          { title: t("users.company"), render: (_, u) => companyName(u.company) },
          { title: t("common.active"), render: (_, u) => <Tag color={u.is_active ? "green" : "default"}>{u.is_active ? t("common.yes") : t("common.no")}</Tag> },
          { title: "", render: (_, u) => <Space><Button size="small" onClick={() => open(u)}>{t("common.edit")}</Button>
            <Button size="small" disabled={!u.is_active} onClick={() => openAdd(u)}>{t("users.addToProject")}</Button></Space> },
        ]} />
      <Modal open={editing !== null} title={editing === "new" ? t("users.new") : t("common.edit")} onCancel={() => setEditing(null)} onOk={() => form.submit()} confirmLoading={save.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" initialValues={{ is_active: true, is_staff: false }} onFinish={(v) => save.mutate(v)}>
          <Form.Item name="username" label={t("users.username")} rules={[{ required: true, message: t("errors.required") }]}><Input autoComplete="off" /></Form.Item>
          <Space>
            <Form.Item name="first_name" label={t("users.firstName")}><Input /></Form.Item>
            <Form.Item name="last_name" label={t("users.lastName")}><Input /></Form.Item>
          </Space>
          <Form.Item name="email" label={t("users.email")} rules={[{ required: true, type: "email", message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="phone" label={t("users.phone")}><Input /></Form.Item>
          <Form.Item name="company" label={t("users.company")}>
            <Select allowClear showSearch optionFilterProp="label" options={(companies.data ?? []).map((c) => ({ value: c.id, label: `${c.company_code} — ${c.name}` }))} />
          </Form.Item>
          <Form.Item name="password" label={editing === "new" ? t("users.password") : t("users.newPassword")} rules={editing === "new" ? [{ required: true, message: t("errors.required") }] : []}>
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Space size="large">
            <Form.Item name="is_active" label={t("common.active")} valuePropName="checked"><Switch /></Form.Item>
            <Form.Item name="is_staff" label={t("users.staff")} valuePropName="checked"><Switch /></Form.Item>
          </Space>
        </Form>
      </Modal>
      <Modal open={!!adding} title={`${t("users.addToProject")} — ${adding?.username ?? ""}`} onCancel={() => setAdding(null)} onOk={() => memberForm.submit()} confirmLoading={addMember.isPending} destroyOnHidden>
        <Form form={memberForm} layout="vertical" onFinish={(v) => addMember.mutate(v)}>
          <Form.Item name="project" label={t("users.project")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select options={(projects.data ?? []).map((p) => ({ value: p.id, label: `${p.project_code} — ${p.name}` }))} />
          </Form.Item>
          <Form.Item name="company" label={t("users.company")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select disabled={!projectId} options={(pCompanies.data ?? []).filter((c) => c.is_active).map((c) => ({ value: c.company, label: c.company_detail.name }))} />
          </Form.Item>
          <Form.Item name="role" label={t("users.role")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select disabled={!projectId} options={(roles.data ?? []).map((r) => ({ value: r.id, label: r.name }))} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
