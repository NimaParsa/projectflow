import type { ReactNode } from "react";

import type { Project } from "../api/resources";
import { useCan } from "../hooks/useProjects";

/** Hides UI the user cannot use. This is a convenience only; authorization is enforced by the API. */
export default function Can({ perm, project, children }: { perm: string; project?: Project; children: ReactNode }) {
  return useCan(perm, project) ? <>{children}</> : null;
}
