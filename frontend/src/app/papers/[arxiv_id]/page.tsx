"use client";

import { useParams } from "next/navigation";
import { PaperWorkspace } from "@/components/paper-workspace";

export default function PaperWorkspacePage() {
  const { arxiv_id: arxivId } = useParams<{ arxiv_id: string }>();
  return <PaperWorkspace key={arxivId} arxivId={arxivId} />;
}
