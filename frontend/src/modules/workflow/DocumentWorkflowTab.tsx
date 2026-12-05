import { useQuery } from "@tanstack/react-query";
import { Select, Space, Typography } from "antd";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { revisionsApi, type Doc } from "../../api/engineering";
import type { Project } from "../../api/resources";
import WorkflowPanel from "./WorkflowPanel";

export default function DocumentWorkflowTab({ pid, project, doc }: { pid: string; project: Project; doc: Doc }) {
  const { t } = useTranslation();
  const revs = useQuery({ queryKey: ["revisions", pid, doc.id], queryFn: () => revisionsApi.list(pid, doc.id) });
  const [rev, setRev] = useState<string | null>(null);
  const current = rev ?? doc.current_revision?.id ?? null;
  const selected = revs.data?.find((r) => r.id === current);
  return (
    <>
      <Space style={{ marginBottom: 12 }}>
        <Typography.Text>{t("wf.revision")}:</Typography.Text>
        <Select style={{ minWidth: 120 }} value={current} onChange={setRev} options={(revs.data ?? []).map((r) => ({ value: r.id, label: r.revision_code }))} />
      </Space>
      {current && <WorkflowPanel key={current} project={project} entityType="document_revision" entityId={current} canStart={!selected?.is_closed} />}
    </>
  );
}
