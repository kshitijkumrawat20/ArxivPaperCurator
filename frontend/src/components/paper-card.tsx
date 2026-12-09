"use client";

import { ArrowUpRight, BarChart3, Code2 } from "lucide-react";
import Link from "next/link";
import type { PaperPreview } from "@/lib/api";
import { SavedPaperButton } from "@/components/saved-paper-button";
import { InlineMathContent } from "@/components/markdown-content";
import { GitHubIcon, HuggingFaceIcon } from "@/components/brand-icons";
import { PaperThumbnail } from "@/components/paper-thumbnail";

function authorsOf(authors: PaperPreview["authors"]) {
  return !authors ? [] : Array.isArray(authors) ? authors : authors.split(/\s*,\s*/).filter(Boolean);
}
function dateOf(value?: string) {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value.slice(0, 10) : new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(date);
}
function repoLabel(url: string) {
  try { return new URL(url).pathname.replace(/^\/|\/$/g, ""); } catch { return url; }
}

const taskColors = [
  "border-orange-400/30 bg-orange-400/15 text-orange-200",
  "border-fuchsia-400/30 bg-fuchsia-400/15 text-fuchsia-200",
  "border-sky-400/30 bg-sky-400/15 text-sky-200",
];

export function PaperCard({ paper, index, onSelectMethod }: Readonly<{ paper: PaperPreview; index?: number; onSelectMethod?: (method: string) => void }>) {
  const authors = authorsOf(paper.authors);
  const summary = paper.insight_summary?.tldr_problem ?? paper.abstract_excerpt ?? paper.abstract ?? "No abstract available.";
  const tasks = paper.insight_summary?.tasks ?? [];
  const methods = paper.insight_summary?.methods ?? [];
  const repo = paper.insight_summary?.top_repo;
  const artifacts = paper.insight_summary?.huggingface_count ?? 0;
  const benchmarks = paper.insight_summary?.benchmarks_count ?? paper.benchmarks_count ?? 0;
  const href = `/papers/${encodeURIComponent(paper.arxiv_id)}`;

  return (
    <article className="surface-card rounded-lg p-4 transition hover:border-zinc-700 sm:p-5">
      <div className="grid items-start gap-5 sm:grid-cols-[144px_minmax(0,1fr)] xl:grid-cols-[160px_minmax(0,1fr)_140px]">
        <PaperThumbnail key={paper.arxiv_id} arxivId={paper.arxiv_id} title={paper.title} className="mx-auto w-32 sm:mx-0 sm:w-full" />
        <div className="min-w-0">
          <div className="mb-2 flex flex-wrap gap-x-2 font-mono text-[10px] text-zinc-400">
            {typeof index === "number" && <span>{String(index + 1).padStart(2, "0")}</span>}
            <span>arXiv:{paper.arxiv_id}</span>
            {paper.categories?.[0] && <><span>·</span><span>{paper.categories[0]}</span></>}
          </div>
          <h2 className="font-serif text-xl font-semibold leading-tight text-zinc-100 lg:text-2xl">
            <Link href={href} className="focus-ring rounded-sm hover:text-cyan-300"><InlineMathContent>{paper.title}</InlineMathContent></Link>
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-zinc-400">
            {authors.slice(0, 3).join(", ") || "Unknown authors"}
            {authors.length > 3 && `, +${authors.length - 3} authors`} · {dateOf(paper.published_date)}
          </p>
          <p className="mt-3 line-clamp-3 text-sm leading-relaxed text-zinc-300">{summary}</p>
          <div className="mt-4 flex flex-wrap gap-1.5">
            {tasks.slice(0, 4).map((task, taskIndex) => (
              <Link key={task} href={`/tasks?task=${encodeURIComponent(task)}`} className={`focus-ring rounded border px-2 py-1 font-mono text-[10px] ${taskColors[taskIndex % taskColors.length]}`}>{task}</Link>
            ))}
            {methods.slice(0, 5).map(method => onSelectMethod ? (
              <button type="button" key={method} onClick={() => onSelectMethod(method)} className="focus-ring rounded border border-zinc-700 bg-zinc-800/50 px-2 py-1 font-mono text-[10px] text-zinc-200 hover:border-zinc-500">{method}</button>
            ) : (
              <Link key={method} href={`/discover?method=${encodeURIComponent(method)}`} className="focus-ring rounded border border-zinc-700 bg-zinc-800/50 px-2 py-1 font-mono text-[10px] text-zinc-200">{method}</Link>
            ))}
          </div>
        </div>
        <aside className="flex flex-wrap items-center gap-3 border-t border-zinc-800 pt-3 sm:col-span-2 xl:col-span-1 xl:flex-col xl:items-stretch xl:border-l xl:border-t-0 xl:pl-4 xl:pt-1">
          {repo && <a href={repo} target="_blank" rel="noreferrer" title={repoLabel(repo)} className="focus-ring flex min-w-0 items-center gap-2 text-xs text-zinc-200 hover:text-cyan-300"><GitHubIcon size={18} className="shrink-0" /><span className="break-all">{repoLabel(repo)}</span></a>}
          {artifacts > 0 && <Link href={href} className="focus-ring flex items-center gap-2 text-xs text-amber-200"><HuggingFaceIcon size={22} /><span><strong className="text-base">{artifacts}</strong> artifacts</span></Link>}
          {benchmarks > 0 && <Link href={`${href}?tab=benchmarks`} className="focus-ring flex items-center gap-2 text-xs text-sky-200"><BarChart3 size={17} />{benchmarks} results</Link>}
          <div className="flex flex-wrap items-center gap-2 xl:mt-3">
            <Link href={href} className="focus-ring inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200">Open paper <ArrowUpRight size={13} /></Link>
            <SavedPaperButton arxivId={paper.arxiv_id} compact />
            <Link href="/match" aria-label="Match this research to a project" className="focus-ring rounded p-1 text-zinc-400 hover:text-zinc-200"><Code2 size={14} /></Link>
          </div>
        </aside>
      </div>
    </article>
  );
}
