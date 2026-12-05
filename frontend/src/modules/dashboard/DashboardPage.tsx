import { Typography } from "antd";
import { useTranslation } from "react-i18next";

import { useAuth } from "../../store/auth";

export default function DashboardPage() {
  const { t } = useTranslation();
  const user = useAuth((s) => s.user);
  return (
    <>
      <Typography.Title level={3}>{t("dashboard.welcome")}{user ? ` ${user.first_name || user.username}` : ""}</Typography.Title>
      <Typography.Paragraph type="secondary">{t("dashboard.placeholder")}</Typography.Paragraph>
    </>
  );
}
