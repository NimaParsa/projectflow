import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Form, Input, Modal, Popconfirm, Select, Space, Table, Tag } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { permissionsApi, rolesApi, type Project, type Role } from "../../api/resources";
import { hasPerm } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";

export default function RolesTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const canManage = hasPerm(project, "project.manage");
  const [editing, setEditing] = useState<Role | "new" | null>(null);
  const [form] = Form.useForm();
  const key = ["roles", project.id];
  const roles = useQuery({ queryKey: key, queryFn: () => rolesApi.list(project.id) });
  const perms = useQuery({ queryKey: ["permissions"], queryFn: permissionsApi.list });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const done = () => { void qc.invalidateQueries({ queryKey: key }); setEditing(null); };

  const save = useMutation({
    mutationFn: (v: Record<string, unknown>) => editing === "new" || editing === null
      ? rolesApi.create({ ...v, project: project.id })
      : rolesApi.update(editing.id, { name: v.name as string, description: v.description as string, permissions: v.permissions as string[] }),
    onSuccess: done, onError,
  });
  const remove = useMutation({ mutationFn: (id: string) => rolesApi.remove(id), onSuccess: () => void qc.invalidateQueries({ queryKey: key }), onError });
  const openEditor = (r: Role | "new") => { setEditing(r); form.resetFields(); if (r !== "new") form.setFieldsValue(r); };
  const isNew = editing === "new";

  return (
    <>
      {canManage && <Button type="primary" icon={<PlusOutlined />} style={{ marginBottom: 16 }} onClick={() => openEditor("new")}>{t("role.new")}</Button>}
      <Table<Role> rowKey="id" loading={roles.isLoading} dataSource={roles.data ?? []} pagination={false} scroll={{ x: "max-content" }}
        columns={[
          { title: t("role.name"), dataIndex: "name" },
          { title: t("role.code"), dataIndex: "code" },
          { title: t("role.type"), dataIndex: "is_system", render: (v: boolean) => <Tag>{v ? t("role.system") : t("role.custom")}</Tag> },
          { title: t("role.permissions"), dataIndex: "permissions", render: (p: string[]) => p.length },
          { title: "", render: (_, r) => (
            <Space>
              <Button size="small" onClick={() => openEditor(r)}>{r.is_system || !canManage ? t("common.view") : t("common.edit")}</Button>
              {canManage && !r.is_system && <Popconfirm title={t("role.deleteConfirm")} onConfirm={() => remove.mutate(r.id)}><Button size="small" danger>{t("common.delete")}</Button></Popconfirm>}
            </Space>) },
        ]} />
      <Modal open={editing !== null} width={640} destroyOnHidden title={isNew ? t("role.new") : t("role.edit")} onCancel={() => setEditing(null)}
        onOk={() => form.submit()} okButtonProps={{ disabled: !canManage || (!isNew && (editing as Role | null)?.is_system === true) }} confirmLoading={save.isPending}>
        <Form form={form} layout="vertical" disabled={!canManage || (!isNew && (editing as Role | null)?.is_system === true)} onFinish={(v) => save.mutate(v)} initialValues={{ permissions: [] }}>
          <Form.Item name="name" label={t("role.name")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          {isNew && <Form.Item name="code" label={t("role.code")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>}
          {isNew && <Form.Item name="copy_from" label={t("role.copyFrom")}><Select allowClear options={(roles.data ?? []).map((r) => ({ value: r.id, label: r.name }))} /></Form.Item>}
          <Form.Item name="description" label={t("project.description")}><Input /></Form.Item>
          <Form.Item name="permissions" label={t("role.permissions")}>
            <Checkbox.Group style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 4 }}
              options={(perms.data ?? []).map((p) => ({ value: p.code, label: p.code }))} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
