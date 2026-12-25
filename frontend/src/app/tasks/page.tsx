"use client";

import {
  ArrowUpRight,
  BarChart3,
  ArrowDown,
  ArrowUp,
  ChevronDown,
  Database,
  Search,
  Trophy,
} from "lucide-react";
import { InlineMathContent } from "@/components/markdown-content";
import Link from "next/link";
import styles from "./leaderboards.module.css";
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

function countLabel(value: number, noun: string) {
  return `${value.toLocaleString("en")} ${noun}${value === 1 ? "" : "s"}`;
}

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
  const [pickerOpen, setPickerOpen] = useState(false);
  const [taskLimit, setTaskLimit] = useState(40);
  const [taskSearch, setTaskSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const requestedTask = new URLSearchParams(window.location.search).get(
      "task",
    );

    setLoading(true);
    setError(null);
    getTasksSummary(controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setSummary(response);
        const matchingTask = requestedTask
          ? response.groups.find(
              (group) =>
                normalizeTask(group.task) === normalizeTask(requestedTask),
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
    task.name
      .toLocaleLowerCase()
      .includes(taskSearch.trim().toLocaleLowerCase()),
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
    setPickerOpen(false);
    updateTaskUrl(task);
    requestAnimationFrame(() => {
      if (window.matchMedia("(max-width: 820px)").matches) {
        document.getElementById("select-task")?.focus({ preventScroll: true });
      }
    });
  }

  const totalResults = taskCounts.reduce((sum, task) => sum + task.entries, 0);
  const visibleResults = visibleGroups.reduce(
    (sum, group) => sum + group.results.length,
    0,
  );

  return (
    <div className="studio-page">
      <header className={styles.intro}>
        <div>
          <p className="studio-kicker">
            <Trophy size={14} className="inline mr-2" />
            Benchmarks
          </p>
          <h1 className="studio-title">Tasks &amp; leaderboards</h1>
          <p className="studio-description">
            Compare reported results across papers, datasets and metrics.
          </p>
        </div>
        {summary && !loading && !error && taskCounts.length > 0 && (
          <dl className={styles.counts} aria-label="Benchmark catalog">
            <div>
              <dt>Tasks</dt>
              <dd>{taskCounts.length.toLocaleString("en")}</dd>
            </div>
            <div>
              <dt>Groups</dt>
              <dd>{summary.total_groups.toLocaleString("en")}</dd>
            </div>
            <div>
              <dt>Results</dt>
              <dd>{totalResults.toLocaleString("en")}</dd>
            </div>
          </dl>
        )}
      </header>

      {loading ? (
        <div
          className={`studio-panel ${styles.loading}`}
          role="status"
          aria-label="Loading benchmark results"
        >
          {Array.from({ length: 6 }, (_, row) => (
            <div key={row} className="skeleton-shimmer" />
          ))}
        </div>
      ) : error ? (
        <div className={`studio-panel ${styles.empty}`} role="alert">
          <h2>Benchmarks unavailable</h2>
          <p>{error}</p>
          <button
            type="button"
            className="studio-button secondary"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Try again
          </button>
        </div>
      ) : !taskCounts.length ? (
        <div className={`studio-panel ${styles.empty}`}>
          <BarChart3 size={24} />
          <h2>No benchmarks yet</h2>
          <p>Results will appear here as papers are processed.</p>
          <Link href="/discover" className="studio-button secondary">
            Browse papers <ArrowUpRight size={15} />
          </Link>
        </div>
      ) : (
        <div className={styles.layout}>
          <aside className={styles.sidebar}>
            <button
              id="select-task"
              className={styles.selection}
              type="button"
              aria-expanded={pickerOpen}
              aria-controls="task-picker"
              onClick={() => setPickerOpen((open) => !open)}
            >
              Task <span><InlineMathContent>{selectedTask}</InlineMathContent></span>
              <ChevronDown size={16} />
            </button>
            <div id="task-picker">
              <label className={styles.search}>
                <Search size={16} />
                <input
                  type="search"
                  value={taskSearch}
                  onChange={(event) => { setTaskSearch(event.target.value); setTaskLimit(40); }}
                  placeholder="Search tasks"
                  aria-label="Search tasks"
                />
              </label>
              <div className={styles.taskLabel}>
                <span>Tasks</span>
                <span>{matchingTasks.length.toLocaleString("en")}</span>
              </div>
              <nav className={styles.taskList} aria-label="Benchmark tasks">
                {matchingTasks.slice(0, taskLimit).map((task) => (
                  <button
                    type="button"
                    key={task.name}
                    onClick={() => chooseTask(task.name)}
                    aria-current={
                      normalizeTask(task.name) === normalizeTask(selectedTask)
                        ? "page"
                        : undefined
                    }
                  >
                    <strong><InlineMathContent>{task.name}</InlineMathContent></strong>
                    <span>
                      {countLabel(task.datasets.size, "dataset")} ·{" "}
                      {countLabel(task.entries, "result")}
                    </span>
                  </button>
                ))}
                {matchingTasks.length > taskLimit && <button type="button" onClick={() => setTaskLimit(taskLimit + 40)}>Show more tasks</button>}
                {!matchingTasks.length && (
                  <p role="status">No matching tasks. Try a shorter name.</p>
                )}
              </nav>
            </div>
          </aside>

          <section aria-labelledby="selected-task">
            <div className={styles.titleRow}>
              <h2 id="selected-task"><InlineMathContent>{selectedTask}</InlineMathContent></h2>
              <span role="status">{countLabel(visibleResults, "result")}</span>
            </div>
            <div className={styles.datasetFilter}>
              <select
                aria-label="Filter by dataset"
                value={selectedDataset}
                onChange={(event) => setSelectedDataset(event.target.value)}
              >
                <option value="">All datasets ({datasets.length})</option>
                {datasets.map((dataset) => (
                  <option key={dataset} value={dataset}>
                    {dataset}
                  </option>
                ))}
              </select>
              <p>Ranked by metric · ↑ Higher is better · ↓ Lower is better</p>
            </div>
            {visibleGroups.map((group) => (
              <LeaderboardTable
                key={JSON.stringify([group.task, group.dataset])}
                group={group}
              />
            ))}
            {!visibleGroups.length && (
              <p className={styles.empty}>No results for this dataset.</p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function LeaderboardTable({ group }: Readonly<{ group: TaskBenchmarkGroup }>) {
  const results = sortedResults(group.results);
  const metricRanks = new Map<string, number>();

  return (
    <section className={`studio-panel ${styles.board}`}>
      <div className={styles.tableTitle}>
        <Database size={16} />
        <h3>{group.dataset}</h3>
        <span>{countLabel(results.length, "result")}</span>
      </div>
      {results.length ? (
        <table
          className={styles.table}
          aria-label={`${group.task} on ${group.dataset}`}
        >
          <thead>
            <tr>
              <th scope="col">Rank</th>
              <th scope="col">Paper</th>
              <th scope="col">Metric</th>
              <th scope="col">Score</th>
              <th scope="col">Baseline</th>
            </tr>
          </thead>
          <tbody>
            {results.map((result, index) => {
              const metricKey = result.metric.toLocaleLowerCase();
              const rank = (metricRanks.get(metricKey) ?? 0) + 1;
              metricRanks.set(metricKey, rank);
              const Direction = result.higher_is_better ? ArrowUp : ArrowDown;
              return (
                <tr key={`${result.arxiv_id}-${result.metric}-${index}`}>
                  <td>
                    <span className={styles.rank} data-lead={rank === 1}>
                      #{rank}
                    </span>
                  </td>
                  <td>
                    <Link
                      href={`/papers/${encodeURIComponent(result.arxiv_id)}`}
                      className={styles.paper}
                    >
                      {result.title}
                    </Link>
                    <span className={styles.metadata}>
                      arXiv:{result.arxiv_id} ·{" "}
                      {dateLabel(result.published_date)}
                    </span>
                  </td>
                  <td>
                    <span className={styles.mobileLabel} aria-hidden>
                      Metric
                    </span>
                    <span className={styles.direction}>
                      {result.metric}
                      <Direction
                        size={14}
                        aria-label={
                          result.higher_is_better
                            ? "Higher is better"
                            : "Lower is better"
                        }
                      />
                    </span>
                  </td>
                  <td className={styles.score} title={result.score}>
                    <span className={styles.mobileLabel} aria-hidden>
                      Score
                    </span>
                    {result.score}
                  </td>
                  <td className={styles.baseline}>
                    <span className={styles.mobileLabel} aria-hidden>
                      Baseline
                    </span>
                    {result.baseline_score ?? "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className={styles.empty}>No results for this dataset.</p>
      )}
    </section>
  );
}
