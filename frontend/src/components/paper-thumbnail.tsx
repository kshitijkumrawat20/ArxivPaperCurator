"use client";

import { useState } from "react";
import { FileText } from "lucide-react";
import { paperThumbnailUrl } from "@/lib/api";

export function PaperThumbnail({ arxivId, title, className = "" }: Readonly<{ arxivId: string; title: string; className?: string }>) {
  const [failedId, setFailedId] = useState<string | null>(null);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  return (
    <a href={`https://arxiv.org/pdf/${encodeURIComponent(arxivId)}`} target="_blank" rel="noreferrer" aria-label={`Open PDF: ${title}`} className={`focus-ring relative block aspect-[3/4] shrink-0 overflow-hidden rounded-sm border border-zinc-700 bg-zinc-900 ${className}`}>
      <div className="preview-cover">
        <span>arXiv</span>
        <strong>{title}</strong>
        <div aria-hidden="true" />
        <span><FileText size={13} strokeWidth={1.5} /> Open PDF</span>
      </div>
      {failedId !== arxivId && (
        // The API returns an already-sized PNG; no additional image proxy is needed.
        // eslint-disable-next-line @next/next/no-img-element
        <img key={arxivId} src={paperThumbnailUrl(arxivId)} alt={`First page of ${title}`} width={480} height={640} loading="lazy" decoding="async" onLoad={() => setLoadedId(arxivId)} onError={() => setFailedId(arxivId)} className={`relative h-full w-full object-contain ${loadedId === arxivId ? "opacity-100" : "opacity-0"}`} />
      )}
    </a>
  );
}
