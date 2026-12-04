"use client";

import { Bookmark, Search, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { PaperCard } from "@/components/paper-card";
import { useAuth } from "@/components/auth-provider";
import { ApiError, getPaper, type PaperPreview } from "@/lib/api";

export default function SavedPapersPage() {
  const { user, savedPapers } = useAuth();
  const [papers, setPapers] = useState<PaperPreview[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    if (!user || savedPapers.length === 0) {
      setPapers([]);
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);
    void Promise.all(
      savedPapers.map(async (saved) => {
        const paper = await getPaper(saved.arxiv_id);
        return {
          arxiv_id: paper.arxiv_id,
          title: paper.title,
          abstract: paper.abstract,
          authors: paper.authors,
          categories: paper.categories,
          published_date: paper.published_date,
          pdf_url: paper.pdf_url,
        } satisfies PaperPreview;
      }),
    )
      .then((results) => {
        if (active) setPapers(results);
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(
            loadError instanceof ApiError
              ? loadError.message
              : "Could not load saved paper details.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [savedPapers, user]);

  const filteredPapers = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    if (!normalized) return papers;
    return papers.filter(
      (paper) =>
        paper.title.toLowerCase().includes(normalized) ||
        paper.arxiv_id.toLowerCase().includes(normalized) ||
        (paper.abstract ?? "").toLowerCase().includes(normalized),
    );
  }, [papers, query]);

  return (
    <div className="mx-auto max-w-[1180px]">
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-3 flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-indigo-200/75">
            <Bookmark size={13} /> Personal library
          </div>
          <h1 className="text-2xl font-semibold tracking-[-0.035em] text-zinc-100 sm:text-[30px]">
            Saved papers
          </h1>
          <p className="mt-2 text-sm text-zinc-500">
            {savedPapers.length} paper{savedPapers.length === 1 ? "" : "s"} in your library
          </p>
        </div>
        {user && savedPapers.length > 0 && (
          <label className="flex w-full items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900/50 px-3 py-2.5 sm:w-72">
            <Search size={14} className="text-zinc-600" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Filter your library"
              className="min-w-0 flex-1 bg-transparent text-xs text-zinc-200 outline-none placeholder:text-zinc-600"
            />
          </label>
        )}
      </header>

      {!user ? (
        <section className="surface-card rounded-xl px-6 py-12 text-center">
          <Bookmark size={22} className="mx-auto mb-4 text-indigo-200/70" />
          <h2 className="text-sm font-medium text-zinc-200">Sign in to save your reading list</h2>
          <p className="mx-auto mt-2 max-w-sm text-xs leading-6 text-zinc-500">
            Bookmarked papers are kept in your private workspace and follow you across sessions.
          </p>
          <Link
            href="/login"
            className="focus-ring mt-5 inline-flex items-center gap-2 rounded-lg bg-zinc-100 px-4 py-2.5 text-xs font-medium text-zinc-950 hover:bg-white"
          >
            Sign in <Sparkles size={13} />
          </Link>
        </section>
      ) : loading ? (
        <div className="grid gap-3 lg:grid-cols-2" role="status" aria-label="Loading saved papers">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className="surface-card h-52 animate-pulse rounded-xl p-5">
              <div className="h-3 w-1/4 rounded bg-zinc-800" />
              <div className="mt-5 h-4 w-4/5 rounded bg-zinc-800" />
              <div className="mt-3 h-3 w-full rounded bg-zinc-900" />
              <div className="mt-2 h-3 w-2/3 rounded bg-zinc-900" />
            </div>
          ))}
        </div>
      ) : error ? (
        <div role="alert" className="rounded-xl border border-rose-400/20 bg-rose-400/[0.05] p-4 text-xs text-rose-200">
          {error}
        </div>
      ) : filteredPapers.length > 0 ? (
        <div className="grid gap-3 lg:grid-cols-2">
          {filteredPapers.map((paper, index) => (
            <PaperCard key={paper.arxiv_id} paper={paper} index={index} />
          ))}
        </div>
      ) : (
        <section className="surface-card rounded-xl px-6 py-12 text-center">
          <Bookmark size={22} className="mx-auto mb-4 text-zinc-700" />
          <h2 className="text-sm font-medium text-zinc-300">
            {query ? "No saved papers match that filter" : "Your reading list is empty"}
          </h2>
          <p className="mt-2 text-xs text-zinc-600">
            Browse the corpus and bookmark papers to keep them here.
          </p>
          {!query && (
            <Link href="/discover" className="mt-4 inline-block text-xs text-indigo-200 hover:text-white">
              Explore papers
            </Link>
          )}
        </section>
      )}
    </div>
  );
}
