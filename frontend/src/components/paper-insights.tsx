"use client";

import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BarChart3,
  Code2,
  Cpu,
  Database,
  ExternalLink,
  Github,
  Sigma,
} from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { MarkdownContent } from "@/components/markdown-content";
import type { PaperInsights } from "@/lib/api";

function SkeletonBar({ className = "" }: Readonly<{ className?: string }>) {
  return <div className={`skeleton-shimmer rounded-md ${className}`} />;
}

export function PaperInsightsSkeleton() {
  return (
    <div aria-label="Loading paper insights" role="status" className="space-y-4">
      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <div
            key={index}
            className="rounded-xl border border-zinc-800 bg-zinc-900/80 p-3.5"
          >
            <SkeletonBar className="mb-3 h-2.5 w-20" />
            <SkeletonBar className="mb-2 h-3 w-full" />
            <SkeletonBar className="mb-2 h-3 w-[88%]" />
            <SkeletonBar className="h-3 w-[70%]" />
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-4">
        <SkeletonBar className="mb-4 h-3 w-36" />
        <SkeletonBar className="mb-2 h-3 w-full" />
        <SkeletonBar className="mb-2 h-3 w-[84%]" />
      </div>
    </div>
  );
}

export function PaperTriageBanner({
  insights,
}: Readonly<{ insights: PaperInsights }>) {
  const cards = [
    { label: "Problem", content: insights.triage.problem },
    { label: "Core Delta", content: insights.triage.core_delta },
    { label: "Main Result", content: insights.triage.main_result },
  ];

  return (
    <section aria-label="30-second paper triage" className="mb-7">
      <div className="mb-2 flex items-center justify-between gap-3">
        <div>
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-zinc-400">
            Paper intelligence
          </p>
          <h2 className="mt-1 text-sm font-medium text-zinc-100">
            30-second triage
          </h2>
        </div>
        <span className="rounded-full border border-zinc-800 bg-zinc-900/80 px-2 py-1 font-mono text-[9px] text-zinc-400">
          RESEARCH SNAPSHOT
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map(({ label, content }) => (
          <article
            key={label}
            className="rounded-xl border border-zinc-800 bg-zinc-900/80 p-3.5 transition-colors hover:border-zinc-700/80"
          >
            <h3 className="mb-2 font-mono text-[9px] uppercase tracking-[0.12em] text-zinc-400">
              {label}
            </h3>
            <p className="text-[11px] leading-[1.75] text-zinc-300">
              {content || "Not reported in the available paper text."}
            </p>
          </article>
        ))}
        <article className="rounded-xl border border-zinc-800 bg-zinc-900/80 p-3.5 transition-colors hover:border-zinc-700/80">
          <h3 className="mb-2 font-mono text-[9px] uppercase tracking-[0.12em] text-zinc-400">
            Limitations
          </h3>
          {insights.triage.limitations.length > 0 ? (
            <ul className="list-disc space-y-1 pl-3.5 text-[11px] leading-[1.65] text-zinc-300 marker:text-zinc-400">
              {insights.triage.limitations.slice(0, 3).map((limitation) => (
                <li key={limitation}>{limitation}</li>
              ))}
            </ul>
          ) : (
            <p className="text-[11px] leading-[1.75] text-zinc-400">
              No limitations were identified in the available text.
            </p>
          )}
        </article>
      </div>
    </section>
  );
}

function findHyperparameter(
  hyperparameters: Record<string, string>,
  matcher: RegExp,
): string {
  const entry = Object.entries(hyperparameters).find(([key]) =>
    matcher.test(key),
  );
  return entry?.[1] ?? "";
}

export function CodeAndReproCard({
  insights,
  title,
}: Readonly<{ insights: PaperInsights; title: string }>) {
  const repositories = insights.code_repositories;
  const hasOfficialRepository = repositories.some((repo) => repo.is_official);
  const specs = insights.reproducibility_specs;
  const hyperparameters = specs.hyperparameters;
  const knownKeys = [
    /^(learning.?rate|lr)$/i,
    /^batch.?size$/i,
    /^(parameters|model.?parameters|#params)$/i,
  ];
  const additionalHyperparameters = Object.entries(hyperparameters).filter(
    ([key]) => !knownKeys.some((matcher) => matcher.test(key)),
  );
  const rows = [
    {
      label: "Datasets",
      value: specs.datasets.join(", "),
      icon: Database,
    },
    {
      label: "Compute",
      value: specs.compute_hardware ?? "",
      icon: Cpu,
    },
    {
      label: "Learning rate",
      value: findHyperparameter(hyperparameters, knownKeys[0]),
      icon: null,
    },
    {
      label: "Batch size",
      value: findHyperparameter(hyperparameters, knownKeys[1]),
      icon: null,
    },
    {
      label: "Parameters",
      value:
        specs.model_parameters ??
        findHyperparameter(hyperparameters, knownKeys[2]),
      icon: null,
    },
    {
      label: "Hyperparameters",
      value:
        additionalHyperparameters.length > 0
          ? additionalHyperparameters
              .map(([key, value]) => `${key}: ${value}`)
              .join("; ")
          : "No additional values reported",
      icon: null,
    },
  ];
  const searchUrl = `https://github.com/search?q=${encodeURIComponent(`${title} arXiv code`)}&type=repositories`;

  return (
    <section className="space-y-5">
      <div>
        <div className="mb-3 flex items-center gap-2">
          <Code2 size={14} className="text-zinc-300" />
          <h2 className="text-sm font-semibold text-zinc-100">Code &amp; Models</h2>
        </div>
        {!hasOfficialRepository && (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2.5">
            <span className="text-[10px] text-zinc-300">
              No official repository linked
            </span>
            <a
              href={searchUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[10px] text-cyan-400 transition hover:text-cyan-300"
            >
              Search GitHub <ExternalLink size={10} />
            </a>
          </div>
        )}
        {repositories.length > 0 ? (
          <div className="space-y-2">
            {repositories.map((repository) => {
              const isHuggingFace = repository.url.includes("huggingface.co");
              return (
                <a
                  key={repository.url}
                  href={repository.url}
                  target="_blank"
                  rel="noreferrer"
                  className="group block rounded-xl border border-zinc-800 bg-zinc-950/60 p-3.5 transition hover:border-zinc-700/80 hover:bg-zinc-900/80"
                >
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-wider text-zinc-400">
                      {isHuggingFace ? <Code2 size={11} /> : <Github size={11} />}
                      {isHuggingFace ? "Hugging Face" : "GitHub"}
                      {repository.is_official && (
                        <span className="rounded border border-emerald-500/30 bg-emerald-500/15 px-1.5 py-0.5 text-[8px] text-emerald-300">
                          OFFICIAL
                        </span>
                      )}
                    </span>
                    <ExternalLink
                      size={11}
                      className="text-zinc-400 transition group-hover:text-zinc-300"
                    />
                  </div>
                  <div className="break-all text-xs font-medium text-zinc-200">
                    {repository.owner}/{repository.repo}
                  </div>
                  {repository.description && (
                    <p className="mt-1.5 line-clamp-2 text-[10px] leading-relaxed text-zinc-400">
                      {repository.description}
                    </p>
                  )}
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {repository.stars !== null && (
                      <span className="rounded-md border border-zinc-800 bg-zinc-900/70 px-2 py-1 font-mono text-[9px] text-zinc-400">
                        ★ {repository.stars.toLocaleString()}
                      </span>
                    )}
                    {repository.language && (
                      <span className="rounded-md border border-zinc-800 bg-zinc-900/70 px-2 py-1 font-mono text-[9px] text-zinc-400">
                        {repository.language}
                      </span>
                    )}
                  </div>
                </a>
              );
            })}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-zinc-800 bg-zinc-950/60 text-zinc-300 px-4 py-6 text-center">
            <Github size={16} className="mx-auto text-zinc-400" />
            <p className="mt-2 text-[10px] text-zinc-300">
              No repository links were found in the paper.
            </p>
          </div>
        )}
        {insights.huggingface_links.length > 0 && (
          <div className="mt-4">
            <h3 className="mb-2 font-mono text-[9px] uppercase tracking-[0.14em] text-zinc-400">
              Hugging Face artifacts
            </h3>
            <div className="space-y-2">
              {insights.huggingface_links.map((artifact) => {
                const Icon =
                  artifact.type === "dataset"
                    ? Database
                    : artifact.type === "model"
                      ? Cpu
                      : Code2;
                return (
                  <a
                    href={artifact.url}
                    target="_blank"
                    rel="noreferrer"
                    key={`${artifact.type}-${artifact.id}-${artifact.url}`}
                    className="group flex min-w-0 items-center justify-between gap-3 rounded-xl border border-zinc-800 bg-zinc-950/60 p-3 transition hover:border-zinc-700/80 hover:bg-zinc-900/80"
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <Icon size={12} className="shrink-0 text-amber-300" />
                      <span className="truncate text-[10px] text-zinc-300">
                        {artifact.id}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      <span className="rounded border border-amber-500/30 bg-amber-500/15 px-1.5 py-0.5 font-mono text-[8px] uppercase text-amber-300">
                        {artifact.type[0].toUpperCase() + artifact.type.slice(1)}
                      </span>
                      <ExternalLink
                        size={10}
                        className="text-zinc-400 transition group-hover:text-zinc-300"
                      />
                    </span>
                  </a>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-zinc-800 bg-zinc-950/60">
        <div className="border-b border-zinc-800 px-3.5 py-3">
          <h3 className="font-mono text-[9px] uppercase tracking-[0.14em] text-zinc-400">
            Reproducibility &amp; Implementation Specs
          </h3>
        </div>
        <dl className="divide-y divide-zinc-800/60 px-3.5">
          {rows.map(({ label, value, icon: Icon }) => (
            <div
              key={label}
              className="grid grid-cols-[minmax(92px,0.7fr)_minmax(0,1.3fr)] gap-3 py-2.5 text-[10px]"
            >
              <dt className="flex items-start gap-1.5 text-zinc-400">
                {Icon && <Icon size={11} className="mt-0.5 shrink-0" />}
                {label}
              </dt>
              <dd className="break-words text-right leading-relaxed text-zinc-300">
                {value || "Not reported"}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

type Benchmark = PaperInsights["benchmarks"][number];
type BenchmarkKey = keyof Benchmark;

function compareBenchmarkValues(left: string, right: string): number {
  const leftNumber = Number.parseFloat(left.replace(/[^\d.+-]/g, ""));
  const rightNumber = Number.parseFloat(right.replace(/[^\d.+-]/g, ""));
  if (Number.isFinite(leftNumber) && Number.isFinite(rightNumber)) {
    return leftNumber - rightNumber;
  }
  return left.localeCompare(right, undefined, { sensitivity: "base" });
}

export function BenchmarksPanel({
  benchmarks,
}: Readonly<{ benchmarks: Benchmark[] }>) {
  const [sortKey, setSortKey] = useState<BenchmarkKey>("task");
  const [descending, setDescending] = useState(false);
  const sortedBenchmarks = useMemo(
    () =>
      [...benchmarks].sort((left, right) => {
        const order = compareBenchmarkValues(
          String(left[sortKey] ?? ""),
          String(right[sortKey] ?? ""),
        );
        return descending ? -order : order;
      }),
    [benchmarks, descending, sortKey],
  );

  function chooseSort(key: BenchmarkKey) {
    if (sortKey === key) setDescending((value) => !value);
    else {
      setSortKey(key);
      setDescending(false);
    }
  }

  const columns: Array<{ key: BenchmarkKey; label: string }> = [
    { key: "task", label: "Task" },
    { key: "dataset", label: "Dataset" },
    { key: "metric", label: "Metric" },
    { key: "score", label: "Paper score" },
    { key: "baseline_score", label: "Baseline" },
  ];

  return (
    <section>
      <div className="mb-3 flex items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <BarChart3 size={14} className="text-zinc-300" />
            <h2 className="text-sm font-semibold text-zinc-100">
              Results &amp; Benchmarks
            </h2>
          </div>
          <p className="mt-1 text-[10px] text-zinc-400">
            Reported results extracted from the paper
          </p>
        </div>
        <span className="rounded-full border border-zinc-800 bg-zinc-950/60 px-2 py-1 font-mono text-[9px] text-zinc-400">
          {benchmarks.length} results
        </span>
      </div>
      {benchmarks.length > 0 ? (
        <div className="scrollbar-thin overflow-x-auto rounded-xl border border-zinc-800">
          <table className="w-full min-w-[560px] border-collapse text-left text-[10px]">
            <thead className="bg-zinc-900/90">
              <tr>
                {columns.map(({ key, label }) => (
                  <th
                    key={key}
                    aria-sort={
                      sortKey === key
                        ? descending
                          ? "descending"
                          : "ascending"
                        : "none"
                    }
                    className="border-b border-zinc-800 px-3 py-2.5 font-medium text-zinc-400"
                  >
                    <button
                      type="button"
                      onClick={() => chooseSort(key)}
                      className="inline-flex items-center gap-1.5 transition hover:text-zinc-200"
                    >
                      {label}
                      {sortKey === key ? (
                        descending ? (
                          <ArrowDown size={10} />
                        ) : (
                          <ArrowUp size={10} />
                        )
                      ) : (
                        <ArrowUpDown size={10} className="opacity-40" />
                      )}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sortedBenchmarks.map((benchmark, index) => (
                <tr
                  key={`${benchmark.task}-${benchmark.dataset}-${benchmark.metric}-${index}`}
                  className="border-b border-zinc-800 last:border-0 hover:bg-zinc-900/40"
                >
                  <td className="px-3 py-3 text-zinc-300">
                    <Link
                      href={`/tasks?task=${encodeURIComponent(benchmark.task)}`}
                      className="focus-ring rounded-sm text-cyan-400 transition hover:text-cyan-300"
                    >
                      {benchmark.task}
                    </Link>
                  </td>
                  <td className="px-3 py-3 text-zinc-400">{benchmark.dataset}</td>
                  <td className="px-3 py-3 text-zinc-400">{benchmark.metric}</td>
                  <td className="whitespace-nowrap px-3 py-3 font-mono font-bold text-zinc-100">
                    {benchmark.score}
                  </td>
                  <td className="whitespace-nowrap px-3 py-3 font-mono text-zinc-400">
                    {benchmark.baseline_score ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="rounded-xl border border-dashed border-zinc-800 bg-zinc-950/60 text-zinc-300 px-4 py-8 text-center">
          <BarChart3 size={17} className="mx-auto text-zinc-400" />
          <p className="mt-2 text-[11px] text-zinc-400">
            No benchmark results were reported in the available paper text.
          </p>
        </div>
      )}
    </section>
  );
}

function renderEquation(latex: string): string {
  let trimmed = latex.trim();
  if (
    trimmed.startsWith("$$") ||
    (trimmed.startsWith("\\[") && trimmed.endsWith("\\]"))
  ) {
    return trimmed;
  }
  if (trimmed.startsWith("\\(") && trimmed.endsWith("\\)")) {
    trimmed = trimmed.slice(2, -2).trim();
  }
  return `$$\n${trimmed}\n$$`;
}

export function MathSymbolsPanel({
  equations,
}: Readonly<{ equations: PaperInsights["key_equations"] }>) {
  return (
    <section>
      <div className="mb-4 flex items-center gap-2">
        <Sigma size={15} className="text-zinc-300" />
        <div>
          <h2 className="text-sm font-semibold text-zinc-100">Math &amp; Symbols</h2>
          <p className="mt-1 text-[10px] text-zinc-400">
            Key equations decoded from the paper
          </p>
        </div>
      </div>
      {equations.length > 0 ? (
        <div className="space-y-3">
          {equations.map((equation, index) => (
            <article
              key={`${equation.name}-${index}`}
              className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3.5"
            >
              <div className="mb-2 font-mono text-[9px] uppercase tracking-wider text-zinc-400">
                {equation.name || `Equation ${index + 1}`}
              </div>
              <div className="overflow-x-auto rounded-lg border border-zinc-800 bg-black/20 px-3 py-2">
                <MarkdownContent className="text-[12px]">
                  {renderEquation(equation.latex)}
                </MarkdownContent>
              </div>
              {equation.explanation && (
                <p className="mt-3 text-[10px] leading-[1.75] text-zinc-400">
                  {equation.explanation}
                </p>
              )}
              <details className="group mt-3 border-t border-zinc-800 pt-2.5">
                <summary className="flex cursor-pointer list-none items-center justify-between text-[10px] text-zinc-400 transition hover:text-zinc-300">
                  <span>
                    Symbol legend{" "}
                    <span className="font-mono text-zinc-400">
                      ({equation.symbols.length})
                    </span>
                  </span>
                  <span className="text-zinc-400 transition group-open:rotate-180">
                    <ArrowDown size={12} />
                  </span>
                </summary>
                {equation.symbols.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {equation.symbols.map((item, symbolIndex) => (
                      <span
                        key={`${item.symbol}-${symbolIndex}`}
                        className="inline-flex max-w-full items-start gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900/60 px-2 py-1.5 text-[9px]"
                      >
                        <code className="shrink-0 font-mono text-cyan-300">
                          {item.symbol}
                        </code>
                        <span className="text-zinc-400">{item.meaning}</span>
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="mt-2 text-[10px] text-zinc-400">
                    Symbol definitions were not available.
                  </p>
                )}
              </details>
            </article>
          ))}
        </div>
      ) : (
        <div className="rounded-xl border border-dashed border-zinc-800 bg-zinc-950/60 text-zinc-300 px-4 py-8 text-center">
          <Sigma size={18} className="mx-auto text-zinc-400" />
          <p className="mt-2 text-[11px] text-zinc-400">
            No key equations were extracted for this paper.
          </p>
        </div>
      )}
    </section>
  );
}
