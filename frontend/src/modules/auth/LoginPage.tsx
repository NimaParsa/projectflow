import { Alert, Button, Card, Form, Input, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { login } from "../../api/auth";
import { useAuth } from "../../store/auth";

export default function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const setUser = useAuth((s) => s.setUser);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(false);

  const onFinish = async (v: { username: string; password: string }) => {
    setLoading(true); setFailed(false);
    try {
      setUser(await login(v.username, v.password));
      navigate("/", { replace: true });
    } catch {
      setFailed(true);
    } finally { setLoading(false); }
  };

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 16 }}>
      <Card style={{ width: 380, maxWidth: "100%" }}>
        <Typography.Title level={3}>{t("appName")}</Typography.Title>
        <Typography.Text type="secondary">{t("login.title")}</Typography.Text>
        {failed && <Alert style={{ marginTop: 16 }} type="error" title={t("login.failed")} role="alert" />}
        <Form layout="vertical" onFinish={onFinish} style={{ marginTop: 16 }}>
          <Form.Item name="username" label={t("login.username")} rules={[{ required: true, message: t("errors.required") }]}>
            <Input autoComplete="username" />
          </Form.Item>
          <Form.Item name="password" label={t("login.password")} rules={[{ required: true, message: t("errors.required") }]}>
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={loading}>{t("login.submit")}</Button>
        </Form>
      </Card>
    </div>
  );
}
