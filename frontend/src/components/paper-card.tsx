"use client";

import {
  ArrowUpRight,
  BarChart3,
  Code2,
  ExternalLink,
  FileText,
  Github,
} from "lucide-react";
import Link from "next/link";
import type { PaperPreview } from "@/lib/api";
import { SavedPaperButton } from "@/components/saved-paper-button";
import { InlineMathContent } from "@/components/markdown-content";

function getAuthors(authors: PaperPreview["authors"]): string[] {
  if (!authors) return [];
  return Array.isArray(authors)
    ? authors
    : authors.split(/\s*,\s*/).filter(Boolean);
}

function getSummary(paper: PaperPreview): string {
  return (
    paper.insight_summary?.tldr_problem ??
    paper.abstract_excerpt ??
    paper.abstract ??
    "No abstract available."
  );
}

function formattedDate(value?: string): string {
  if (!value) return "Date unavailable";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return value.slice(0, 10);
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(parsed);
}

function repositoryLabel(repositoryUrl: string): string {
  try {
    return new URL(repositoryUrl).pathname.replace(/^\/|\/$/g, "");
  } catch {
    return repositoryUrl;
  }
}

export function PaperCard({
  paper,
  index,
  onSelectMethod,
}: Readonly<{
  paper: PaperPreview;
  index?: number;
  onSelectMethod?: (method: string) => void;
}>) {
  const categories = paper.categories ?? [];
  const signals = paper.match_signals ?? [];
  const authors = getAuthors(paper.authors);
  const visibleAuthors = authors.slice(0, 4);
  const additionalAuthors = Math.max(0, authors.length - visibleAuthors.length);
  const paperHref = `/papers/${encodeURIComponent(paper.arxiv_id)}`;
  const summary = getSummary(paper);
  const tasks = paper.insight_summary?.tasks ?? [];
  const methods = paper.insight_summary?.methods ?? [];
  const insightSummary = paper.insight_summary;
  const repository = insightSummary?.has_code
    ? insightSummary.top_repo
    : null;

  return (
    <article className="surface-card group rounded-xl p-4 transition duration-200 hover:border-zinc-700/80 hover:bg-zinc-900/90 sm:p-5">
      <div className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[10px] text-zinc-600 sm:text-[11px]">
        {typeof index === "number" && (
          <span className="text-zinc-700">{String(index + 1).padStart(2, "0")}</span>
        )}
        <span>arXiv:{paper.arxiv_id}</span>
        <span className="text-zinc-800">·</span>
        <span>{formattedDate(paper.published_date)}</span>
        {categories[0] && (
          <>
            <span className="text-zinc-800">·</span>
            <span className="rounded border border-zinc-800 bg-zinc-900/70 px-1.5 py-0.5 text-zinc-500">
              {categories[0]}
            </span>
          </>
        )}
      </div>

      <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_230px] md:gap-6">
        <div className="min-w-0">
          <h2 className="text-[15px] font-semibold leading-[1.5] tracking-[-0.02em] text-zinc-100 sm:text-base">
            <Link
              href={paperHref}
              className="focus-ring rounded-sm transition-colors hover:text-indigo-100"
            >
              <InlineMathContent>{paper.title}</InlineMathContent>
            </Link>
          </h2>

          <div className="mt-1.5 flex items-center gap-2 text-[10px] leading-relaxed text-zinc-500 sm:text-[11px]">
            <FileText size={11} className="shrink-0 text-zinc-700" />
            <span className="line-clamp-1">
              {visibleAuthors.length > 0
                ? visibleAuthors.join(", ")
                : "Unknown authors"}
              {additionalAuthors > 0 ? ` +${additionalAuthors} more` : ""}
            </span>
          </div>

          <p className="mt-3 line-clamp-2 text-[11px] leading-[1.75] text-zinc-400 sm:text-xs">
            {summary}
          </p>

          {(tasks.length > 0 || methods.length > 0 || signals.length > 0) && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              {tasks.slice(0, 4).map((task) => (
                <Link
                  key={task}
                  href={`/tasks?task=${encodeURIComponent(task)}`}
                  className="focus-ring rounded-md border border-indigo-300/15 bg-indigo-300/[0.045] px-2 py-1 text-[9px] text-indigo-100/75 transition hover:border-indigo-300/30 hover:text-indigo-100"
                >
                  {task}
                </Link>
              ))}
              {methods.slice(0, 4).map((method) => (
                <button
                  type="button"
                  key={method}
                  onClick={() => onSelectMethod?.(method)}
                  disabled={!onSelectMethod}
                  className="focus-ring rounded-md border border-zinc-800 bg-zinc-950/45 px-2 py-1 font-mono text-[9px] text-zinc-500 transition hover:border-zinc-700 hover:text-zinc-300 disabled:cursor-default disabled:hover:border-zinc-800 disabled:hover:text-zinc-500"
                >
                  {method}
                </button>
              ))}
              {signals.slice(0, 1).map((signal, signalIndex) => (
                <span
                  key={`${signal.term ?? signal.topic ?? "signal"}-${signalIndex}`}
                  title={signal.evidence_excerpt}
                  className="rounded-md border border-indigo-400/15 bg-indigo-400/[0.05] px-2 py-1 text-[9px] text-indigo-200/70"
                >
                  {signal.term ?? signal.topic ?? "Radar match"}
                </span>
              ))}
            </div>
          )}
        </div>

        <aside className="flex min-w-0 flex-col gap-2 border-t border-zinc-800/70 pt-3 md:border-l md:border-t-0 md:pl-5 md:pt-0">
          {repository && (
            <a
              href={repository}
              target="_blank"
              rel="noreferrer"
              title={repository}
              className="focus-ring inline-flex max-w-full items-center gap-1.5 self-start rounded-full border border-emerald-300/15 bg-emerald-300/[0.045] px-2.5 py-1.5 text-[10px] text-emerald-100/80 transition hover:border-emerald-300/30 hover:text-emerald-100"
            >
              <Github size={12} className="shrink-0" />
              <span className="truncate">{repositoryLabel(repository)}</span>
              <ExternalLink size={10} className="shrink-0 opacity-60" />
            </a>
          )}
          {(insightSummary?.huggingface_count ?? 0) > 0 && (
            <span className="inline-flex items-center gap-1.5 self-start rounded-full border border-amber-200/10 bg-amber-200/[0.035] px-2.5 py-1.5 text-[10px] text-amber-100/65">
              <span aria-hidden="true">🤗</span>
              {insightSummary?.huggingface_count} artifacts
            </span>
          )}
          {(insightSummary?.benchmarks_count ?? paper.benchmarks_count ?? 0) > 0 && (
            <Link
              href={`${paperHref}#results`}
              className="focus-ring inline-flex items-center gap-1.5 self-start rounded-full border border-sky-300/15 bg-sky-300/[0.04] px-2.5 py-1.5 text-[10px] text-sky-100/75 transition hover:border-sky-300/30 hover:text-sky-100"
            >
              <BarChart3 size={11} />
              {insightSummary?.benchmarks_count ?? paper.benchmarks_count} benchmarks
            </Link>
          )}

          <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-1 md:pt-3">
            <Link
              href={paperHref}
              className="focus-ring inline-flex h-8 items-center gap-1.5 rounded-lg bg-zinc-100 px-2.5 text-[10px] font-medium text-zinc-900 transition hover:bg-white"
            >
              Open paper <ArrowUpRight size={12} />
            </Link>
            <Link
              href="/match"
              title="Match this research to a project"
              aria-label="Open project matcher"
              className="focus-ring inline-flex h-8 items-center gap-1 rounded-lg border border-zinc-800 px-2 text-[10px] text-zinc-500 transition hover:border-zinc-700 hover:text-zinc-200"
            >
              <Code2 size={12} /> Match
            </Link>
            <SavedPaperButton arxivId={paper.arxiv_id} compact />
          </div>
        </aside>
      </div>
    </article>
  );
}
