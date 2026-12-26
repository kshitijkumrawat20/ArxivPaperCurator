"use client";
import { useAuth } from "@/components/auth-provider";

import { ArrowRight, ArrowUpRight, Bookmark, BrainCircuit, Code2, Languages, Network, RefreshCw, Scan, Search, Trophy } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { PaperCard } from "@/components/paper-card";
import { ResearchPlot } from "@/components/research-plot";
import { PaperCardSkeleton } from "@/components/skeletons";
import { discover, getTasksSummary, getCachedTasksSummary, type DiscoveryResponse, type TasksSummaryResponse } from "@/lib/api";

const topics = [
  { name: "Artificial intelligence", id: "cs.AI", icon: BrainCircuit },
  { name: "Machine learning", id: "cs.LG", icon: Network },
  { name: "Computer vision", id: "cs.CV", icon: Scan },
  { name: "Computation and language", id: "cs.CL", icon: Languages },
];

function Benchmarks({ tasks }: { tasks: TasksSummaryResponse }) {
  // Keep the task, dataset and source attached to every reported value.
  const groups = tasks.groups.filter(group => group.results.length);
  const featured = groups[0]?.results[0];
  if (!featured) return (
    <div className="studio-panel feed-message">
      <p>Benchmark scores will appear here as papers report results.</p>
      <Link href="/tasks">Browse leaderboards <ArrowRight size={14} /></Link>
    </div>
  );
  const href = `/papers/${encodeURIComponent(featured.arxiv_id)}?tab=benchmarks`;
  const results = groups.flatMap(group =>
    group.results.filter(result => result.arxiv_id === featured.arxiv_id)
      .map(result => ({ task: group.task, dataset: group.dataset, ...result })),
  );
  return (
    <article className="benchmark-feature studio-panel">
      <div className="feature-heading">
        <p className="studio-kicker"><Trophy size={14} /> Benchmark results</p>
        <h3><Link href={href}>{featured.title} <ArrowUpRight size={16} /></Link></h3>
      </div>
      <div className="benchmark-list">
        {results.slice(0,3).map(({ dataset, metric, score, task }, index) => (
          <Link key={index} href={`/tasks?task=${encodeURIComponent(task)}`} title={task}>
            <span>{dataset}<small>{metric}</small></span>
            <strong>{score}</strong>
          </Link>
        ))}
      </div>
      <Link className="feature-link" href="/tasks">All leaderboards <ArrowRight size={15} /></Link>
    </article>
  );
}

export default function HomePage() {
  const { user } = useAuth();

  const [catalog, setCatalog] = useState<DiscoveryResponse | null>(null);
  const [tasks, setTasks] = useState<TasksSummaryResponse | null>(getCachedTasksSummary);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [tasksLoading, setTasksLoading] = useState(() => !getCachedTasksSummary());
  const [catalogError, setCatalogError] = useState(false);
  const [tasksError, setTasksError] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    // Independent requests let the feed remain useful if leaderboards are offline.
    setCatalogLoading(true);
    setCatalogError(false);
    discover({ size: 6, offset: 0 }, controller.signal)
      .then(result => { if (!controller.signal.aborted) setCatalog(result); })
      .catch(() => { if (!controller.signal.aborted) { setCatalog(null); setCatalogError(true); } })
      .finally(() => { if (!controller.signal.aborted) setCatalogLoading(false); });
    return () => controller.abort();
  }, [reload, user?.id]);

  useEffect(() => {
    const controller = new AbortController();
    setTasksLoading(!getCachedTasksSummary());
    setTasksError(false);
    getTasksSummary(controller.signal)
      .then(result => { if (!controller.signal.aborted) setTasks(result); })
      .catch(() => { if (!controller.signal.aborted) { setTasks(null); setTasksError(true); } })
      .finally(() => { if (!controller.signal.aborted) setTasksLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const taskCount = tasks ? new Set(tasks.groups.map(group => group.task.trim().toLowerCase())).size : null;
  const resultCount = tasks?.groups.reduce((sum, group) => sum + group.results.length, 0);
  const number = (value: number) => value.toLocaleString("en");

  return (
    <div className="studio-page journal-home">
      <header className="catalog-intro">
        <div className="intro-copy">
          <h1>Explore AI <em>research.</em></h1>
          <p>Discover AI research papers, query the grounded RAG Copilot, read parsed papers, compare leaderboards, and match papers to your project.</p>
          <form action="/discover" method="get" role="search" className="journal-search">
            <Search size={19} aria-hidden="true" />
            <label htmlFor="catalog-search" className="sr-only">Search the research catalog</label>
            <input id="catalog-search" name="q" type="search" maxLength={500} placeholder="Search papers or topics" />
            <button type="submit" aria-label="Search" className="studio-button"><span>Search</span><ArrowRight size={16}/></button>
          </form>
          <div className="intro-topics">
            <span>Try</span>
            {["Diffusion models","AI agents","Computer vision"].map(topic => (
              <Link key={topic} href={`/discover?q=${encodeURIComponent(topic)}`}>{topic}</Link>
            ))}
          </div>
        </div>
        <ResearchPlot />
      </header>
      <div className="journal-layout">
        <section aria-labelledby="latest-research" className="home-feed">
          <div className="journal-section-title">
            <h2 id="latest-research">Latest papers</h2>
            <nav aria-label="Paper collections">
              <Link href="/discover?filter=code"><Code2 size={15}/>With code</Link>
              <Link href="/discover?filter=benchmarks"><Trophy size={14}/>Benchmarks</Link>
              <Link href="/saved"><Bookmark size={14}/>Saved</Link>
            </nav>
          </div>
          {catalogLoading ? (
            <div role="status" aria-label="Loading latest research" className="feed-list">
              {Array.from({ length: 3 }, (_, i) => <PaperCardSkeleton key={i} />)}
            </div>
          ) : catalogError ? (
            <div role="alert" className="studio-panel feed-message">
              <p>We couldn’t load the latest papers. Try again in a moment.</p>
              <button type="button" className="studio-button secondary" onClick={() => setReload(value => value + 1)}>
                <RefreshCw size={15} /> Retry catalog
              </button>
            </div>
          ) : catalog?.papers.length ? (
            <>
              <div className="feed-list">
                {catalog.papers.map((paper,index) => <PaperCard key={paper.arxiv_id} paper={paper} index={index} />)}
              </div>
              <Link className="studio-button secondary all-papers" href="/discover">
                Browse all {number(catalog.total)} papers <ArrowRight size={16} />
              </Link>
            </>
          ) : <p className="studio-panel feed-message">New research will appear here when papers are indexed.</p>}
        </section>
        <aside className="journal-rail" aria-label="Research highlights">
          <section>
            <div className="journal-section-title"><h2>Research spotlight</h2></div>
            {tasksLoading ? (
              <div className="studio-panel feature-skeleton" role="status" aria-label="Loading featured results">
                <div className="skeleton-shimmer h-3 w-32"/>
                <div className="skeleton-shimmer h-14 w-full"/>
                <div className="skeleton-shimmer h-28 w-full"/>
              </div>
            ) : tasksError || !tasks ? (
              <div className="studio-panel feed-message" role="alert">
                <p>Benchmark results are unavailable.</p>
                <button type="button" className="studio-button secondary" onClick={() => setReload(value => value + 1)}><RefreshCw size={14} />Try again</button>
              </div>
            ) : <Benchmarks tasks={tasks} />}
          </section>
          <section className="field-list">
            <h2>Browse by field</h2>
            {topics.map(({ name, id, icon: Icon }) => (
              <Link key={id} href={`/discover?category=${id}`}><Icon size={16}/>{name}<small>{id}</small></Link>
            ))}
            <Link className="feature-link" href="/discover">All domains <ArrowRight size={14}/></Link>
          </section>
          <section aria-label="Catalog statistics" className="home-totals">
            <h2>In the catalog</h2>
            <Link href="/discover">Papers <span>{catalog ? number(catalog.total) : "—"}</span></Link>
            <Link href="/tasks">Tasks <span>{taskCount !== null ? number(taskCount) : "—"}</span></Link>
            <Link href="/tasks">Task and dataset pairs <span>{tasks ? number(tasks.total_groups) : "—"}</span></Link>
            <Link href="/tasks">Reported results <span>{resultCount == null ? "—" : number(resultCount)}</span></Link>
          </section>
        </aside>
      </div>
    </div>
  );
}
