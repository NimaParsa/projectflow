import { useQuery } from "@tanstack/react-query";
import { Table, Tag } from "antd";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { Doc } from "../../api/engineering";
import { transmittalsApi, type Transmittal } from "../../api/transmittals";
import { usePreferences } from "../../store/preferences";
import { formatDate } from "../../utils/date";
import { STATUS_COLOR } from "./shared";

export default function DocumentTransmittalsTab({ pid, doc }: { pid: string; doc: Doc }) {
  const { t } = useTranslation();
  const { lang, calendar } = usePreferences();
  const { data, isLoading } = useQuery({ queryKey: ["transmittals", pid, "doc", doc.id], queryFn: () => transmittalsApi.list(pid, { document: doc.id, page_size: 100 }) });
  return (
    <Table<Transmittal> rowKey="id" size="small" pagination={false} loading={isLoading} dataSource={data?.results ?? []} scroll={{ x: "max-content" }}
      columns={[
        { title: t("tr.number"), render: (_, r) => <Link to={`/transmittals/${r.id}`}>{r.transmittal_number || t("tr.statuses.draft")}</Link> },
        { title: t("tr.type"), render: (_, r) => t(`tr.types.${r.transmittal_type}`) },
        { title: t("tr.status"), render: (_, r) => <Tag color={STATUS_COLOR[r.status]}>{t(`tr.statuses.${r.status}`)}</Tag> },
        { title: t("tr.recipient"), render: (_, r) => r.recipient_company.company_code },
        { title: t("tr.purpose"), render: (_, r) => r.purpose.name },
        { title: t("tr.issueDate"), render: (_, r) => formatDate(r.issue_date, calendar, lang) },
      ]} />
  );
}
