"use client";

import { Bookmark, Loader2, AlertCircle } from "lucide-react";
import { useClerk } from "@clerk/nextjs";
import { useState } from "react";
import { useAuth } from "@/components/auth-provider";

export function SavedPaperButton({
  arxivId,
  compact = false,
}: Readonly<{ arxivId: string; compact?: boolean }>) {
  const { openSignIn } = useClerk();
  const { user, savedPaperIds, savePaper, removeSavedPaper } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = savedPaperIds.has(arxivId);

  async function toggleSaved() {
    if (!user) {
      void openSignIn();
      return;
    }
    setLoading(true);
    setError(null);
    try {
      if (saved) await removeSavedPaper(arxivId);
      else await savePaper(arxivId);
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "Could not save this paper.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <button
      type="button"
      aria-label={saved ? "Remove saved paper" : "Save paper"}
      aria-pressed={saved}
      title={error ?? (saved ? "Saved to your library" : "Save paper")}
      disabled={loading}
      aria-busy={loading}
      onClick={() => void toggleSaved()}
      className={`focus-ring inline-flex items-center justify-center rounded-lg border transition disabled:opacity-50 ${
        compact ? "h-8 w-8" : "h-9 w-9"
      } ${
        saved
          ? "border-indigo-300/20 bg-indigo-300/[0.08] text-indigo-200"
          : error
            ? "border-rose-300/20 text-rose-200"
            : "border-zinc-800/80 bg-zinc-950/75 text-zinc-500 hover:border-zinc-700 hover:text-zinc-200"
      }`}
    >
      {loading ? <Loader2 size={16} className="animate-spin" /> : error ? <AlertCircle size={16} className="text-rose-300" /> : <Bookmark size={16} fill={saved ? "currentColor" : "none"} />}
    </button>
  );
}
