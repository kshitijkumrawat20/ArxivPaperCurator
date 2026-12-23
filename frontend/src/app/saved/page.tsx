"use client";

import { SignInButton } from "@clerk/nextjs";
import { ArrowRight, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { PaperCard } from "@/components/paper-card";
import { PaperCardSkeleton } from "@/components/skeletons";
import { useAuth } from "@/components/auth-provider";
import { getPaper, type PaperPreview } from "@/lib/api";
import "./saved.css";

function LibraryIllustration() {
  return (
    <svg
      viewBox="0 0 166 120"
      fill="none"
      className="library-illustration"
      aria-hidden="true"
    >
      <path d="M4 111H162" stroke="var(--line)" />
      {[-15, 15, 0].map((angle) => (
        <g
          key={angle}
          transform={`translate(${angle * 1.6} ${angle ? 10 : 0}) rotate(${angle} 83 96)`}
        >
          <rect
            x="47"
            y="7"
            width="72"
            height="98"
            rx="4"
            fill={angle ? "var(--surface-raised)" : "var(--surface)"}
            stroke="var(--strong)"
          />
          <path d="M58 27H90M58 33H82" stroke="currentColor" strokeWidth="2" />
          <path
            d="M58 46H108M58 52H98M58 58H108M58 64H104M58 70H108M58 76H94M58 87H78"
            stroke="var(--strong)"
          />
        </g>
      ))}
      <path d="M96 6H111V35L103.5 29L96 35Z" fill="currentColor" />
    </svg>
  );
}

export default function SavedPapersPage() {
  const {
    user,
    savedPapers,
    loading: workspaceLoading,
    error,
    refreshWorkspace,
  } = useAuth();
  const [papers, setPapers] = useState<PaperPreview[]>([]);
  const [loading, setLoading] = useState(false);
  const [unavailable, setUnavailable] = useState(0);
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");

  useEffect(() => {
    setUnavailable(0);
    if (!user || !savedPapers.length) {
      setPapers([]);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    // One unavailable paper should not hide the rest of the library.
    void Promise.allSettled(
      savedPapers.map(async (saved) => {
        const {
          arxiv_id,
          title,
          abstract,
          authors,
          categories,
          published_date,
          pdf_url,
          upvote_count, upvoted, external_score,
          insight_summary,
        } = await getPaper(saved.arxiv_id, controller.signal);
        return {
          arxiv_id,
          title,
          abstract,
          authors,
          categories,
          published_date,
          pdf_url, upvote_count, upvoted, external_score,
          insight_summary,
        };
      }),
    ).then((results) => {
      if (controller.signal.aborted) return;
      const loaded = results.flatMap((item) =>
        item.status === "fulfilled" ? [item.value] : [],
      );
      setPapers(loaded);
      setUnavailable(results.length - loaded.length);
      setLoading(false);
    });
    return () => controller.abort();
  }, [user, savedPapers, retry]);

  const term = query.trim().toLowerCase();
  const filteredPapers = term
    ? papers.filter((paper) =>
        [paper.title, paper.arxiv_id, paper.abstract].some((value) =>
          value?.toLowerCase().includes(term),
        ),
      )
    : papers;
  const count = savedPapers.length;
  const busy = workspaceLoading || loading;
  const failed = Boolean(user && !count && error);

  return (
    <div className="studio-page library">
      <header className="library-header">
        <div>
          <p className="studio-kicker">Personal library</p>
          <h1 className="studio-title">Saved papers</h1>
          {user && count > 0 && (
            <p className="studio-description" aria-live="polite">
              {term && !busy && `${filteredPapers.length} of `}
              {count} {count === 1 ? "paper" : "papers"} in your reading list
            </p>
          )}
        </div>
        {user && count > 0 && (
          <label className="library-search">
            <Search size={17} />
            <input
              aria-label="Search saved papers"
              type="search"
              placeholder="Search your library"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
        )}
      </header>

      {busy ? (
        <div
          className="library-list"
          role="status"
          aria-label="Loading saved papers"
        >
          {Array.from({ length: Math.min(count || 2, 4) }, (_, i) => (
            <PaperCardSkeleton key={i} />
          ))}
        </div>
      ) : failed ? (
        <section className="studio-panel library-empty" role="alert">
          <h2>Couldn’t open your library</h2>
          <p>{error}</p>
          <div className="library-actions">
            <button
              className="studio-button"
              onClick={() => {
                setLoading(true);
                void refreshWorkspace()
                  .catch(() => {})
                  .finally(() => setLoading(false));
              }}
            >
              Try again
            </button>
          </div>
        </section>
      ) : !user || !count ? (
        <section className="studio-panel library-empty">
          <LibraryIllustration />
          <h2>
            {user
              ? "Your reading list is empty"
              : "Keep your reading list in one place"}
          </h2>
          <p>
            {user
              ? "Use the bookmark on any paper to save it here for later."
              : "Sign in to save papers and return to them on any device."}
          </p>
          <div className="library-actions">
            {!user && (
              <SignInButton mode="modal" fallbackRedirectUrl="/saved">
                <button type="button" className="studio-button">
                  Sign in
                  <ArrowRight size={15} />
                </button>
              </SignInButton>
            )}
            <Link
              href="/discover"
              className={user ? "studio-button" : "studio-button secondary"}
            >
              Explore papers{user && <ArrowRight size={15} />}
            </Link>
          </div>
        </section>
      ) : (
        <>
          {unavailable > 0 && (
            <div className="studio-panel library-warning" role="alert">
              Couldn’t load {unavailable} saved{" "}
              {unavailable === 1 ? "paper" : "papers"}.
              <button
                type="button"
                onClick={() => setRetry((value) => value + 1)}
              >
                Retry
              </button>
            </div>
          )}
          {filteredPapers.length ? (
            <div className="library-list">
              {filteredPapers.map((paper, index) => (
                <PaperCard key={paper.arxiv_id} paper={paper} index={index} />
              ))}
            </div>
          ) : term && papers.length ? (
            <section className="studio-panel library-empty">
              <h2>No matches for “{query.trim()}”</h2>
              <p>Try another title, keyword, or arXiv ID.</p>
              <div className="library-actions">
                <button
                  type="button"
                  className="studio-button secondary"
                  onClick={() => setQuery("")}
                >
                  Clear search
                </button>
              </div>
            </section>
          ) : null}
        </>
      )}
    </div>
  );
}
