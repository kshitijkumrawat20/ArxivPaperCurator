"use client";
import { useAuth } from "@/components/auth-provider";

import {
  ArrowDownWideNarrow,
  ArrowLeft,
  ArrowRight,
  BarChart3,
  CalendarDays,
  Check,
  ChevronDown,
  Code2,
  Compass,
  Loader2,
  Radar,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PaperCard } from "@/components/paper-card";
import { PaperCardSkeleton } from "@/components/skeletons";
import {
  ApiError,
  discover,
  ingestPaper,
  researchRadar,
  type DiscoveryResponse,
  type ResearchRadarResponse,
} from "@/lib/api";
import "./discover.css";

const PAGE_SIZE = 12;
const domains = [
  ["cs.AI", "Artificial intelligence"],
  ["cs.LG", "Machine learning"],
  ["cs.CL", "Language"],
  ["cs.CV", "Computer vision"],
  ["stat.ML", "Statistical learning"],
  ["cs.CR", "Security"],
] as const;
const feeds = [
  { id: "all", label: "All papers", icon: Compass },
  { id: "code", label: "With code", icon: Code2 },
  { id: "benchmarks", label: "With benchmarks", icon: BarChart3 },
] as const;
const presets = [
  {
    label: "AI agents",
    topics: ["LLM agents", "tool use", "agentic planning"],
  },
  {
    label: "RAG systems",
    topics: ["retrieval augmented generation", "vector search"],
  },
  { label: "AI safety", topics: ["AI alignment", "model evaluation"] },
];

function setFilters(changes: Record<string, string | string[]>) {
  const url = new URL(window.location.href);
  for (const [name, value] of Object.entries(changes)) {
    url.searchParams.delete(name);
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item) url.searchParams.append(name, item);
    }
  }
  window.history.replaceState(null, "", url);
}

function LoadingPapers() {
  return (
    <div className="discover-list" role="status" aria-label="Loading papers">
      {Array.from({ length: 4 }, (_, i) => (
        <PaperCardSkeleton key={i} />
      ))}
    </div>
  );
}

export default function DiscoverPage() {
  return (
    <Suspense
      fallback={
        <div className="studio-page">
          <LoadingPapers />
        </div>
      }
    >
      <Discovery />
    </Suspense>
  );
}

function Discovery() {
  const { user } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const query = params.get("q") ?? "";
  const task = params.get("task");
  const method = params.get("method");
  const feed =
    feeds.find((item) => item.id === params.get("filter")) ?? feeds[0];
  const pageNumber = Number(params.get("page"));
  const page =
    Number.isSafeInteger(pageNumber) && pageNumber > 0 ? pageNumber : 1;
  const categoryKey = params.getAll("category").join(",");
  // A linked paper may use an arXiv category outside the suggested domains.
  const categories = useMemo(
    () => Array.from(new Set(categoryKey.split(",").filter(id => /^[a-zA-Z-]+(?:\.[a-zA-Z-]+)?$/.test(id)))),
    [categoryKey],
  );
  const availableDomains = [
    ...domains,
    ...categories.filter(id => !domains.some(([code]) => code === id)).map(id => [id, id] as const),
  ];
  const [isRadar, setIsRadar] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [searchText, setSearchText] = useState(query);
  const [sort, setSort] = useState("default");
  const [catalog, setCatalog] = useState<DiscoveryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [ingesting, setIngesting] = useState(false);
  const [topics, setTopics] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [days, setDays] = useState(30);
  const [radar, setRadar] = useState<ResearchRadarResponse | null>(null);
  const [radarLoading, setRadarLoading] = useState(false);
  const [radarError, setRadarError] = useState("");

  useEffect(() => {
    setSearchText(query);
    if (!query) setSort((value) => (value === "newest" ? "default" : value));
  }, [query]);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError("");
    discover(
      {
        with_code: feed.id === "code",
        ranking: sort === "trending" ? "trending" : sort.startsWith("top-") ? "top" : undefined,
        window: sort === "top-week" ? "week" : undefined,
        query: query.trim(),
        categories,
        size: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      },
      signal,
    )
      .then((result) => {
        if (!signal.aborted) setCatalog(result);
      })
      .catch((reason) => {
        if (!signal.aborted) {
          setCatalog(null);
          setError(
            reason instanceof ApiError
              ? reason.message
              : "Could not load papers. Please try again.",
          );
        }
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [query, categories, page, reload, sort, feed.id, user?.id]);

  useEffect(() => {
    if (sort !== "trending" && !sort.startsWith("top-")) return;
    const refresh = () => setReload((value) => value + 1);
    window.addEventListener("curator:vote-updated", refresh);
    return () => window.removeEventListener("curator:vote-updated", refresh);
  }, [sort]);

  function search(text: string) {
    const q = text.trim();
    setSearchText(q);
    if (q === query && page === 1) setReload((attempt) => attempt + 1);
    setFilters({ q, page: "" });
  }

  function goToPage(next: number) {
    setFilters({ page: next > 1 ? String(next) : "" });
    document
      .getElementById("discovery-results")
      ?.scrollIntoView({ block: "start" });
  }

  function clearFilters() {
    setFilters(
      isRadar
        ? { category: "", page: "" }
        : { category: "", page: "", method: "", task: "", filter: "" },
    );
    invalidateRadar();
  }

  function invalidateRadar() {
    setRadar(null);
    setRadarError("");
  }

  function addTopic() {
    const topic = draft.trim().replace(/\s+/g, " ");
    if (!topic) return;
    if (topics.length >= 8) {
      setRadarError("You can compare up to eight topics.");
      return;
    }
    if (!topics.some((item) => item.toLowerCase() === topic.toLowerCase())) {
      setTopics([...topics, topic]);
      invalidateRadar();
    }
    setDraft("");
  }

  async function runRadar() {
    if (!topics.length || radarLoading) return;
    setRadarLoading(true);
    invalidateRadar();
    try {
      const result = await researchRadar({
        topics,
        categories,
        lookback_days: days,
        top_k: 12,
        per_topic_candidate_limit: 20,
      });
      setRadar(result);
    } catch (reason) {
      setRadarError(
        reason instanceof ApiError
          ? reason.message
          : "Could not load Research Radar. Please try again.",
      );
    } finally {
      setRadarLoading(false);
    }
  }

  async function ingest(arxivId: string) {
    setIngesting(true);
    setError("");
    try {
      await ingestPaper(arxivId);
      router.push(`/papers/${encodeURIComponent(arxivId)}`);
    } catch (reason) {
      setError(
        reason instanceof ApiError
          ? reason.message
          : "Could not fetch and index this arXiv paper.",
      );
    } finally {
      setIngesting(false);
    }
  }

  const arxivId = /^\d{4}\.\d{4,5}(v\d+)?$/.test(query.trim())
    ? query.trim()
    : null;
  const localFilters =
    Number(Boolean(method || task)) + Number(feed.id === "benchmarks");
  const activeFilters = categories.length + (isRadar ? 0 : localFilters + Number(feed.id === "code"));
  const results = (catalog?.papers ?? []).filter((paper) => {
    const insight = paper.insight_summary;
    if (
      feed.id === "benchmarks" &&
      !(insight?.benchmarks_count ?? paper.benchmarks_count)
    )
      return false;
    if (
      task &&
      !insight?.tasks.some((item) => item.toLowerCase() === task.toLowerCase())
    )
      return false;
    if (
      method &&
      !insight?.methods.some(
        (item) => item.toLowerCase() === method.toLowerCase(),
      )
    )
      return false;
    return true;
  });
  if (sort === "newest")
    results.sort((a, b) => b.published_date.localeCompare(a.published_date));
  if (sort === "title") results.sort((a, b) => a.title.localeCompare(b.title));
  const total = catalog?.total ?? 0;
  const pages = Math.ceil(total / PAGE_SIZE);
  const papers = isRadar ? (radar?.papers ?? []) : results;
  const busy = isRadar ? radarLoading : loading;

  return (
    <div className="studio-page discover">
      <header className="discover-masthead">
        <div>
          <p className="studio-kicker">Research catalog</p>
          <h1 className="studio-title">
            {isRadar ? "Research Radar" : "Discover papers"}
          </h1>
          <p className="studio-description">
            {isRadar
              ? "Rank recent papers across the topics you follow."
              : "Search by title, keyword, or arXiv ID."}
          </p>
        </div>
        <div
          className="discover-modes"
          role="group"
          aria-label="Discovery mode"
        >
          <button
            type="button"
            aria-pressed={!isRadar}
            onClick={() => setIsRadar(false)}
          >
            <Search size={16} />
            <span>
              <span className="full-label">Keyword </span>Search
            </span>
          </button>
          <button
            type="button"
            aria-pressed={isRadar}
            onClick={() => setIsRadar(true)}
          >
            <Radar size={17} />
            Research Radar
          </button>
        </div>
      </header>
      <div className="discover-body">
        <button
          type="button"
          aria-expanded={showFilters}
          aria-controls="discovery-filters"
          className="discover-filter-switch"
          onClick={() => setShowFilters((open) => !open)}
        >
          <SlidersHorizontal size={16} />
          Filters
          <span>
            {isRadar
              ? `Last ${days} days`
              : activeFilters
                ? `${activeFilters} active`
                : "All papers"}
          </span>
          <ChevronDown size={15} />
        </button>
        <aside
          className="studio-panel discover-filters"
          id="discovery-filters"
          aria-label="Filter papers"
        >
          <header>
            <h2>
              <SlidersHorizontal size={16} />
              Filters
            </h2>
            {activeFilters > 0 && (
              <button
                type="button"
                disabled={radarLoading}
                onClick={clearFilters}
              >
                Clear filters
              </button>
            )}
          </header>
          {isRadar ? (
            <fieldset disabled={radarLoading}>
              <legend>Publication date</legend>
              <label className="discover-choice" title="Top Voted ranks by native votes plus 0.2 times Hugging Face upvotes.">
                <CalendarDays size={15} />
                <select
                  aria-label="Radar publication window"
                  value={days}
                  onChange={(e) => {
                    setDays(Number(e.target.value));
                    invalidateRadar();
                  }}
                >
                  {[7, 30, 90, 180, 365].map((n) => (
                    <option key={n} value={n}>
                      Last {n} days
                    </option>
                  ))}
                </select>
                <ChevronDown size={15} />
              </label>
            </fieldset>
          ) : (
            <fieldset>
              <legend>Paper filters</legend>
              {feeds.map(({ id, label, icon: Icon }) => (
                <label key={id} className="discover-feed">
                  <input
                    type="radio"
                    name="feed"
                    checked={feed.id === id}
                    onChange={() =>
                      setFilters({ filter: id === "all" ? "" : id })
                    }
                  />
                  <Icon size={16} />
                  {label}
                  {feed.id === id && <Check size={14} />}
                </label>
              ))}
            </fieldset>
          )}
          <fieldset className="discover-domains" disabled={radarLoading}>
            <legend>Research domains</legend>
            {availableDomains.map(([id, label]) => (
              <label key={id}>
                <input
                  type="checkbox"
                  checked={categories.includes(id)}
                  onChange={(e) => {
                    setFilters({
                      category: e.target.checked
                        ? [...categories, id]
                        : categories.filter((item) => item !== id),
                      page: "",
                    });
                    invalidateRadar();
                  }}
                />
                {label}
                {label !== id && <small>{id}</small>}
              </label>
            ))}
          </fieldset>
        </aside>
        <div className="discover-results" id="discovery-results">
          {isRadar ? (
            <form
              className="studio-panel radar-editor"
              onSubmit={(e) => {
                e.preventDefault();
                void runRadar();
              }}
            >
              {topics.length > 0 && (
                <div className="discover-chips">
                  {topics.map((topic) => (
                    <button
                      key={topic}
                      type="button"
                      aria-label={`Remove ${topic}`}
                      disabled={radarLoading}
                      onClick={() => {
                        setTopics(topics.filter((value) => value !== topic));
                        invalidateRadar();
                      }}
                    >
                      {topic}
                      <X size={14} />
                    </button>
                  ))}
                </div>
              )}
              <label>
                <Radar size={18} />
                <input
                  aria-label="Add a research topic"
                  disabled={radarLoading}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && draft.trim()) {
                      e.preventDefault();
                      addTopic();
                    }
                  }}
                  placeholder={
                    topics.length ? "Add another topic" : "Add a research topic"
                  }
                />
                <button
                  type="button"
                  className="studio-button secondary"
                  disabled={radarLoading || !draft.trim()}
                  onClick={addTopic}
                >
                  Add
                </button>
              </label>
              <div className="discover-suggestions">
                Try a preset
                {presets.map((preset) => (
                  <button
                    type="button"
                    key={preset.label}
                    disabled={radarLoading}
                    onClick={() => {
                      setTopics(preset.topics);
                      setDraft("");
                      invalidateRadar();
                    }}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
              {radarError && (
                <p className="discover-error" role="alert">
                  {radarError}
                </p>
              )}
              <footer>
                <span>{topics.length} of 8 topics</span>
                <button
                  type="submit"
                  className="studio-button"
                  disabled={
                    radarLoading || !topics.length || Boolean(draft.trim())
                  }
                >
                  {radarLoading ? (
                    <Loader2 size={15} className="animate-spin" />
                  ) : (
                    <Radar size={16} />
                  )}
                  Run radar
                </button>
              </footer>
            </form>
          ) : (
            <>
              <form
                className="discover-search"
                role="search"
                onSubmit={(e) => {
                  e.preventDefault();
                  search(searchText);
                }}
              >
                <Search size={19} />
                <input
                  id="discover-query"
                  aria-label="Search paper titles and abstracts"
                  type="search"
                  maxLength={500}
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="Search papers and methods"
                />
                <button
                  className="studio-button"
                  type="submit"
                  disabled={loading}
                  aria-label="Search papers"
                >
                  <span>Search</span>
                  {loading ? (
                    <Loader2 className="animate-spin" size={16} />
                  ) : (
                    <ArrowRight size={16} />
                  )}
                </button>
              </form>
              <div className="discover-suggestions">
                Try
                {["large language models", "diffusion models", "AI agents"].map(
                  (item) => (
                    <button
                      key={item}
                      type="button"
                      onClick={() => search(item)}
                    >
                      {item}
                    </button>
                  ),
                )}
              </div>
            </>
          )}
          <div className="discover-toolbar">
            <div className="discover-counts" aria-live="polite">
              <h2>
                {isRadar
                  ? "Ranked matches"
                  : query
                    ? `Results for “${query}”`
                    : "Latest papers"}
              </h2>
              {!busy &&
                (isRadar
                  ? radar && (
                      <span>
                        {radar.result_count} of {radar.total_candidates}{" "}
                        candidates
                      </span>
                    )
                  : catalog && (
                      <span>
                        {localFilters
                          ? `${papers.length} on this page`
                          : `${total.toLocaleString("en")} ${total === 1 ? "paper" : "papers"}`}
                      </span>
                    ))}
            </div>
            {!isRadar && (
              <label className="discover-choice">
                <ArrowDownWideNarrow size={16} />
                <select
                  aria-label="Rank papers"
                  value={sort}
                  onChange={(e) => { setSort(e.target.value); setFilters({ page: "" }); }}
                >
                  <option value="default">
                    {query ? "Relevance" : "Newest first"}
                  </option>
                  <option value="trending">Trending</option>
                  <optgroup label="Top Voted">
                    <option value="top-week">This Week's Top</option>
                    <option value="top-all">All-Time Top</option>
                  </optgroup>
                  {query && <option value="newest">Newest on page</option>}
                  <option value="title">Title A–Z on page</option>
                </select>
                <ChevronDown size={15} />
              </label>
            )}
          </div>
          {!isRadar && activeFilters > 0 && (
            <div className="discover-chips mb-4">
              {feed.id !== "all" && (
                <button
                  type="button"
                  onClick={() => setFilters({ filter: "" })}
                >
                  {feed.label} <X size={13} />
                </button>
              )}
              {(task || method) && (
                <button
                  type="button"
                  onClick={() => setFilters({ task: "", method: "" })}
                >
                  {task ? `Task · ${task}` : `Method · ${method}`}{" "}
                  <X size={13} />
                </button>
              )}
              {categories.map((id) => (
                <button
                  type="button"
                  key={id}
                  disabled={radarLoading}
                  onClick={() => {
                    setFilters({
                      category: categories.filter((item) => item !== id),
                      page: "",
                    });
                    invalidateRadar();
                  }}
                >
                  {id}
                  <X size={13} />
                </button>
              ))}
            </div>
          )}
          {isRadar && radar && (
            <div className="radar-details">
              <p>
                {radar.date_window.start_date} – {radar.date_window.end_date} ·{" "}
                {radar.fusion_method.replaceAll("_", " ")}
              </p>
              {radar.warnings.map((warning) => (
                <p key={warning.topic} role="status">
                  {warning.topic} · {warning.message}
                </p>
              ))}
            </div>
          )}
          {busy ? (
            <LoadingPapers />
          ) : !isRadar && error ? (
            <div className="studio-panel discover-empty" role="alert">
              <h2>Couldn’t load papers</h2>
              <p>{error}</p>
              <button
                className="studio-button secondary"
                onClick={() => setReload((i) => i + 1)}
              >
                Retry search
              </button>
            </div>
          ) : papers.length ? (
            <div className="discover-list">
              {papers.map((paper, i) => (
                <PaperCard
                  key={paper.arxiv_id}
                  paper={paper}
                  index={i}
                  onSelectMethod={
                    isRadar
                      ? undefined
                      : (value) => setFilters({ method: value, task: "" })
                  }
                />
              ))}
            </div>
          ) : (
            <section className="studio-panel discover-empty">
              {isRadar ? (
                <Radar size={32} strokeWidth={1.4} />
              ) : (
                <Search size={28} />
              )}
              {isRadar && !radar ? (
                <>
                  <h2>
                    {topics.length
                      ? "Ready to compare topics"
                      : "What are you following?"}
                  </h2>
                  <p>
                    {topics.length
                      ? "Run Radar to see the strongest matches for your topics."
                      : "Add a topic or choose a preset above. Radar ranks papers from the selected date range."}
                  </p>
                </>
              ) : (
                <>
                  <h2>
                    {localFilters && !isRadar
                      ? "No matches on this page"
                      : "No matching papers"}
                  </h2>
                  <p>
                    {isRadar
                      ? "Try different topics or a wider date range."
                      : localFilters
                        ? "Try another page or remove a filter."
                        : "Try a broader search or a different research domain."}
                  </p>
                  {activeFilters > 0 && (
                    <button
                      type="button"
                      className="studio-button secondary"
                      onClick={clearFilters}
                    >
                      Clear filters
                    </button>
                  )}
                  {!isRadar && arxivId && !total && (
                    <button
                      type="button"
                      disabled={ingesting}
                      className="studio-button"
                      onClick={() => void ingest(arxivId)}
                    >
                      {ingesting ? (
                        <Loader2 size={15} className="animate-spin" />
                      ) : (
                        <ArrowRight size={15} />
                      )}
                      {ingesting
                        ? "Fetching and indexing…"
                        : `Fetch and index arXiv ${arxivId}`}
                    </button>
                  )}
                </>
              )}
            </section>
          )}
          {!isRadar && !loading && !error && (pages > 1 || page > 1) && (
            <nav
              className="discover-pagination"
              aria-label="Paper result pages"
            >
              <button
                className="studio-button secondary"
                disabled={page <= 1}
                onClick={() => goToPage(page - 1)}
              >
                <ArrowLeft size={14} />
                Previous
              </button>
              <span>
                Page {page} of {pages}
              </span>
              <button
                className="studio-button secondary"
                disabled={page >= pages}
                onClick={() => goToPage(page + 1)}
              >
                Next
                <ArrowRight size={14} />
              </button>
            </nav>
          )}
        </div>
      </div>
    </div>
  );
}
