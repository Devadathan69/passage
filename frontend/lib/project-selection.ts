import { create } from "zustand";

export const useProjectSelection = create<{
  id: string | null;
  selectProject: (id: string) => void;
}>((set) => ({
  id: null,
  selectProject: (id) => set({ id }),
}));
