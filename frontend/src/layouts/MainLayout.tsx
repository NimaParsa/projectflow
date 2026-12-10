import { AuditOutlined, BankOutlined, BarChartOutlined, CheckSquareOutlined, CommentOutlined, DashboardOutlined, FileTextOutlined, MonitorOutlined, ProjectOutlined, QuestionCircleOutlined, SendOutlined, ShoppingCartOutlined, TeamOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Badge, Button, Layout, Menu, Segmented, Space, Switch, Typography } from "antd";
import { useTranslation } from "react-i18next";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import { logout } from "../api/auth";
import { workflowApi } from "../api/workflow";
import NotificationBell from "../components/NotificationBell";
import ProjectSelector from "../components/ProjectSelector";
import { useAuth } from "../store/auth";
import { usePreferences } from "../store/preferences";

export default function MainLayout() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { lang, setLang, dark, setDark, calendar, setCalendar } = usePreferences();
  const setUser = useAuth((s) => s.setUser);
  const user = useAuth((s) => s.user);
  const { data: taskCount } = useQuery({ queryKey: ["wf", "my-count"], queryFn: workflowApi.myCount, enabled: !!user, refetchInterval: 60_000 });
  const parts = pathname.split("/");
  const selected = pathname === "/" ? "/" : parts[1] === "procurement" ? `/procurement${parts[2] ? `/${parts[2]}` : ""}` : `/${parts[1] ?? ""}`;

  const onLogout = async () => { await logout(); setUser(null); navigate("/login", { replace: true }); };

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Layout.Sider breakpoint="lg" collapsedWidth={0} theme={dark ? "dark" : "light"}>
        <Typography.Title level={5} style={{ padding: 16, margin: 0 }}>{t("appName")}</Typography.Title>
        <Menu mode="inline" selectedKeys={[selected]} defaultOpenKeys={parts[1] === "procurement" ? ["proc"] : []} onClick={(i) => navigate(i.key)}
          items={[
            { key: "/", icon: <DashboardOutlined />, label: t("nav.dashboard") },
            { key: "/tasks", icon: <CheckSquareOutlined />, label: <Space>{t("nav4.tasks")}<Badge count={taskCount?.open ?? 0} size="small" color={taskCount?.overdue ? "red" : "blue"} /></Space> },
            { key: "/mdr", icon: <FileTextOutlined />, label: t("nav.mdr") },
            { key: "/transmittals", icon: <SendOutlined />, label: t("nav3.transmittals") },
            { key: "/comments", icon: <CommentOutlined />, label: t("nav3.comments") },
            { key: "/tq", icon: <QuestionCircleOutlined />, label: t("nav6.tq") },
            { key: "proc", icon: <ShoppingCartOutlined />, label: t("nav4.procurement"), children: [
              { key: "/procurement", label: t("nav4.procDashboard") },
              { key: "/procurement/materials", label: t("nav4.materials") },
              { key: "/procurement/packages", label: t("nav4.packages") },
              { key: "/procurement/mr", label: t("nav4.mr") },
              { key: "/procurement/po", label: t("nav4.po") },
              { key: "/procurement/vdrl", label: t("nav4.vdrl") },
            ] },
            { key: "/reports", icon: <BarChartOutlined />, label: t("nav6.reports") },
            { key: "/projects", icon: <ProjectOutlined />, label: t("nav.projects") },
            { key: "/companies", icon: <BankOutlined />, label: t("nav.companies") },
            ...(user?.is_superuser ? [{ key: "/users", icon: <TeamOutlined />, label: t("nav4.users") }, { key: "/system", icon: <MonitorOutlined />, label: t("nav6.system") }] : []),
            { key: "/audit", icon: <AuditOutlined />, label: t("nav.audit") },
          ]} />
      </Layout.Sider>
      <Layout>
        <Layout.Header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, padding: "0 16px" }}>
          <ProjectSelector />
          <Space wrap>
            <NotificationBell />
            <Segmented size="small" value={lang} onChange={(v) => setLang(v as "fa" | "en")} options={[{ label: "فارسی", value: "fa" }, { label: "EN", value: "en" }]} aria-label={t("header.language")} />
            <Segmented size="small" value={calendar} onChange={(v) => setCalendar(v as "jalali" | "gregorian")} options={[{ label: t("calendar.jalali"), value: "jalali" }, { label: t("calendar.gregorian"), value: "gregorian" }]} aria-label={t("header.calendar")} />
            <Switch checked={dark} onChange={setDark} aria-label={t("header.theme")} />
            <Button onClick={onLogout}>{t("header.logout")}</Button>
          </Space>
        </Layout.Header>
        <Layout.Content style={{ padding: 24 }}><Outlet /></Layout.Content>
      </Layout>
    </Layout>
  );
}
