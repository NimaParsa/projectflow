import { BellOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Checkbox, Empty, List, Popover, Space, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { notificationsApi, type NotificationItem } from "../api/workflow";
import { useCurrentProjectId } from "../store/project";
import { usePreferences } from "../store/preferences";
import { formatDateTime } from "../utils/date";

export default function NotificationBell() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { calendar, lang } = usePreferences();
  const setProject = useCurrentProjectId((s) => s.setProjectId);
  const [open, setOpen] = useState(false);
  const unread = useQuery({ queryKey: ["notif-unread"], queryFn: notificationsApi.unread, refetchInterval: 60_000 });
  const list = useQuery({ queryKey: ["notif-list"], queryFn: () => notificationsApi.list(), enabled: open });
  const prefs = useQuery({ queryKey: ["notif-prefs"], queryFn: notificationsApi.prefs, enabled: open });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["notif-unread"] }); void qc.invalidateQueries({ queryKey: ["notif-list"] }); };
  const readAll = useMutation({ mutationFn: notificationsApi.readAll, onSuccess: refresh });
  const saveEmail = useMutation({ mutationFn: (v: boolean) => notificationsApi.savePrefs({ email_enabled: v }), onSuccess: () => void qc.invalidateQueries({ queryKey: ["notif-prefs"] }) });

  const go = async (n: NotificationItem) => {
    if (!n.is_read) { await notificationsApi.read(n.id); refresh(); }
    if (n.project) setProject(n.project);
    setOpen(false);
    if (n.link) navigate(n.link);
  };

  const content = (
    <div style={{ width: 360, maxHeight: 460, overflowY: "auto" }}>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 8 }}>
        <Typography.Text strong>{t("notif.title")}</Typography.Text>
        <Button size="small" type="link" onClick={() => readAll.mutate()}>{t("notif.readAll")}</Button>
      </Space>
      {(list.data?.results.length ?? 0) === 0 ? <Empty description={t("notif.empty")} image={Empty.PRESENTED_IMAGE_SIMPLE} /> : (
        <List size="small" dataSource={list.data?.results ?? []} renderItem={(n) => (
          <List.Item style={{ cursor: "pointer", background: n.is_read ? undefined : "rgba(31,78,121,0.06)" }} onClick={() => void go(n)}>
            <List.Item.Meta title={<span style={{ fontWeight: n.is_read ? 400 : 600 }}>{n.title}</span>}
              description={<><div>{n.message}</div><Typography.Text type="secondary" style={{ fontSize: 12 }}>{n.project_code ? `${n.project_code} · ` : ""}{formatDateTime(n.created_at, calendar, lang)}</Typography.Text></>} />
          </List.Item>
        )} />
      )}
      {prefs.data && <Checkbox checked={prefs.data.email_enabled} onChange={(e) => saveEmail.mutate(e.target.checked)} style={{ marginTop: 8 }}>{t("notif.email")}</Checkbox>}
    </div>
  );
  return (
    <Popover trigger="click" open={open} onOpenChange={setOpen} content={content} placement="bottomRight">
      <Badge count={unread.data?.unread ?? 0} size="small"><Button type="text" icon={<BellOutlined />} aria-label={t("notif.title")} /></Badge>
    </Popover>
  );
}
