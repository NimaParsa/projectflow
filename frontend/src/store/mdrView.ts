import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface SavedView { name: string; filters: Record<string, string | boolean | undefined>; hidden: string[]; ordering: string }
/** hidden === null means "never customised" (the page then applies its default columns); [] means "show every column". */
interface ProjectView { hidden: string[] | null; views: SavedView[] }

interface MdrViewState {
  byProject: Record<string, ProjectView>;
  setHidden: (pid: string, hidden: string[]) => void;
  saveView: (pid: string, view: SavedView) => void;
  deleteView: (pid: string, name: string) => void;
}

const empty: ProjectView = { hidden: null, views: [] };
export const selectProjectView = (s: MdrViewState, pid: string): ProjectView => s.byProject[pid] ?? empty;

/** Column visibility and saved views are per project and kept in the browser. */
export const useMdrView = create<MdrViewState>()(
  persist(
    (set) => ({
      byProject: {},
      setHidden: (pid, hidden) => set((s) => ({ byProject: { ...s.byProject, [pid]: { ...(s.byProject[pid] ?? empty), hidden } } })),
      saveView: (pid, view) => set((s) => {
        const cur = s.byProject[pid] ?? empty;
        return { byProject: { ...s.byProject, [pid]: { ...cur, views: [...cur.views.filter((v) => v.name !== view.name), view] } } };
      }),
      deleteView: (pid, name) => set((s) => {
        const cur = s.byProject[pid] ?? empty;
        return { byProject: { ...s.byProject, [pid]: { ...cur, views: cur.views.filter((v) => v.name !== name) } } };
      }),
    }),
    { name: "pf-mdr-views" },
  ),
);
