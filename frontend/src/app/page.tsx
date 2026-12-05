"use client";

import {
  ArrowRight,
  Bookmark,
  BrainCircuit,
  Compass,
  FlaskConical,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { SignInButton, SignUpButton, UserButton } from "@clerk/nextjs";
import Link from "next/link";
import { AuthButtons } from "@/components/auth-buttons";
import { useAuth } from "@/components/auth-provider";

const capabilities = [
  {
    icon: Compass,
    title: "Paper Radar",
    description:
      "Fuse fresh research across multiple topics and discover the papers worth reading next.",
    accent: "text-indigo-200",
  },
  {
    icon: FlaskConical,
    title: "Project-to-Paper Match",
    description:
      "Map your project idea to relevant work using transparent metadata matches and evidence.",
    accent: "text-emerald-200",
  },
  {
    icon: BrainCircuit,
    title: "Paper Workbench",
    description:
      "Prepare a paper, inspect its sections, and generate an evidence-linked Deep Dive.",
    accent: "text-amber-200",
  },
];

export default function HomePage() {
  const { user, profile, loading: authLoading } = useAuth();

  return (
    <main className="min-h-screen overflow-hidden bg-[#09090b] text-zinc-100">
      <header className="mx-auto flex h-[76px] max-w-[1240px] items-center justify-between px-5 sm:px-8">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-indigo-300/20 bg-indigo-300/[0.08] text-indigo-200">
            <Sparkles size={17} />
          </span>
          <span className="text-xs font-semibold tracking-[0.12em]">ARXIV CURATOR</span>
        </Link>
        <nav className="flex items-center gap-2">
          <Link
            href="/discover"
            className="focus-ring hidden rounded-lg px-3 py-2 text-xs text-zinc-400 transition hover:text-zinc-100 sm:block"
          >
            Explore live feed
          </Link>
          {user ? (
            <div className="flex items-center gap-2">
              <span className="hidden rounded-full border border-emerald-400/15 bg-emerald-400/[0.05] px-2.5 py-1.5 font-mono text-[10px] text-emerald-200/80 sm:inline">
                {profile?.daily_credits_remaining ?? (authLoading ? "…" : "—")}/10 credits
              </span>
              <UserButton />
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <SignInButton mode="modal" fallbackRedirectUrl="/discover">
                <button className="focus-ring rounded-lg border border-zinc-800 px-3.5 py-2 text-xs text-zinc-300 transition hover:border-zinc-700 hover:text-white">
                  Sign in
                </button>
              </SignInButton>
              <SignUpButton mode="modal" fallbackRedirectUrl="/discover">
                <button className="focus-ring rounded-lg border border-zinc-800 px-3.5 py-2 text-xs text-zinc-300 transition hover:border-zinc-700 hover:text-white">
                  Sign up
                </button>
              </SignUpButton>
            </div>
          )}
        </nav>
      </header>

      <section className="relative mx-auto grid max-w-[1240px] items-center gap-14 px-5 pb-20 pt-16 sm:px-8 sm:pt-24 lg:grid-cols-[1.05fr_0.95fr] lg:gap-16 lg:pb-28">
        <div className="pointer-events-none absolute -left-40 top-0 h-[460px] w-[460px] rounded-full bg-indigo-500/[0.08] blur-[120px]" />
        <div className="relative">
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-indigo-300/15 bg-indigo-300/[0.05] px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-indigo-100/80">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" />
            Research, refined
          </div>
          <h1 className="max-w-[740px] text-[42px] font-semibold leading-[1.08] tracking-[-0.055em] text-zinc-50 sm:text-6xl lg:text-[68px]">
            Find the signal in{" "}
            <span className="bg-gradient-to-r from-indigo-200 via-zinc-100 to-emerald-200 bg-clip-text text-transparent">
              scientific research.
            </span>
          </h1>
          <p className="mt-6 max-w-[600px] text-sm leading-7 text-zinc-400 sm:text-base">
            Discover relevant arXiv papers, connect literature to your project, and
            explore evidence-grounded answers in one focused workspace.
          </p>
          <div className="mt-8 flex flex-col gap-3 sm:max-w-[350px]">
            {user ? (
              <Link
                href="/discover"
                className="focus-ring flex items-center justify-center gap-2 rounded-xl bg-zinc-100 px-5 py-3.5 text-sm font-medium text-zinc-950 hover:bg-white"
              >
                Continue to your workspace <ArrowRight size={15} />
              </Link>
            ) : (
              <AuthButtons compact />
            )}
            <Link
              href="/discover"
              className="focus-ring flex items-center justify-center gap-2 rounded-xl border border-zinc-800/80 bg-zinc-900/45 px-5 py-3.5 text-xs text-zinc-300 transition hover:border-zinc-700 hover:text-white"
            >
              Explore Live Feed <ArrowRight size={14} />
            </Link>
          </div>
          <div className="mt-6 flex items-center gap-2 text-[10px] text-zinc-600">
            <ShieldCheck size={13} className="text-emerald-300/70" />
            Public discovery. Personal saved workspace when you sign in.
          </div>
        </div>

        <div className="relative mx-auto w-full max-w-[520px]">
          <div className="absolute -inset-8 rounded-[36px] bg-gradient-to-br from-indigo-500/[0.11] via-transparent to-emerald-400/[0.08] blur-2xl" />
          <div className="relative rounded-2xl border border-zinc-800/80 bg-[#111113]/95 p-4 shadow-2xl shadow-black/50 sm:p-5">
            <div className="mb-5 flex items-center justify-between border-b border-zinc-800/70 pb-4">
              <div className="flex items-center gap-2">
                <Search size={14} className="text-indigo-200" />
                <span className="text-xs font-medium text-zinc-300">Research snapshot</span>
              </div>
              <span className="rounded-md border border-emerald-300/15 bg-emerald-300/[0.05] px-2 py-1 font-mono text-[9px] text-emerald-200/80">
                LIVE CORPUS
              </span>
            </div>
            <div className="space-y-3">
              {[
                ["Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", "cs.CL · 2020"],
                ["Self-RAG: Learning to Retrieve, Generate, and Critique", "cs.AI · 2023"],
                ["Corrective Retrieval Augmented Generation", "cs.CL · 2024"],
              ].map(([title, detail], index) => (
                <div
                  key={title}
                  className="rounded-xl border border-zinc-800/70 bg-zinc-950/45 p-3.5"
                >
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <span className="font-mono text-[9px] text-zinc-600">
                      0{index + 1} / arXiv
                    </span>
                    <Bookmark size={12} className="text-zinc-700" />
                  </div>
                  <h2 className="text-xs font-medium leading-5 text-zinc-200">{title}</h2>
                  <p className="mt-2 font-mono text-[9px] text-zinc-600">{detail}</p>
                </div>
              ))}
            </div>
            <div className="mt-4 flex items-center gap-2 rounded-xl border border-indigo-300/10 bg-indigo-300/[0.04] px-3.5 py-3 text-[10px] text-indigo-100/70">
              <Sparkles size={13} /> Evidence-linked insights, not just another paper list.
            </div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-[1240px] px-5 pb-20 sm:px-8 lg:pb-28">
        <div className="mb-7 flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className="mb-2 font-mono text-[9px] uppercase tracking-[0.16em] text-zinc-600">
              A research workflow that stays grounded
            </div>
            <h2 className="text-xl font-medium tracking-tight text-zinc-100 sm:text-2xl">
              From broad discovery to paper-level evidence.
            </h2>
          </div>
          <Link href="/discover" className="text-xs text-zinc-500 transition hover:text-white">
            Explore workspace <ArrowRight size={13} className="ml-1 inline" />
          </Link>
        </div>
        <div className="grid gap-3 md:grid-cols-3">
          {capabilities.map(({ icon: Icon, title, description, accent }) => (
            <Link
              key={title}
              href={title === "Project-to-Paper Match" ? "/match" : "/discover"}
              className="surface-card group rounded-xl p-5 transition hover:-translate-y-0.5 hover:border-zinc-700/80 hover:bg-zinc-900/70"
            >
              <div className={`mb-5 flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-950/60 ${accent}`}>
                <Icon size={16} />
              </div>
              <h3 className="text-sm font-medium text-zinc-200">{title}</h3>
              <p className="mt-2 text-xs leading-6 text-zinc-500">{description}</p>
            </Link>
          ))}
        </div>
      </section>

      <footer className="border-t border-zinc-800/70 py-6 text-center font-mono text-[9px] tracking-wide text-zinc-700">
        ARXIV PAPER CURATOR · RESEARCH, REFINED
      </footer>
    </main>
  );
}
