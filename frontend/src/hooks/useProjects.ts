import { useQuery } from "@tanstack/react-query";

import { projectsApi, type Project } from "../api/resources";
import { useAuth } from "../store/auth";
import { useCurrentProjectId } from "../store/project";

export function useProjects() {
  return useQuery({ queryKey: ["projects"], queryFn: projectsApi.list });
}

/** The selected project (falls back to the first one the user can access). */
export function useCurrentProject(): Project | undefined {
  const { data } = useProjects();
  const id = useCurrentProjectId((s) => s.projectId);
  return data?.find((p) => p.id === id) ?? data?.[0];
}

/** UI hint only: the backend re-checks every permission. */
export function hasPerm(project: Project | undefined, code: string): boolean {
  return !!project?.my_permissions.includes(code);
}

export function useCan(code: string, project?: Project): boolean {
  const current = useCurrentProject();
  return hasPerm(project ?? current, code);
}

export function useCanCreateCompany(): boolean {
  const user = useAuth((s) => s.user);
  const { data } = useProjects();
  return !!user?.is_superuser || !!data?.some((p) => hasPerm(p, "project.manage"));
}
