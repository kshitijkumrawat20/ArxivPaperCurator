"use client";

import { ArrowLeft, Sparkles } from "lucide-react";
import Link from "next/link";
import { OAuthButtons } from "@/components/oauth-buttons";

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#09090b] px-5 py-12 text-zinc-100">
      <div className="w-full max-w-[410px]">
        <Link
          href="/"
          className="focus-ring mb-8 inline-flex items-center gap-2 text-xs text-zinc-500 transition hover:text-zinc-200"
        >
          <ArrowLeft size={14} /> Back home
        </Link>
        <section className="surface-card rounded-2xl p-6 sm:p-8">
          <div className="mb-6 flex h-10 w-10 items-center justify-center rounded-xl border border-indigo-300/20 bg-indigo-300/[0.08] text-indigo-200">
            <Sparkles size={18} />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">Sign in to Curator</h1>
          <p className="mt-2 mb-7 text-xs leading-6 text-zinc-500">
            Save papers and projects, and keep your daily research credits in sync
            across devices.
          </p>
          <OAuthButtons />
          <p className="mt-6 border-t border-zinc-800/70 pt-5 text-center text-[10px] leading-relaxed text-zinc-600">
            You can explore the live research feed without signing in.
          </p>
        </section>
      </div>
    </main>
  );
}
