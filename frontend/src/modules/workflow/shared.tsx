import { useQuery } from "@tanstack/react-query";
import { Tag } from "antd";
import { useTranslation } from "react-i18next";

import { workflowApi, type Ref, type WfTask } from "../../api/workflow";
import { usePreferences } from "../../store/preferences";

/** code -> label of the project's configured review results (Persian or English name). */
export function useResultLabel(pid: string | undefined) {
  const { lang } = usePreferences();
  const { t } = useTranslation();
  const { data } = useQuery({ queryKey: ["wf-settings", pid], queryFn: () => workflowApi.settings(pid!), enabled: !!pid, staleTime: 300_000 });
  return (code: string) => {
    if (!code) return "";
    if (code === "done") return t("wf.done");
    const r = data?.review_results.find((x) => x.code === code);
    return (lang === "fa" ? r?.name_fa : "") || r?.name || code;
  };
}

export function resultColor(code: string): string {
  if (["approved", "accepted", "no_objection", "reviewed", "done"].includes(code)) return "green";
  if (code === "approved_with_comments") return "gold";
  if (code === "revise_resubmit") return "orange";
  if (["rejected", "not_accepted"].includes(code)) return "red";
  return "default";
}

export function ResultTag({ code, label }: { code: string; label: (c: string) => string }) {
  return code ? <Tag color={resultColor(code)}>{label(code)}</Tag> : null;
}

export function assigneeText(t: Pick<WfTask, "assigned_user" | "assigned_role" | "assigned_company">): string {
  const parts: string[] = [];
  const name = (r: Ref | null) => r?.full_name || r?.username || "";
  if (t.assigned_user) parts.push(name(t.assigned_user));
  if (t.assigned_role) parts.push(t.assigned_role.name ?? t.assigned_role.code ?? "");
  if (t.assigned_company) parts.push(t.assigned_company.name ?? t.assigned_company.company_code ?? "");
  return parts.join(" · ");
}
