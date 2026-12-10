"use client";

import { ArrowRight, Search, Sigma, Trophy, MessageSquareText, RefreshCw } from "lucide-react";
import { SignInButton, SignUpButton, UserButton } from "@clerk/nextjs";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { CuratorMark, GitHubIcon, HuggingFaceIcon } from "@/components/brand-icons";
import { PaperCard } from "@/components/paper-card";
import { PaperCardSkeleton } from "@/components/skeletons";
import { discover, getTasksSummary, type DiscoveryResponse, type TasksSummaryResponse } from "@/lib/api";

const topics = ["cs.AI", "cs.CL", "cs.LG", "cs.CV"];
const features = [
  { icon: Sigma, title: "30-Second Triage & TeX Math", description: "Find the problem, core delta, and main result at a glance. Read TeX-native equations with a KaTeX symbol decoder.", accent: "text-cyan-300" },
  { icon: Trophy, title: "Code & SOTA Leaderboards", description: "Follow extracted GitHub repositories and Hugging Face models and datasets. Compare reported results by task and metric.", accent: "text-amber-300" },
  { icon: MessageSquareText, title: "Citation-Grounded AI Workbench", description: "Ask questions across paper sections, inspect supporting passages, and follow citations back to their source.", accent: "text-emerald-300" },
];

export default function HomePage() {
  const { user } = useAuth();
  const [catalog, setCatalog] = useState<DiscoveryResponse | null>(null);
  const [tasks, setTasks] = useState<TasksSummaryResponse | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [tasksLoading, setTasksLoading] = useState(true);
  const [catalogError, setCatalogError] = useState(false);
  const [tasksError, setTasksError] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    // Independent requests let the feed remain useful if leaderboards are offline.
    setCatalogLoading(true);
    setTasksLoading(true);
    setCatalogError(false);
    setTasksError(false);
    discover({ size: 6, offset: 0 }, controller.signal)
      .then(result => { if (!controller.signal.aborted) setCatalog(result); })
      .catch(() => { if (!controller.signal.aborted) { setCatalog(null); setCatalogError(true); } })
      .finally(() => { if (!controller.signal.aborted) setCatalogLoading(false); });
    getTasksSummary(controller.signal)
      .then(result => { if (!controller.signal.aborted) setTasks(result); })
      .catch(() => { if (!controller.signal.aborted) { setTasks(null); setTasksError(true); } })
      .finally(() => { if (!controller.signal.aborted) setTasksLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const taskCount = tasks ? new Set(tasks.groups.map(group => group.task.trim().toLowerCase())).size : null;
  const resultCount = tasks?.groups.reduce((sum, group) => sum + group.results.length, 0);
  const number = (value: number) => value.toLocaleString("en");
  const stats = [
    { label: "Indexed Papers", value: catalog ? number(catalog.total) : "Unavailable", detail: "Live indexed catalog", loading: catalogLoading },
    { label: "Tracked Tasks & Benchmarks", value: taskCount !== null ? number(taskCount) + " tasks" : "Unavailable", detail: resultCount !== undefined ? number(resultCount) + " reported results · " + number(tasks!.total_groups) + " task–dataset groups" : "Live leaderboard catalog", loading: tasksLoading },
    { label: "Parsing Engine", value: "TeX-AST + PDF", detail: "TeX-first · PDF fallback", loading: false },
    { label: "Search & RAG", value: "Hybrid RRF + Citations", detail: "Retrieve, read, verify", loading: false },
  ];

  return (
    <main className="min-h-screen bg-[var(--canvas)] text-zinc-100">
      <header className="border-b border-zinc-800 bg-[var(--shell)]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Link href="/" className="focus-ring flex items-center gap-2.5 rounded text-sm font-semibold">
            <CuratorMark size={28} className="text-cyan-400" />ArXivPaperCurator
          </Link>
          <nav aria-label="Main navigation" className="order-3 flex w-full flex-wrap items-center gap-x-5 gap-y-2 text-xs text-zinc-300 lg:order-none lg:w-auto">
            <Link href="/discover" className="focus-ring rounded hover:text-cyan-300">Browse Papers</Link>
            <Link href="/tasks" className="focus-ring rounded hover:text-cyan-300">Tasks & Leaderboards</Link>
            <Link href="/match" prefetch={false} className="focus-ring rounded hover:text-cyan-300">Project Match</Link>
          </nav>
          <div className="flex items-center gap-2">
            {user ? <UserButton /> : <>
              <SignInButton mode="modal"><button type="button" className="focus-ring rounded-md border border-zinc-700 px-3 py-2 text-xs text-zinc-200 hover:bg-zinc-800">Sign In</button></SignInButton>
              <SignUpButton mode="modal"><button type="button" className="focus-ring rounded-md bg-cyan-400 px-3 py-2 text-xs font-semibold text-zinc-950 hover:bg-cyan-300">Get Started</button></SignUpButton>
            </>}
          </div>
        </div>
      </header>

      <section className="mx-auto max-w-5xl px-5 pb-7 pt-10 sm:px-8 sm:pt-12">
        <p className="font-mono text-xs uppercase leading-6 tracking-widest text-cyan-400">Open Research Catalog · TeX-First RAG · Code & Benchmarks</p>
        <h1 className="mt-4 max-w-4xl font-serif text-3xl font-semibold leading-tight tracking-tight sm:text-[42px]">
          Every arXiv AI Paper, Paired With Code, Benchmarks & Grounded Q&A.
        </h1>
        <p className="mt-4 text-sm leading-6 text-zinc-400">TeX-native equations and tables, linked GitHub & Hugging Face artifacts, and citation-backed AI reading.</p>
        <form action="/discover" method="get" className="mt-6 flex items-center gap-3 rounded-lg border border-zinc-800 bg-zinc-900/90 p-2 pl-4 focus-within:border-cyan-500/50">
          <Search size={18} className="shrink-0 text-cyan-400" />
          <label htmlFor="catalog-search" className="sr-only">Search the research catalog</label>
          <input id="catalog-search" name="q" type="search" maxLength={500} placeholder="Search papers, methods, or research topics…" className="min-w-0 flex-1 bg-transparent py-2 text-sm text-zinc-100 outline-none placeholder:text-zinc-500" />
          <button type="submit" className="focus-ring flex items-center gap-2 rounded-md bg-cyan-400 px-3 py-2 text-xs font-semibold text-zinc-950 hover:bg-cyan-300">Search <ArrowRight size={14} /></button>
        </form>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {topics.map(topic => <Link key={topic} href={`/discover?category=${encodeURIComponent(topic)}`} className="focus-ring rounded border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 font-mono text-[11px] text-zinc-300 hover:border-cyan-500/40 hover:text-cyan-300">{topic}</Link>)}
          <Link href="/discover?filter=code" className="focus-ring flex items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/15 px-2.5 py-1.5 text-[11px] text-emerald-300"><GitHubIcon size={13} />With Code</Link>
          <Link href="/discover?filter=benchmarks" className="focus-ring flex items-center gap-1.5 rounded border border-amber-500/30 bg-amber-500/15 px-2.5 py-1.5 text-[11px] text-amber-300"><Trophy size={13} />Benchmarks</Link>
        </div>
      </section>

      <div className="mx-auto max-w-7xl px-5 sm:px-8">
        <section aria-label="Catalog statistics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {stats.map(stat => <div key={stat.label} className="rounded-lg border border-zinc-800 bg-[var(--surface)] p-4">
            <h2 className="font-mono text-[10px] uppercase tracking-wider text-zinc-400">{stat.label}</h2>
            {stat.loading ? <div role="status" aria-label={`Loading ${stat.label}`} className="skeleton-shimmer mt-3 h-6 w-32 rounded" /> : <p className="mt-2 text-lg font-semibold text-zinc-100">{stat.value}</p>}
            <p className="mt-2 text-[11px] text-zinc-400">{stat.detail}</p>
          </div>)}
        </section>
        {tasksError && <p role="status" className="mt-3 text-xs text-amber-300">Leaderboard counts are temporarily unavailable. <button type="button" onClick={() => setReload(value => value + 1)} className="focus-ring underline underline-offset-4">Retry</button></p>}

        <section aria-labelledby="latest-research" className="py-8">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <div className="mb-2 flex items-center gap-2 font-mono text-[10px] uppercase tracking-widest text-emerald-300"><GitHubIcon size={13} /><HuggingFaceIcon size={16} />From the live catalog</div>
              <h2 id="latest-research" className="text-xl font-semibold tracking-tight">Latest Research With Code & Benchmarks</h2>
              <p className="mt-2 text-xs leading-5 text-zinc-400">The six newest papers in the indexed catalog. Code, artifacts, and benchmark badges appear where available.</p>
            </div>
            <Link href="/discover" className="focus-ring inline-flex items-center gap-2 rounded text-sm font-medium text-cyan-300 hover:text-cyan-200">Browse All Papers <ArrowRight size={15} /></Link>
          </div>
          {catalogLoading ? <div role="status" aria-label="Loading latest research" className="space-y-3">{Array.from({ length: 6 }, (_, index) => <PaperCardSkeleton key={index} />)}</div> :
            catalogError ? <div role="alert" className="rounded-lg border border-zinc-800 bg-[var(--surface)] p-8 text-center">
              <p className="text-sm text-zinc-200">The live catalog is temporarily unavailable.</p>
              <p className="mt-2 text-xs text-zinc-400">You can still browse the workspace or retry the feed.</p>
              <button type="button" onClick={() => setReload(value => value + 1)} className="focus-ring mx-auto mt-4 flex items-center gap-2 rounded-md border border-cyan-500/30 bg-cyan-500/15 px-3 py-2 text-xs text-cyan-300"><RefreshCw size={13} />Retry catalog</button>
            </div> :
            catalog?.papers.length ? <div className="space-y-3">{catalog.papers.slice(0, 6).map((paper, index) => <PaperCard key={paper.arxiv_id} paper={paper} index={index} />)}</div> :
            <div className="rounded-lg border border-dashed border-zinc-800 bg-[var(--surface)] p-8 text-center text-sm text-zinc-400">No papers have been indexed yet. New research will appear here as the catalog grows.</div>}
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800 pt-4">
            <p className="text-xs text-zinc-400">Browse freely. Sign in to save papers, match projects, and ask AI.</p>
            <Link href="/tasks" className="focus-ring inline-flex items-center gap-2 rounded text-sm text-cyan-300 hover:text-cyan-200">Explore SOTA Leaderboards <ArrowRight size={15} /></Link>
          </div>
        </section>

        <section aria-label="Research workflow" className="grid gap-3 pb-10 md:grid-cols-3">
          {features.map(({ icon: Icon, title, description, accent }) => <article key={title} className="rounded-lg border border-zinc-800 bg-zinc-900/80 p-5">
            <Icon size={20} className={accent} /><h2 className="mt-4 text-sm font-semibold">{title}</h2><p className="mt-2 text-xs leading-6 text-zinc-400">{description}</p>
          </article>)}
        </section>
      </div>
      <footer className="border-t border-zinc-800 px-5 py-5 text-center font-mono text-[10px] text-zinc-400">ArXivPaperCurator · Open discovery. Evidence-first reading.</footer>
    </main>
  );
}
