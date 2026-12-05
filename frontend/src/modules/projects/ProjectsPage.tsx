import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, DatePicker, Form, Input, Modal, Select, Space, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { companiesApi, projectsApi, usersApi, type Project } from "../../api/resources";
import { useProjects } from "../../hooks/useProjects";
import { useAuth } from "../../store/auth";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { apiErrorText } from "../../utils/errors";

export default function ProjectsPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { lang, calendar } = usePreferences();
  const isSuper = !!useAuth((s) => s.user?.is_superuser);
  const { data = [], isLoading } = useProjects();
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm();

  const companies = useQuery({ queryKey: ["companies"], queryFn: () => companiesApi.list(), enabled: open });
  const users = useQuery({ queryKey: ["users", ""], queryFn: () => usersApi.list(), enabled: open });

  const create = useMutation({
    mutationFn: (v: Record<string, unknown>) => projectsApi.create(v),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["projects"] }); setOpen(false); form.resetFields(); message.success(t("common.saved")); },
    onError: (e) => message.error(apiErrorText(e, t("common.error"))),
  });

  const statusColor: Record<Project["status"], string> = { active: "green", on_hold: "orange", completed: "blue", archived: "default" };

  return (
    <>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 16 }}>
        <Typography.Title level={3} style={{ margin: 0 }}>{t("nav.projects")}</Typography.Title>
        {isSuper && <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>{t("project.new")}</Button>}
      </Space>
      <Table<Project>
        rowKey="id" loading={isLoading} dataSource={data} pagination={{ pageSize: 20 }} scroll={{ x: "max-content" }}
        locale={{ emptyText: t("common.empty") }}
        onRow={(r) => ({ onClick: () => navigate(`/projects/${r.id}`), style: { cursor: "pointer" } })}
        columns={[
          { title: t("project.code"), dataIndex: "project_code" },
          { title: t("project.name"), dataIndex: "name" },
          { title: t("project.status"), dataIndex: "status", render: (s: Project["status"]) => <Tag color={statusColor[s]}>{t(`project.statuses.${s}`)}</Tag> },
          { title: t("project.start"), dataIndex: "start_date", render: (d: string | null) => formatDate(d, calendar, lang) },
          { title: t("project.end"), dataIndex: "end_date", render: (d: string | null) => formatDate(d, calendar, lang) },
        ]}
      />
      <Modal open={open} title={t("project.new")} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={create.isPending} destroyOnHidden>
        <Form form={form} layout="vertical" onFinish={(v) => create.mutate({
          ...v, start_date: v.start_date?.format("YYYY-MM-DD"), end_date: v.end_date?.format("YYYY-MM-DD"),
        })}>
          <Form.Item name="project_code" label={t("project.code")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="name" label={t("project.name")} rules={[{ required: true, message: t("errors.required") }]}><Input /></Form.Item>
          <Form.Item name="client_company" label={t("project.client")}>
            <Select allowClear showSearch optionFilterProp="label" options={(companies.data ?? []).map((c) => ({ value: c.id, label: c.name }))} />
          </Form.Item>
          <Space>
            <Form.Item name="start_date" label={t("project.start")}><DatePicker /></Form.Item>
            <Form.Item name="end_date" label={t("project.end")}><DatePicker /></Form.Item>
          </Space>
          <Typography.Text type="secondary">{t("project.initialAdminHint")}</Typography.Text>
          <Form.Item name="initial_admin_user" label={t("project.initialAdminUser")} style={{ marginTop: 8 }}>
            <Select allowClear showSearch optionFilterProp="label" options={(users.data ?? []).map((u) => ({ value: u.id, label: u.username }))} />
          </Form.Item>
          <Form.Item name="initial_admin_company" label={t("project.initialAdminCompany")}>
            <Select allowClear showSearch optionFilterProp="label" options={(companies.data ?? []).map((c) => ({ value: c.id, label: c.name }))} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
