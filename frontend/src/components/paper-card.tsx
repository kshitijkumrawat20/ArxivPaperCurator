"use client";

import { ArrowUpRight, FileText } from "lucide-react";
import type { PaperPreview } from "@/lib/api";
import { usePaperWorkbench } from "@/components/workbench-context";

function getAuthors(authors: PaperPreview["authors"]): string {
  if (!authors) return "Unknown authors";
  return Array.isArray(authors) ? authors.join(", ") : authors;
}

function getSummary(paper: PaperPreview): string {
  return paper.abstract_excerpt ?? paper.abstract ?? "No abstract available.";
}

function getScore(paper: PaperPreview): number | undefined {
  return (
    paper.fusion_score ??
    paper.search_score ??
    paper.score ??
    undefined
  );
}

export function PaperCard({
  paper,
  index,
}: Readonly<{ paper: PaperPreview; index?: number }>) {
  const { openPaper } = usePaperWorkbench();
  const categories = paper.categories ?? [];
  const signals = paper.match_signals ?? [];
  const score = getScore(paper);

  return (
    <button
      type="button"
      onClick={() => openPaper(paper)}
      className="surface-card group focus-ring w-full rounded-xl p-5 text-left transition duration-200 hover:-translate-y-0.5 hover:border-zinc-700 hover:bg-zinc-900/90"
    >
      <div className="mb-3 flex items-start justify-between gap-4">
        <div className="flex min-w-0 items-center gap-2 text-[11px] text-zinc-500">
          {typeof index === "number" && (
            <span className="font-mono text-zinc-600">
              {String(index + 1).padStart(2, "0")}
            </span>
          )}
          <span className="truncate font-mono">{paper.arxiv_id}</span>
          {paper.published_date && (
            <>
              <span className="text-zinc-700">·</span>
              <span className="shrink-0">
                {paper.published_date.slice(0, 10)}
              </span>
            </>
          )}
        </div>
        <ArrowUpRight
          size={15}
          className="shrink-0 text-zinc-700 transition group-hover:text-indigo-300"
        />
      </div>
      <h3 className="mb-2 line-clamp-2 text-[15px] font-semibold leading-6 tracking-[-0.02em] text-zinc-100">
        {paper.title}
      </h3>
      <p className="mb-4 line-clamp-3 text-[12px] leading-[1.7] text-zinc-500">
        {getSummary(paper)}
      </p>
      <div className="mb-4 flex items-center gap-2 text-[11px] text-zinc-600">
        <FileText size={12} />
        <span className="line-clamp-1">{getAuthors(paper.authors)}</span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {categories.slice(0, 3).map((category) => (
          <span
            key={category}
            className="rounded-md border border-zinc-800 bg-zinc-900/80 px-2 py-1 font-mono text-[10px] text-zinc-500"
          >
            {category}
          </span>
        ))}
        {(paper.matched_topics ?? []).slice(0, 2).map((topic) => (
          <span
            key={topic}
            className="rounded-md border border-indigo-400/15 bg-indigo-400/[0.07] px-2 py-1 text-[10px] text-indigo-200/80"
          >
            {topic}
          </span>
        ))}
        {score !== undefined && (
          <span className="ml-auto font-mono text-[10px] text-emerald-300/70">
            {score >= 0.01 && score < 1 ? score.toFixed(4) : score.toFixed(2)}
          </span>
        )}
      </div>
      {signals.length > 0 && (
        <div className="mt-4 border-t border-zinc-800/70 pt-3 text-[11px] leading-relaxed text-zinc-600">
          <span className="text-zinc-500">
            {signals[0].term ?? signals[0].topic ?? "Evidence"}:
          </span>{" "}
          {signals[0].evidence_excerpt}
        </div>
      )}
    </button>
  );
}
