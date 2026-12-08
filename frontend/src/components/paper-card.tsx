"use client";

import { ArrowUpRight, BarChart3, Code2, FileText } from "lucide-react";
import Link from "next/link";
import type { PaperPreview } from "@/lib/api";
import { SavedPaperButton } from "@/components/saved-paper-button";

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
  const categories = paper.categories ?? [];
  const signals = paper.match_signals ?? [];
  const score = getScore(paper);

  return (
    <article className="surface-card group relative w-full rounded-xl transition duration-200 hover:-translate-y-0.5 hover:border-zinc-700/80 hover:bg-zinc-900/90 hover:shadow-[0_20px_56px_rgba(79,70,229,0.08)]">
      <Link
        href={`/papers/${encodeURIComponent(paper.arxiv_id)}`}
        className="focus-ring block rounded-xl p-5 pr-14 text-left"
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
        {paper.has_code && (
          <span
            title="Code repository linked"
            className="inline-flex items-center gap-1 rounded-md border border-emerald-300/15 bg-emerald-300/[0.045] px-2 py-1 text-[10px] text-emerald-200/75"
          >
            <Code2 size={10} /> Code
          </span>
        )}
        {paper.benchmarks_count !== undefined && paper.benchmarks_count > 0 && (
          <span
            title={`${paper.benchmarks_count} benchmark results`}
            className="inline-flex items-center gap-1 rounded-md border border-sky-300/15 bg-sky-300/[0.045] px-2 py-1 text-[10px] text-sky-200/75"
          >
            <BarChart3 size={10} /> Benchmarks
          </span>
        )}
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
      </Link>
      <div className="absolute right-4 top-4">
        <SavedPaperButton arxivId={paper.arxiv_id} />
      </div>
    </article>
  );
}
