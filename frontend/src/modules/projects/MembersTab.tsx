import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Modal, Popconfirm, Select, Table, Tag } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { membersApi, projectCompaniesApi, rolesApi, usersApi, type Member, type Project } from "../../api/resources";
import { hasPerm } from "../../hooks/useProjects";
import { apiErrorText } from "../../utils/errors";

export default function MembersTab({ project }: { project: Project }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const canManage = hasPerm(project, "project.manage");
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm();
  const key = ["members", project.id];
  const members = useQuery({ queryKey: key, queryFn: () => membersApi.list(project.id) });
  const roles = useQuery({ queryKey: ["roles", project.id], queryFn: () => rolesApi.list(project.id), enabled: canManage });
  const companies = useQuery({ queryKey: ["project-companies", project.id], queryFn: () => projectCompaniesApi.list(project.id), enabled: canManage });
  const users = useQuery({ queryKey: ["users", ""], queryFn: () => usersApi.list(), enabled: open });
  const onError = (e: unknown) => message.error(apiErrorText(e, t("common.error")));
  const done = () => void qc.invalidateQueries({ queryKey: key });

  const add = useMutation({ mutationFn: (v: { user: string; company: string; role: string }) => membersApi.add(project.id, v),
    onSuccess: () => { done(); setOpen(false); form.resetFields(); }, onError });
  const changeRole = useMutation({ mutationFn: ({ id, role }: { id: string; role: string }) => membersApi.update(project.id, id, { role }), onSuccess: done, onError });
  const remove = useMutation({ mutationFn: (id: string) => membersApi.remove(project.id, id), onSuccess: done, onError });
  const roleOptions = (roles.data ?? []).map((r) => ({ value: r.id, label: r.name }));

  return (
    <>
      {canManage && <Button type="primary" icon={<PlusOutlined />} style={{ marginBottom: 16 }} onClick={() => setOpen(true)}>{t("project.addMember")}</Button>}
      <Table<Member> rowKey="id" loading={members.isLoading} dataSource={members.data ?? []} pagination={{ pageSize: 20 }} scroll={{ x: "max-content" }} locale={{ emptyText: t("common.empty") }}
        columns={[
          { title: t("member.user"), render: (_, m) => `${m.user.full_name || m.user.username} (${m.user.username})` },
          { title: t("company.name"), render: (_, m) => m.company.name },
          { title: t("member.role"), render: (_, m) => canManage && m.is_active
            ? <Select size="small" value={m.role.id} style={{ minWidth: 180 }} options={roleOptions} onChange={(role) => changeRole.mutate({ id: m.id, role })} />
            : m.role.name },
          { title: t("common.active"), dataIndex: "is_active", render: (v: boolean) => <Tag color={v ? "green" : "default"}>{v ? t("common.yes") : t("common.no")}</Tag> },
          ...(canManage ? [{ title: "", render: (_: unknown, m: Member) => m.is_active
            ? <Popconfirm title={t("member.removeConfirm")} onConfirm={() => remove.mutate(m.id)}><Button danger size="small">{t("member.remove")}</Button></Popconfirm> : null }] : []),
        ]} />
      <Modal open={open} title={t("project.addMember")} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={add.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" onFinish={(v) => add.mutate(v)}>
          <Form.Item name="user" label={t("member.user")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select showSearch optionFilterProp="label" options={(users.data ?? []).map((u) => ({ value: u.id, label: `${u.username}${u.company_name ? ` — ${u.company_name}` : ""}` }))} />
          </Form.Item>
          <Form.Item name="company" label={t("company.name")} rules={[{ required: true, message: t("errors.required") }]}>
            <Select showSearch optionFilterProp="label" options={(companies.data ?? []).filter((c) => c.is_active).map((c) => ({ value: c.company, label: c.company_detail.name }))} />
          </Form.Item>
          <Form.Item name="role" label={t("member.role")} rules={[{ required: true, message: t("errors.required") }]}><Select options={roleOptions} /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}
