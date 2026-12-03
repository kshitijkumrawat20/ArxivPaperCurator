"use client";

import { createContext, useContext, useState } from "react";
import type { PaperPreview } from "@/lib/api";

interface WorkbenchContextValue {
  paper: PaperPreview | null;
  openPaper: (paper: PaperPreview) => void;
  closePaper: () => void;
}

const WorkbenchContext = createContext<WorkbenchContextValue | null>(null);

export function WorkbenchProvider({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const [paper, setPaper] = useState<PaperPreview | null>(null);
  return (
    <WorkbenchContext.Provider
      value={{
        paper,
        openPaper: setPaper,
        closePaper: () => setPaper(null),
      }}
    >
      {children}
    </WorkbenchContext.Provider>
  );
}

export function usePaperWorkbench() {
  const context = useContext(WorkbenchContext);
  if (!context) {
    throw new Error("usePaperWorkbench must be used inside WorkbenchProvider");
  }
  return context;
}
