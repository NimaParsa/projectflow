import { create } from "zustand";
import { persist } from "zustand/middleware";

interface CurrentProjectState { projectId: string | null; setProjectId: (id: string | null) => void }

export const useCurrentProjectId = create<CurrentProjectState>()(
  persist((set) => ({ projectId: null, setProjectId: (projectId) => set({ projectId }) }), { name: "pf-current-project" }),
);
