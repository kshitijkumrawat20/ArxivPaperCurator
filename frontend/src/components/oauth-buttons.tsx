"use client";

import { Github, Globe2 } from "lucide-react";
import { useState } from "react";
import type { Provider } from "@supabase/supabase-js";
import { useAuth } from "@/components/auth-provider";

export function OAuthButtons({ compact = false }: Readonly<{ compact?: boolean }>) {
  const { signInWithOAuth, configured } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [pendingProvider, setPendingProvider] = useState<Provider | null>(null);

  async function signIn(provider: Provider) {
    setError(null);
    setPendingProvider(provider);
    try {
      await signInWithOAuth(provider);
    } catch (signInError) {
      setError(
        signInError instanceof Error ? signInError.message : "Could not start sign-in.",
      );
    } finally {
      setPendingProvider(null);
    }
  }

  return (
    <div className="space-y-2.5">
      <button
        type="button"
        disabled={pendingProvider !== null}
        onClick={() => void signIn("github")}
        className={`focus-ring flex w-full items-center justify-center gap-2.5 rounded-xl border border-zinc-700/80 bg-zinc-100 font-medium text-zinc-950 transition hover:bg-white disabled:opacity-60 ${
          compact ? "px-4 py-3 text-xs" : "px-5 py-3.5 text-sm"
        }`}
      >
        <Github size={17} />
        {pendingProvider === "github" ? "Connecting..." : "Continue with GitHub"}
      </button>
      <button
        type="button"
        disabled={pendingProvider !== null}
        onClick={() => void signIn("google")}
        className={`focus-ring flex w-full items-center justify-center gap-2.5 rounded-xl border border-zinc-800 bg-zinc-900/70 font-medium text-zinc-200 transition hover:border-zinc-700 hover:bg-zinc-900 disabled:opacity-60 ${
          compact ? "px-4 py-3 text-xs" : "px-5 py-3.5 text-sm"
        }`}
      >
        <Globe2 size={17} className="text-indigo-200" />
        {pendingProvider === "google" ? "Connecting..." : "Continue with Google"}
      </button>
      {!configured && (
        <p className="text-center text-[10px] leading-relaxed text-zinc-600">
          Add Supabase URL and publishable key to enable OAuth sign-in.
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-lg border border-rose-400/20 bg-rose-400/[0.05] p-2.5 text-[11px] text-rose-200/90">
          {error}
        </p>
      )}
    </div>
  );
}
