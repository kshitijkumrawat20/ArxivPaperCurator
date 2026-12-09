"use client";

import {
  ArrowUpRight,
  BarChart3,
  Loader2,
  Search,
  Trophy,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  ApiError,
  getTasksSummary,
  type TaskBenchmarkGroup,
  type TaskBenchmarkResult,
  type TasksSummaryResponse,
} from "@/lib/api";

type TaskCount = {
  name: string;
  datasets: Set<string>;
  entries: number;
};

function normalizeTask(task: string): string {
  return task.trim().toLocaleLowerCase();
}

function dateLabel(value: string): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return value.slice(0, 10);
  return new Intl.DateTimeFormat("en", {
    month: "short",
    year: "numeric",
  }).format(parsed);
}

function numericScore(result: TaskBenchmarkResult): number | null {
  if (result.numeric_value !== null) return result.numeric_value;
  const match = result.score
    .replace(/,/g, "")
    .match(/[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?/i);
  if (!match) return null;
  const value = Number(match[0]);
  return Number.isFinite(value) ? value : null;
}

function sortedResults(results: TaskBenchmarkResult[]): TaskBenchmarkResult[] {
  return [...results].sort((left, right) => {
    const metricOrder = left.metric.localeCompare(right.metric, undefined, {
      sensitivity: "base",
    });
    if (metricOrder !== 0) return metricOrder;

    const leftScore = numericScore(left);
    const rightScore = numericScore(right);
    if (leftScore !== null && rightScore !== null && leftScore !== rightScore) {
      return left.higher_is_better
        ? rightScore - leftScore
        : leftScore - rightScore;
    }
    if (leftScore !== null && rightScore === null) return -1;
    if (leftScore === null && rightScore !== null) return 1;
    return right.published_date.localeCompare(left.published_date);
  });
}

function updateTaskUrl(task: string) {
  const url = new URL(window.location.href);
  if (task) url.searchParams.set("task", task);
  else url.searchParams.delete("task");
  url.searchParams.delete("dataset");
  window.history.replaceState(window.history.state, "", url);
}

export default function TasksPage() {
  const [summary, setSummary] = useState<TasksSummaryResponse | null>(null);
  const [selectedTask, setSelectedTask] = useState("");
  const [selectedDataset, setSelectedDataset] = useState("");
  const [taskSearch, setTaskSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const requestedTask = new URLSearchParams(window.location.search).get("task");

    setLoading(true);
    setError(null);
    getTasksSummary(controller.signal)
      .then((response) => {
        setSummary(response);
        const matchingTask = requestedTask
          ? response.groups.find(
              (group) => normalizeTask(group.task) === normalizeTask(requestedTask),
            )?.task
          : undefined;
        const initialTask = matchingTask ?? response.groups[0]?.task ?? "";
        setSelectedTask(initialTask);
        setSelectedDataset("");
        if (requestedTask && !matchingTask) updateTaskUrl("");
      })
      .catch((requestError: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          requestError instanceof ApiError
            ? requestError.message
            : "Could not load task and benchmark results.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [reloadKey]);

  const taskCounts = useMemo(() => {
    const tasks = new Map<string, TaskCount>();
    for (const group of summary?.groups ?? []) {
      const key = normalizeTask(group.task);
      const current = tasks.get(key) ?? {
        name: group.task,
        datasets: new Set<string>(),
        entries: 0,
      };
      current.datasets.add(group.dataset);
      current.entries += group.results.length;
      tasks.set(key, current);
    }
    return [...tasks.values()].sort((left, right) =>
      left.name.localeCompare(right.name),
    );
  }, [summary]);

  const matchingTasks = taskCounts.filter((task) =>
    task.name.toLocaleLowerCase().includes(taskSearch.trim().toLocaleLowerCase()),
  );
  const taskGroups = (summary?.groups ?? []).filter(
    (group) => normalizeTask(group.task) === normalizeTask(selectedTask),
  );
  const datasets = [...new Set(taskGroups.map((group) => group.dataset))].sort(
    (left, right) => left.localeCompare(right),
  );
  const visibleGroups = taskGroups
    .filter((group) => !selectedDataset || group.dataset === selectedDataset)
    .sort((left, right) => left.dataset.localeCompare(right.dataset));

  function chooseTask(task: string) {
    setSelectedTask(task);
    setSelectedDataset("");
    updateTaskUrl(task);
  }

  return (
    <main className="mx-auto max-w-[1320px] pb-12 pt-5 sm:pt-8">
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-2 inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-indigo-200/70">
            <Trophy size={13} /> Research benchmarks
          </div>
          <h1 className="text-2xl font-semibold tracking-[-0.035em] text-zinc-50 sm:text-3xl">
            Tasks & Leaderboards
          </h1>
          <p className="mt-2 max-w-2xl text-xs leading-5 text-zinc-500 sm:text-sm">
            Compare reported paper results by task, dataset, and metric.
          </p>
        </div>
        {summary && (
          <div className="font-mono text-[10px] text-zinc-600">
            {summary.total_groups} task-dataset groups
          </div>
        )}
      </header>

      {loading ? (
        <div
          role="status"
          aria-label="Loading task leaderboards"
          className="surface-card flex min-h-56 items-center justify-center rounded-xl text-xs text-zinc-500"
        >
          <Loader2 size={16} className="mr-2 animate-spin text-indigo-300" />
          Loading benchmark results…
        </div>
      ) : error ? (
        <div className="surface-card rounded-xl border border-rose-300/15 p-6 text-center">
          <p className="text-sm text-rose-200/85">{error}</p>
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            className="focus-ring mt-4 rounded-lg border border-zinc-700 px-3 py-2 text-xs text-zinc-300 transition hover:bg-zinc-800"
          >
            Try again
          </button>
        </div>
      ) : taskCounts.length === 0 ? (
        <div className="surface-card rounded-xl px-5 py-14 text-center">
          <BarChart3 size={22} className="mx-auto mb-3 text-zinc-600" />
          <h2 className="text-sm font-medium text-zinc-300">
            No benchmarks extracted yet
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-zinc-600">
            As papers are enriched, their reported tasks and benchmark results
            will appear here.
          </p>
          <Link
            href="/discover"
            className="focus-ring mt-5 inline-flex items-center gap-1.5 rounded-lg bg-zinc-100 px-3 py-2 text-xs font-medium text-zinc-900 transition hover:bg-white"
          >
            Browse papers <ArrowUpRight size={13} />
          </Link>
        </div>
      ) : (
        <div className="grid items-start gap-5 lg:grid-cols-[250px_minmax(0,1fr)]">
          <aside className="surface-card rounded-xl p-3 lg:sticky lg:top-5">
            <label className="flex h-9 items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950/60 px-2.5">
              <Search size={13} className="shrink-0 text-zinc-600" />
              <input
                value={taskSearch}
                onChange={(event) => setTaskSearch(event.target.value)}
                placeholder="Search tasks"
                aria-label="Search tasks"
                className="min-w-0 flex-1 bg-transparent text-xs text-zinc-200 outline-none placeholder:text-zinc-600"
              />
            </label>
            <div className="mt-3 flex items-center justify-between px-1 text-[9px] font-mono uppercase tracking-[0.12em] text-zinc-600">
              <span>Tasks</span>
              <span>{matchingTasks.length}</span>
            </div>
            <nav
              aria-label="Benchmark tasks"
              className="mt-2 max-h-[55vh] space-y-1 overflow-y-auto"
            >
              {matchingTasks.map((task) => {
                const active =
                  normalizeTask(task.name) === normalizeTask(selectedTask);
                return (
                  <button
                    type="button"
                    key={task.name}
                    onClick={() => chooseTask(task.name)}
                    aria-current={active ? "page" : undefined}
                    className={`focus-ring w-full rounded-lg border px-2.5 py-2 text-left transition ${
                      active
                        ? "border-indigo-300/20 bg-indigo-300/[0.07] text-zinc-100"
                        : "border-transparent text-zinc-400 hover:border-zinc-800 hover:bg-zinc-900/70 hover:text-zinc-200"
                    }`}
                  >
                    <span className="block truncate text-[11px] font-medium">
                      {task.name}
                    </span>
                    <span className="mt-1 flex items-center gap-2 font-mono text-[9px] text-zinc-600">
                      <span>{task.datasets.size} datasets</span>
                      <span className="text-zinc-800">·</span>
                      <span>{task.entries} results</span>
                    </span>
                  </button>
                );
              })}
              {matchingTasks.length === 0 && (
                <p className="px-2.5 py-5 text-center text-[10px] text-zinc-600">
                  No matching tasks.
                </p>
              )}
            </nav>
          </aside>

          <section className="min-w-0">
            {selectedTask && (
              <>
                <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <div className="font-mono text-[9px] uppercase tracking-[0.13em] text-zinc-600">
                      Leaderboard task
                    </div>
                    <h2 className="mt-1 text-lg font-semibold tracking-tight text-zinc-100">
                      {selectedTask}
                    </h2>
                  </div>
                  <span className="font-mono text-[10px] text-zinc-600">
                    {taskGroups.reduce(
                      (count, group) => count + group.results.length,
                      0,
                    )}{" "}
                    results
                  </span>
                </div>

                <div className="mb-4 flex flex-wrap items-center gap-1.5">
                  <span className="mr-1 text-[9px] uppercase tracking-wider text-zinc-600">
                    Dataset
                  </span>
                  <button
                    type="button"
                    onClick={() => setSelectedDataset("")}
                    aria-pressed={!selectedDataset}
                    className={`focus-ring rounded-full border px-2.5 py-1 text-[10px] transition ${
                      !selectedDataset
                        ? "border-zinc-600 bg-zinc-800 text-zinc-100"
                        : "border-zinc-800 text-zinc-500 hover:text-zinc-300"
                    }`}
                  >
                    All Datasets
                  </button>
                  {datasets.map((dataset) => (
                    <button
                      type="button"
                      key={dataset}
                      onClick={() => setSelectedDataset(dataset)}
                      aria-pressed={selectedDataset === dataset}
                      className={`focus-ring rounded-full border px-2.5 py-1 text-[10px] transition ${
                        selectedDataset === dataset
                          ? "border-indigo-300/25 bg-indigo-300/[0.08] text-indigo-100"
                          : "border-zinc-800 text-zinc-500 hover:border-zinc-700 hover:text-zinc-300"
                      }`}
                    >
                      {dataset}
                    </button>
                  ))}
                </div>

                <div className="space-y-4">
                  {visibleGroups.map((group: TaskBenchmarkGroup) => (
                    <LeaderboardTable
                      key={`${group.task}-${group.dataset}`}
                      group={group}
                    />
                  ))}
                  {visibleGroups.length === 0 && (
                    <div className="surface-card rounded-xl p-8 text-center text-xs text-zinc-600">
                      No results for this dataset.
                    </div>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}

function LeaderboardTable({
  group,
}: Readonly<{ group: TaskBenchmarkGroup }>) {
  const results = sortedResults(group.results);
  const metricRanks = new Map<string, number>();

  return (
    <section className="surface-card min-w-0 overflow-hidden rounded-xl">
      <div className="flex items-center justify-between border-b border-zinc-800/80 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <BarChart3 size={13} className="shrink-0 text-indigo-300/70" />
          <h3 className="truncate text-xs font-medium text-zinc-200">
            {group.dataset}
          </h3>
        </div>
        <span className="ml-3 shrink-0 font-mono text-[9px] text-zinc-600">
          {results.length} results
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[690px] border-collapse text-left">
          <thead>
            <tr className="border-b border-zinc-800/70 bg-zinc-950/45 font-mono text-[9px] uppercase tracking-wider text-zinc-600">
              <th className="w-14 px-4 py-2.5 font-normal">Rank</th>
              <th className="min-w-[220px] px-3 py-2.5 font-normal">Paper</th>
              <th className="px-3 py-2.5 font-normal">Metric</th>
              <th className="px-3 py-2.5 font-normal">Score</th>
              <th className="px-3 py-2.5 font-normal">Baseline</th>
              <th className="px-4 py-2.5 font-normal">Date</th>
            </tr>
          </thead>
          <tbody>
            {results.map((result, index) => {
              const metricKey = result.metric.toLocaleLowerCase();
              const rank = (metricRanks.get(metricKey) ?? 0) + 1;
              metricRanks.set(metricKey, rank);
              return (
                <tr
                  key={`${result.arxiv_id}-${result.metric}-${index}`}
                  className="border-b border-zinc-800/50 last:border-0 hover:bg-zinc-900/35"
                >
                  <td className="px-4 py-3">
                    <span
                      className={`font-mono text-[10px] ${
                        rank === 1
                          ? "font-semibold text-amber-200"
                          : "text-zinc-600"
                      }`}
                    >
                      #{rank}
                    </span>
                  </td>
                  <td className="px-3 py-3">
                    <Link
                      href={`/papers/${encodeURIComponent(result.arxiv_id)}`}
                      className="focus-ring line-clamp-2 rounded-sm text-[11px] font-medium leading-4 text-zinc-300 transition hover:text-indigo-200"
                    >
                      {result.title}
                    </Link>
                    <span className="mt-1 block font-mono text-[9px] text-zinc-600">
                      arXiv:{result.arxiv_id}
                    </span>
                  </td>
                  <td className="px-3 py-3 text-[10px] text-zinc-500">
                    {result.metric}
                  </td>
                  <td className="px-3 py-3 font-mono text-[11px] font-semibold text-zinc-200">
                    {result.score}
                  </td>
                  <td className="px-3 py-3 font-mono text-[10px] text-zinc-600">
                    {result.baseline_score ?? "—"}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-[10px] text-zinc-600">
                    {dateLabel(result.published_date)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
