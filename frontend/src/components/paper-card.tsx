"use client";

import { ArrowUpRight, BarChart3, Code2, FileText } from "lucide-react";
import Link from "next/link";
import type { PaperPreview } from "@/lib/api";
import { PaperVoteButton } from "@/components/paper-vote-button";
import { SavedPaperButton } from "@/components/saved-paper-button";
import { InlineMathContent } from "@/components/markdown-content";
import { GitHubIcon, HuggingFaceIcon } from "@/components/brand-icons";
import { PaperThumbnail } from "@/components/paper-thumbnail";

// Some arXiv titles contain adjacent styled and plain copies of a math expression.
function displayTitle(title: string) {
  return title.replace(/([\u{1D400}-\u{1D7FF}]+(?:\s*\d+)?)\s+([\p{L}\d]+(?:\s*\d+)?)/gu,
    (original, styled: string, plain: string) =>
      styled.normalize("NFKC").replace(/\s/g, "") === plain.replace(/\s/g, "") ? plain : original);
}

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

export function PaperCard({ paper, index, onSelectMethod }: Readonly<{ paper: PaperPreview; index?: number; onSelectMethod?: (method: string) => void }>) {
  const authors = authorsOf(paper.authors);
  const summary = paper.insight_summary?.tldr_problem || paper.abstract_excerpt || paper.abstract;
  const tasks = paper.insight_summary?.tasks ?? [];
  const methods = paper.insight_summary?.methods ?? [];
  const repo = paper.insight_summary?.top_repo;
  const artifacts = paper.insight_summary?.huggingface_count ?? 0;
  const benchmarks = paper.insight_summary?.benchmarks_count ?? paper.benchmarks_count ?? 0;
  const href = `/papers/${encodeURIComponent(paper.arxiv_id)}`;

  const category = paper.categories?.[0];
  const hasCode = repo || paper.insight_summary?.has_code || paper.has_code;

  return (
    <article className="journal-paper" aria-label={paper.title}>
      <div className="journal-row">
        <div className="journal-paper-visual">
          <PaperThumbnail arxivId={paper.arxiv_id} title={paper.title} className="journal-preview" />
        </div>
        <div className="journal-text">
          <div className="journal-meta">
            {category && (
              <Link href={`/discover?category=${encodeURIComponent(category)}`} className="category-link">
                {category}
              </Link>
            )}
            <time dateTime={paper.published_date}>{dateOf(paper.published_date)}</time>
            <span className="journal-id">arXiv:{paper.arxiv_id}</span>
            {typeof index === "number" && <span className="sr-only">Paper {index + 1}</span>}
          </div>
          <h2><Link href={href}><InlineMathContent>{displayTitle(paper.title)}</InlineMathContent></Link></h2>
          <p className="journal-byline" title={authors.join(", ")}>
            {authors.slice(0,3).join(", ") || "Unknown authors"}
            {authors.length > 3 && <span> +{authors.length - 3} more</span>}
          </p>
        </div>
        <div className="journal-save"><SavedPaperButton arxivId={paper.arxiv_id} compact /></div>
        <div className="journal-detail">
          {summary && <p className="journal-summary line-clamp-3">{summary}</p>}
          {(tasks.length > 0 || methods.length > 0) && (
            <div className="journal-tags">
              {tasks.slice(0, 4).map(task => (
                <Link key={task} href={`/tasks?task=${encodeURIComponent(task)}`} data-task>{task}</Link>
              ))}
              {methods.slice(0, 5).map(method => onSelectMethod ? (
                <button type="button" key={method} onClick={() => onSelectMethod(method)}>{method}</button>
              ) : (
                <Link key={method} href={`/discover?method=${encodeURIComponent(method)}`}>{method}</Link>
              ))}
            </div>
          )}
        </div>
        <footer className="journal-metrics">
          <PaperVoteButton paper={paper} />
          <Link href={href} className="open-paper">Read paper <ArrowUpRight size={14} /></Link>
          <a href={paper.pdf_url || `https://arxiv.org/pdf/${encodeURIComponent(paper.arxiv_id)}`} target="_blank" rel="noreferrer">
            <FileText size={15} /> PDF
          </a>
          {repo ? (
            <a href={repo} target="_blank" rel="noreferrer" title={repoLabel(repo)}><GitHubIcon size={15} /> Code</a>
          ) : hasCode && <Link href={`${href}?tab=code`}><GitHubIcon size={15} /> Code</Link>}
          {artifacts > 0 && <Link href={`${href}?tab=code`}><HuggingFaceIcon size={17} />{artifacts} {artifacts === 1 ? "artifact" : "artifacts"}</Link>}
          {benchmarks > 0 && <Link href={`${href}?tab=benchmarks`}><BarChart3 size={15} />{benchmarks} {benchmarks === 1 ? "result" : "results"}</Link>}
          <Link href="/match" prefetch={false} aria-label="Open Project Matcher" title="Open Project Matcher"><Code2 size={16}/></Link>
        </footer>
      </div>
    </article>
  );
}
