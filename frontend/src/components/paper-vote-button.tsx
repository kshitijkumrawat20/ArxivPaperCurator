"use client";

import { useEffect, useRef, useState } from "react";
import { useClerk } from "@clerk/nextjs";
import { ChevronUp } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { getVote, setVote, type PaperPreview } from "@/lib/api";

export function PaperVoteButton({ paper }: { paper: PaperPreview }) {
  const { user } = useAuth();
  const { openSignIn } = useClerk();
  const [state, setState] = useState({ upvoted: !!paper.upvoted, upvote_count: paper.upvote_count ?? 0 });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    setState({ upvoted: !!paper.upvoted, upvote_count: paper.upvote_count ?? 0 });
    setError("");
    if (paper.upvote_count === undefined) {
      getVote(paper.arxiv_id, controller.signal).then(value => {
        if (!lock.current && !controller.signal.aborted) setState(value);
      }).catch(() => {});
    }
    return () => controller.abort();
  }, [paper.arxiv_id, paper.upvoted, paper.upvote_count, user?.id]);

  async function toggle() {
    if (!user) return void openSignIn();
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    const next = !state.upvoted;
    setState({ upvoted: next, upvote_count: Math.max(0, state.upvote_count + (next ? 1 : -1)) });
    try {
      setState(await setVote(paper.arxiv_id, next));
      window.dispatchEvent(new Event("curator:vote-updated"));
    } catch {
      setState(state);
      setError("Vote could not be saved. Try again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return <span className="inline-flex items-center gap-2">
    <button type="button" onClick={toggle} disabled={busy} aria-pressed={state.upvoted}
      aria-label={state.upvoted ? "Remove upvote" : "Upvote paper"}
      className={`focus-ring inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs tabular-nums ${state.upvoted ? "border-indigo-400 text-indigo-300" : "border-zinc-700 text-zinc-400 hover:text-zinc-200"}`}>
      <ChevronUp size={15} aria-hidden="true" />{state.upvote_count}
    </button>
    {error && <small role="status" className="text-rose-300">{error}</small>}
  </span>;
}
