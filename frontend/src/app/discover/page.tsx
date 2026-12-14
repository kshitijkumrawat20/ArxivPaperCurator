"use client";

import {
  ArrowDownWideNarrow,
  ArrowRight,
  BarChart3,
  CalendarDays,
  ChevronDown,
  Code2,
  Compass,
  Loader2,
  Radar,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { PaperCard } from "@/components/paper-card";
import { PaperCardSkeleton } from "@/components/skeletons";
import {
  ApiError,
  discover,
  ingestPaper,
  researchRadar,
  type PaperPreview,
  type ResearchRadarResponse,
} from "@/lib/api";

type ViewMode = "discover" | "radar";
type FeedFilter = "all" | "code" | "benchmarks";
const categoryOptions = ["cs.AI", "cs.LG", "cs.CL", "cs.CV", "stat.ML", "cs.CR"];
const radarPresets = [
  { label: "AI agents", topics: ["LLM agents", "tool use", "agentic planning"] },
  { label: "RAG systems", topics: ["retrieval augmented generation", "vector search"] },
  { label: "AI safety", topics: ["AI alignment", "model evaluation"] },
];

export default function DiscoverPage() {
  const router = useRouter();
  const [mode, setMode] = useState<ViewMode>("discover");
  const [query, setQuery] = useState("");
  const [topics, setTopics] = useState<string[]>([]);
  const [topicDraft, setTopicDraft] = useState("");
  const [selectedCategories, setSelectedCategories] = useState<string[]>([]);
  const [lookbackDays, setLookbackDays] = useState(30);
  const [papers, setPapers] = useState<PaperPreview[]>([]);
  const [total, setTotal] = useState(0);
  const [radarSummary, setRadarSummary] = useState<ResearchRadarResponse | null>(
    null,
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedFilter, setFeedFilter] = useState<FeedFilter>("all");
  const [selectedTask, setSelectedTask] = useState("");
  const [selectedMethod, setSelectedMethod] = useState("");
  const [ingestingArxivId, setIngestingArxivId] = useState<string | null>(null);

  useEffect(() => {
    const searchParams = new URLSearchParams(window.location.search);
    const urlQuery = searchParams.get("q");
    const urlCategories = searchParams.getAll("category").filter(category => categoryOptions.includes(category));
    const urlFilter = searchParams.get("filter");
    setSelectedCategories(urlCategories);
    setFeedFilter(urlFilter === "code" || urlFilter === "benchmarks" ? urlFilter : "all");
    setSelectedTask(searchParams.get("task") ?? "");
    setSelectedMethod(searchParams.get("method") ?? "");
    if (urlQuery) {
      setQuery(urlQuery);
      void runDiscovery(urlQuery, urlCategories);
    } else {
      void runDiscovery("", urlCategories);
    }
    // Load the newest metadata papers once; requests are submitted again on filter changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function runDiscovery(searchQuery = query, categories = selectedCategories) {
    setMode("discover");
    setLoading(true);
    setError(null);
    setRadarSummary(null);
    try {
      const response = await discover({
        query: searchQuery.trim(),
        categories,
        size: 12,
        offset: 0,
      });
      setPapers(response.papers);
      setTotal(response.total);
    } catch (requestError) {
      setError(
        requestError instanceof ApiError
          ? requestError.message
          : "Could not load paper discovery results.",
      );
      setPapers([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }

  async function runRadar(event?: React.FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (topics.length === 0) {
      setError("Add at least one topic to run the radar.");
      return;
    }
    setMode("radar");
    setLoading(true);
    setError(null);
    try {
      const response = await researchRadar({
        topics,
        categories: selectedCategories,
        lookback_days: lookbackDays,
        top_k: 12,
        per_topic_candidate_limit: 20,
      });
      setRadarSummary(response);
      setPapers(response.papers);
      setTotal(response.result_count);
    } catch (requestError) {
      setError(
        requestError instanceof ApiError
          ? requestError.message
          : "Could not load the Research Radar feed.",
      );
      setPapers([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }

  function toggleCategory(category: string) {
    setSelectedCategories((current) =>
      current.includes(category)
        ? current.filter((value) => value !== category)
        : [...current, category],
    );
  }

  function updateFilterParam(name: string, value: string) {
    const url = new URL(window.location.href);
    if (value) url.searchParams.set(name, value);
    else url.searchParams.delete(name);
    window.history.replaceState(window.history.state, "", url);
  }

  function selectTask(task: string) {
    setSelectedTask(task);
    setSelectedMethod("");
    updateFilterParam("task", task);
    updateFilterParam("method", "");
  }

  function selectMethod(method: string) {
    setSelectedMethod(method);
    setSelectedTask("");
    updateFilterParam("method", method);
    updateFilterParam("task", "");
  }

  function clearInsightFilter() {
    setSelectedTask("");
    setSelectedMethod("");
    updateFilterParam("task", "");
    updateFilterParam("method", "");
  }

  function addTopic(topic = topicDraft) {
    const normalized = topic.trim().replace(/\s+/g, " ");
    if (!normalized || topics.some((item) => item.toLowerCase() === normalized.toLowerCase())) {
      return;
    }
    if (topics.length >= 8) {
      setError("Research Radar accepts up to 8 topics.");
      return;
    }
    setTopics((current) => [...current, normalized]);
    setTopicDraft("");
    setError(null);
  }

  function applyPreset(preset: string[]) {
    setTopics(preset);
    setMode("radar");
    setError(null);
  }

  async function ingestArxivPaper(arxivId: string) {
    setIngestingArxivId(arxivId);
    setError(null);
    try {
      await ingestPaper(arxivId);
      router.push(`/papers/${encodeURIComponent(arxivId)}`);
    } catch (requestError) {
      setError(
        requestError instanceof ApiError
          ? requestError.message
          : "Could not fetch and index this arXiv paper.",
      );
    } finally {
      setIngestingArxivId(null);
    }
  }

  const title =
    mode === "radar" ? "Signals across your research frontier." : "Find the work behind your next idea.";
  const arxivIdQuery =
    mode === "discover" &&
    /^\d{4}\.\d{4,5}(v\d+)?$/.test(query.trim())
      ? query.trim()
      : null;
  const visiblePapers =
    mode === "discover"
      ? papers.filter((paper) => {
          const insight = paper.insight_summary;
          if (
            feedFilter === "code" &&
            !(insight?.has_code ?? paper.has_code ?? false)
          ) {
            return false;
          }
          if (
            feedFilter === "benchmarks" &&
            !((insight?.benchmarks_count ?? paper.benchmarks_count ?? 0) > 0)
          ) {
            return false;
          }
          if (
            selectedTask &&
            !insight?.tasks.some(
              (task) => task.toLowerCase() === selectedTask.toLowerCase(),
            )
          ) {
            return false;
          }
          if (
            selectedMethod &&
            !insight?.methods.some(
              (method) => method.toLowerCase() === selectedMethod.toLowerCase(),
            )
          ) {
            return false;
          }
          return true;
        })
      : papers;

  return (
    <div className="relative">
      <div className="subtle-grid pointer-events-none absolute -inset-x-10 -top-8 h-[360px] opacity-40" />
      <section className="relative mx-auto max-w-[920px] pb-10 pt-5 text-center sm:pt-12">
        <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/15 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-cyan-300">
          <Sparkles size={12} /> Research, refined
        </div>
        <h1 className="mx-auto max-w-[790px] text-3xl font-semibold leading-[1.13] tracking-[-0.045em] text-zinc-50 sm:text-[48px]">
          {title}
        </h1>
        <p className="mx-auto mt-4 max-w-[590px] text-sm leading-6 text-zinc-400">
          Explore arXiv metadata, fuse topic signals, and open any paper into an
          evidence-first workbench.
        </p>

        <div className="relative mx-auto mt-8 grid w-full max-w-[410px] grid-cols-2 rounded-xl border border-zinc-800 bg-zinc-950/70 p-1">
          <span
            aria-hidden="true"
            className={`pointer-events-none absolute bottom-1 left-1 h-[calc(100%-8px)] w-[calc(50%-4px)] rounded-lg bg-zinc-800 shadow-sm transition-transform duration-300 ease-out ${
              mode === "radar" ? "translate-x-full" : ""
            }`}
          />
          <button
            type="button"
            onClick={() => setMode("discover")}
            className={`focus-ring relative z-10 inline-flex items-center justify-center gap-2 rounded-lg px-3 py-2.5 text-xs transition-colors sm:px-4 ${
              mode === "discover"
                ? "text-zinc-100"
                : "text-zinc-400 hover:text-zinc-300"
            }`}
          >
            <Search size={14} /> Keyword discovery
          </button>
          <button
            type="button"
            onClick={() => setMode("radar")}
            className={`focus-ring relative z-10 inline-flex items-center justify-center gap-2 rounded-lg px-3 py-2.5 text-xs transition-colors sm:px-4 ${
              mode === "radar"
                ? "text-zinc-100"
                : "text-zinc-400 hover:text-zinc-300"
            }`}
          >
            <Radar size={14} /> Research Radar
          </button>
        </div>
      </section>

      <section className="surface-card relative mx-auto max-w-[920px] rounded-2xl p-4 sm:p-5">
        {mode === "discover" ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void runDiscovery();
            }}
          >
            <label htmlFor="discover-query" className="sr-only">
              Search paper titles and abstracts
            </label>
            <div className="flex items-center gap-3">
              <Search size={18} className="ml-1 shrink-0 text-zinc-400" />
              <input
                id="discover-query"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search research topics, methods, or paper titles..."
                className="h-10 min-w-0 flex-1 bg-transparent text-sm text-zinc-100 outline-none placeholder:text-zinc-400"
              />
              <button
                type="submit"
                disabled={loading}
                className="focus-ring flex h-9 items-center gap-2 rounded-lg bg-cyan-500 px-3.5 text-xs font-medium text-zinc-950 transition hover:bg-cyan-400 disabled:opacity-50"
              >
                {loading ? <Loader2 size={14} className="animate-spin" /> : "Search"}
                {!loading && <ArrowRight size={13} />}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={(event) => void runRadar(event)}>
            <div className="flex flex-wrap gap-2">
              {topics.map((topic) => (
                <span
                  key={topic}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/30 bg-cyan-500/15 py-1.5 pl-2.5 pr-1.5 text-xs text-cyan-300"
                >
                  {topic}
                  <button
                    type="button"
                    aria-label={`Remove ${topic}`}
                    onClick={() => setTopics((current) => current.filter((value) => value !== topic))}
                    className="rounded p-0.5 text-cyan-300 hover:bg-white/10 hover:text-white"
                  >
                    <X size={12} />
                  </button>
                </span>
              ))}
              <input
                value={topicDraft}
                onChange={(event) => setTopicDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && topicDraft.trim()) {
                    event.preventDefault();
                    addTopic();
                  }
                }}
                placeholder={topics.length ? "Add another topic..." : "Add a research topic..."}
                aria-label="Add a research topic"
                className="h-8 min-w-[180px] flex-1 bg-transparent px-1 text-xs text-zinc-100 outline-none placeholder:text-zinc-400"
              />
              {topicDraft.trim() && (
                <button
                  type="button"
                  onClick={() => addTopic()}
                  className="rounded-md px-2 text-[11px] text-indigo-300 hover:bg-cyan-500/15"
                >
                  Add
                </button>
              )}
              <button
                type="submit"
                disabled={loading || topics.length === 0}
                className="focus-ring ml-auto flex h-9 shrink-0 items-center gap-2 rounded-lg bg-indigo-400 px-3.5 text-xs font-semibold text-indigo-950 transition hover:bg-indigo-300 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {loading ? <Loader2 size={14} className="animate-spin" /> : <Radar size={14} />}
                Run radar
              </button>
            </div>
          </form>
        )}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800 pt-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[10px] text-zinc-400">Categories</span>
            {categoryOptions.map((category) => {
              const active = selectedCategories.includes(category);
              return (
                <button
                  type="button"
                  key={category}
                  onClick={() => toggleCategory(category)}
                  className={`focus-ring rounded-md border px-2 py-1 font-mono text-[10px] transition ${
                    active
                      ? "border-cyan-500/30 bg-cyan-500/15 text-indigo-200"
                      : "border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-zinc-400"
                  }`}
                >
                  {category}
                </button>
              );
            })}
          </div>
          {mode === "radar" && (
            <label className="flex items-center gap-2 text-[10px] text-zinc-400">
              <CalendarDays size={12} />
              <span>Last</span>
              <select
                value={lookbackDays}
                onChange={(event) => setLookbackDays(Number(event.target.value))}
                className="rounded-md border border-zinc-800 bg-zinc-950 px-2 py-1 text-[10px] text-zinc-300 outline-none"
              >
                {[7, 30, 90, 180, 365].map((days) => (
                  <option key={days} value={days}>
                    {days} days
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {mode === "radar" && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-zinc-800 pt-3">
            <span className="text-[10px] text-zinc-400">Try a preset</span>
            {radarPresets.map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => applyPreset(preset.topics)}
                className="rounded-md px-2 py-1 text-[10px] text-zinc-400 transition hover:bg-zinc-800/70 hover:text-zinc-200"
              >
                {preset.label}
              </button>
            ))}
          </div>
        )}
      </section>

      {mode === "discover" && (
        <div className="mx-auto mt-4 flex max-w-[920px] flex-wrap items-center gap-2 text-[10px] text-zinc-400">
          <span>Suggested:</span>
          {["large language models", "diffusion models", "AI agents"].map((item) => (
            <button
              type="button"
              key={item}
              onClick={() => {
                setQuery(item);
                void runDiscovery(item);
              }}
              className="rounded-full border border-zinc-800 px-2.5 py-1 transition hover:border-zinc-700 hover:text-zinc-300"
            >
              {item}
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="mx-auto mt-6 flex max-w-[920px] items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/15 p-3 text-xs text-rose-300">
          <X size={14} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {mode === "radar" && (
        <div className="mx-auto mt-8 flex max-w-[1200px] items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-medium text-zinc-200">Research signals</h2>
            {radarSummary && (
              <p className="mt-1 text-[11px] text-zinc-400">
                {radarSummary.date_window.start_date} – {radarSummary.date_window.end_date}
                <span className="mx-2 text-zinc-400">·</span>
                {radarSummary.fusion_method}
              </p>
            )}
          </div>
          {radarSummary?.warnings.map((warning) => (
            <span key={warning.topic} className="text-[10px] text-amber-300">
              {warning.topic}: {warning.message}
            </span>
          ))}
        </div>
      )}

      <section className="mx-auto mt-8 max-w-[1200px]">
        {mode === "discover" && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div
              role="tablist"
              aria-label="Filter papers"
              className="inline-flex max-w-full items-center gap-1 overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-950/70 p-1"
            >
              {(
                [
                  { id: "all", label: "All Papers", icon: Compass },
                  { id: "code", label: "With Code", icon: Code2 },
                  { id: "benchmarks", label: "With Benchmarks", icon: BarChart3 },
                ] as const
              ).map((tab) => {
                const Icon = tab.icon;
                const active = feedFilter === tab.id;
                return (
                  <button
                    type="button"
                    role="tab"
                    aria-selected={active}
                    key={tab.id}
                    onClick={() => setFeedFilter(tab.id)}
                    className={`focus-ring inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-2 text-[10px] transition ${
                      active
                        ? "bg-zinc-800 text-zinc-100 shadow-sm"
                        : "text-zinc-400 hover:text-zinc-300"
                    }`}
                  >
                    <Icon size={12} />
                    {tab.label}
                  </button>
                );
              })}
            </div>
            {(selectedTask || selectedMethod) && (
              <button
                type="button"
                onClick={clearInsightFilter}
                className="focus-ring inline-flex items-center gap-1.5 rounded-full border border-cyan-500/30 bg-cyan-500/15 px-2.5 py-1.5 text-[10px] text-cyan-300 transition hover:border-cyan-500/30"
              >
                {selectedTask ? `Task: ${selectedTask}` : `Method: ${selectedMethod}`}
                <X size={11} />
              </button>
            )}
          </div>
        )}
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            {mode === "radar" ? (
              <Radar size={15} className="text-indigo-300" />
            ) : (
              <Compass size={15} className="text-indigo-300" />
            )}
            <h2 className="text-sm font-medium text-zinc-200">
              {mode === "radar"
                ? "Ranked topic matches"
                : query
                  ? `Results for “${query}”`
                  : "Recently indexed papers"}
            </h2>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 font-mono text-[10px] text-zinc-400">
              <ArrowDownWideNarrow size={12} />
              {visiblePapers.length < papers.length || selectedTask || selectedMethod
                ? `${visiblePapers.length} of ${total}`
                : `${total}`} papers
            </div>
          </div>
        </div>

        {loading ? (
          <div
            className="space-y-3"
            aria-label="Loading papers"
            role="status"
          >
            {Array.from({ length: 6 }, (_, index) => (
              <PaperCardSkeleton key={`loading-paper-${index}`} />
            ))}
            <span className="sr-only">Finding relevant research...</span>
          </div>
        ) : visiblePapers.length > 0 ? (
          <div className="space-y-3">
            {visiblePapers.map((paper, index) => (
              <PaperCard
                key={paper.arxiv_id}
                paper={paper}
                index={index}
                onSelectMethod={selectMethod}
              />
            ))}
          </div>
        ) : (
          !error && (
            <div className="surface-card rounded-xl px-5 py-12 text-center">
              <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-xl border border-zinc-800 bg-zinc-900 text-zinc-400">
                {mode === "radar" ? <Radar size={18} /> : <Search size={18} />}
              </div>
              <p className="text-sm text-zinc-400">
                {mode === "discover" &&
                (feedFilter === "code" ||
                  feedFilter === "benchmarks" ||
                  selectedTask ||
                  selectedMethod)
                  ? "No papers match these filters"
                  : "No papers found"}
              </p>
              <p className="mt-1 text-xs text-zinc-400">
                {mode === "discover" &&
                (feedFilter !== "all" || selectedTask || selectedMethod)
                  ? "Try another feed tab or clear the active task or method filter."
                  : "Try broader keywords or remove a category filter."}
              </p>
              {arxivIdQuery && visiblePapers.length === 0 && (
                <button
                  type="button"
                  disabled={ingestingArxivId !== null}
                  onClick={() => void ingestArxivPaper(arxivIdQuery)}
                  className="focus-ring mt-4 inline-flex items-center gap-2 rounded-lg border border-indigo-300/20 bg-indigo-300/[0.07] px-3 py-2 text-xs font-medium text-indigo-100 transition hover:border-indigo-300/35 hover:bg-indigo-300/[0.11] disabled:cursor-wait disabled:opacity-60"
                >
                  {ingestingArxivId === arxivIdQuery ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <ArrowRight size={13} />
                  )}
                  {ingestingArxivId === arxivIdQuery
                    ? "Fetching & indexing..."
                    : `Fetch & Index arXiv:${arxivIdQuery}`}
                </button>
              )}
            </div>
          )
        )}
      </section>
    </div>
  );
}
