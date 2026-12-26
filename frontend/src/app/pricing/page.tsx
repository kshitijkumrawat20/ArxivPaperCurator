"use client";

import { SignInButton } from "@clerk/nextjs";
import { Check, Loader2, RefreshCw, Sparkles, Wallet } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { trackEvent } from "@/lib/analytics";
import { buyCreditPack, getCreditHistory, getCreditPacks, type CreditActivity, type CreditPack } from "@/lib/api";
import { BRAND_NAME } from "@/lib/brand";

const DEFAULT_PACKS: CreditPack[] = [
  { pack_id: "starter", name: "Starter Pack", credits: 150, amount_cents: 900, currency: "USD" },
  { pack_id: "researcher", name: "Researcher Pack", credits: 400, amount_cents: 1900, currency: "USD" },
];

const PACK_NOTES: Record<CreditPack["pack_id"], string> = {
  starter: "Great for literature reviews and focused project sprints",
  researcher: "Built for thesis research, deep dives, and heavy analysis",
};

const ACTIVITY_LABELS: Record<string, string> = {
  signup_grant: "Starter signup credits",
  purchase: "Credit pack purchase",
  usage_debit: "Research AI query",
  refund: "Refund",
  adjustment: "Balance adjustment",
};

function formatPackLabel(row: CreditActivity): string {
  if (row.type === "purchase") {
    if (row.pack_id === "starter") return "Starter Pack purchase";
    if (row.pack_id === "researcher") return "Researcher Pack purchase";
  }
  return ACTIVITY_LABELS[row.type] ?? row.type;
}

function formatEffectiveRate(amountCents: number, credits: number): string {
  const rate = amountCents / 100 / credits;
  return `$${Number(rate.toFixed(4))} / credit`;
}

export default function PricingPage() {
  const { user, loading: authLoading } = useAuth();
  const userId = user?.id;
  const [packs, setPacks] = useState<CreditPack[]>(DEFAULT_PACKS);
  const [balance, setBalance] = useState<number | null>(null);
  const [history, setHistory] = useState<CreditActivity[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"" | CreditPack["pack_id"]>("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    if (authLoading) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    const params = new URLSearchParams(window.location.search);
    const returned = params.get("checkout") === "success";
    const status = params.get("status")?.toLowerCase();
    const storageKey = userId ? `curator:checkout:${userId}` : "";
    const expected = storageKey ? sessionStorage.getItem(storageKey) : null;
    const deadline = Date.now() + 15000;

    setError("");
    if (returned && (status === "failed" || status === "cancelled")) {
      if (storageKey) sessionStorage.removeItem(storageKey);
      window.history.replaceState(null, "", "/pricing");
      setNotice("Payment was not completed. No credits were charged.");
      setPolling(false);
    } else if (returned && !userId) {
      setNotice("Sign in with the account used at checkout to verify your updated balance.");
      setPolling(false);
    } else if (returned) {
      setNotice("Confirming your payment with Dodo Payments…");
      setPolling(true);
    } else {
      setNotice("");
      setPolling(false);
    }

    if (!userId) {
      setBalance(null);
      setHistory([]);
      setHistoryLoading(false);
    } else {
      setHistoryLoading(true);
    }

    let initialBalance: number | null = null;

    async function load() {
      try {
        const [catalog, activity] = await Promise.all([
          getCreditPacks(controller.signal),
          userId ? getCreditHistory(controller.signal) : Promise.resolve([]),
        ]);
        if (controller.signal.aborted) return;

        if (catalog.packs.length) setPacks(catalog.packs);
        setBalance(catalog.balance);
        setHistory(activity);
        setHistoryLoading(false);

        if (initialBalance === null) initialBalance = catalog.balance;

        if (!returned || !userId || status === "failed" || status === "cancelled") return;

        const confirmedBySession = Boolean(
          expected && activity.some((row) => row.type === "purchase" && row.session_id === expected),
        );
        const confirmedByBalance = Boolean(
          !expected &&
            catalog.balance !== null &&
            initialBalance !== null &&
            catalog.balance > initialBalance,
        );

        if (confirmedBySession || confirmedByBalance) {
          setNotice("Payment confirmed. Your research credits are ready to use.");
          setPolling(false);
          if (storageKey) sessionStorage.removeItem(storageKey);
          window.history.replaceState(null, "", "/pricing");
          window.dispatchEvent(new Event("curator:workspace-refresh"));
        } else if (Date.now() + 1500 <= deadline) {
          timer = setTimeout(() => void load(), 1500);
        } else {
          setPolling(false);
          setNotice(
            "Payment confirmation is still processing. Check your recent credit activity or refresh in a moment.",
          );
          window.dispatchEvent(new Event("curator:workspace-refresh"));
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setHistoryLoading(false);
          setPolling(false);
          setError(err instanceof Error ? err.message : "Could not load credit packs.");
        }
      }
    }

    void load();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [userId, authLoading, refresh]);

  async function checkout(id: CreditPack["pack_id"]) {
    if (busy || !userId) return;
    trackEvent("checkout_started", { pack_id: id });
    setBusy(id);
    setError("");
    try {
      const session = await buyCreditPack(id);
      sessionStorage.setItem(`curator:checkout:${userId}`, session.session_id);
      window.location.assign(session.checkout_url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open checkout.");
      setBusy("");
    }
  }

  return (
    <section className="studio-page max-w-5xl">
      <header className="max-w-2xl">
        <p className="studio-kicker flex items-center gap-2">
          <Wallet size={14} /> One-time credit packs
        </p>
        <h1 className="studio-title">{BRAND_NAME} credits</h1>
        <p className="studio-description">
          Pay as you go across {BRAND_NAME}&apos;s grounded RAG Copilot, Ask Paper, and Deep Dive briefs. Buy a pack once and use your credits at your own pace — credits never expire.
        </p>
        {user && balance !== null && (
          <div className="mt-5 inline-flex items-center gap-2 rounded-full border border-zinc-800 bg-zinc-900 px-3.5 py-1.5 font-mono text-xs text-cyan-300">
            <Sparkles size={13} />
            <span>Current balance: {balance} credits</span>
          </div>
        )}
      </header>

      {(notice || error) && (
        <div className="studio-panel mt-6 flex flex-wrap items-center justify-between gap-4 p-4" role="status">
          <div className="flex items-center gap-2.5 text-sm">
            {polling && <Loader2 size={16} className="animate-spin text-cyan-300" />}
            <div>
              {notice && <p className="text-zinc-100">{notice}</p>}
              {error && <p className="text-rose-300">{error}</p>}
            </div>
          </div>
          {!polling && (
            <button
              type="button"
              className="studio-button secondary text-xs"
              onClick={() => setRefresh((n) => n + 1)}
            >
              <RefreshCw size={14} /> Refresh balance
            </button>
          )}
        </div>
      )}

      <div className="my-8 grid gap-4 md:grid-cols-3">
        <article className="studio-panel flex flex-col items-start p-6">
          <h2 className="text-lg font-medium text-zinc-100">Free</h2>
          <p className="my-4 text-4xl font-semibold text-zinc-100">
            $0 <small className="text-sm font-normal text-zinc-400">on signup</small>
          </p>
          <p className="mb-3 text-sm text-zinc-300">10 starter credits</p>
          <p className="mb-6 text-xs leading-relaxed text-zinc-400">
            Try {BRAND_NAME} Copilot, Ask this paper, and Deep Dive briefs as soon as you sign in.
          </p>
          {!user && !authLoading ? (
            <SignInButton mode="modal" fallbackRedirectUrl="/pricing">
              <button type="button" className="studio-button secondary mt-auto w-full">
                Get started
              </button>
            </SignInButton>
          ) : (
            <span className="mt-auto inline-flex items-center gap-1.5 font-mono text-xs text-zinc-400">
              <Check size={14} className="text-emerald-300" /> Included with account
            </span>
          )}
        </article>

        {packs.map((pack) => {
          const featured = pack.pack_id === "researcher";
          return (
            <article
              key={pack.pack_id}
              className={`studio-panel flex flex-col items-start p-6 ${
                featured ? "ring-1 ring-cyan-400/50" : ""
              }`}
            >
              <div className="flex w-full items-center justify-between gap-2">
                <h2 className="text-lg font-medium text-zinc-100">{pack.name}</h2>
                {featured && (
                  <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 font-mono text-[11px] text-cyan-300">
                    Best value
                  </span>
                )}
              </div>
              <p className="my-4 text-4xl font-semibold text-zinc-100">
                ${pack.amount_cents / 100}
                <small className="ml-2 text-sm font-normal text-zinc-400">USD once</small>
              </p>
              <p className="mb-1 text-sm text-zinc-300">{pack.credits} research credits</p>
              <p className="mb-3 font-mono text-xs text-cyan-300">
                {formatEffectiveRate(pack.amount_cents, pack.credits)}
              </p>
              <p className="mb-6 text-xs leading-relaxed text-zinc-400">
                {PACK_NOTES[pack.pack_id]}
              </p>
              {user ? (
                <button
                  type="button"
                  className={`studio-button mt-auto w-full ${featured ? "" : "secondary"}`}
                  disabled={Boolean(busy)}
                  onClick={() => void checkout(pack.pack_id)}
                >
                  {busy === pack.pack_id ? (
                    <>
                      <Loader2 size={15} className="animate-spin" /> Opening checkout…
                    </>
                  ) : (
                    "Buy credits"
                  )}
                </button>
              ) : (
                <SignInButton mode="modal" fallbackRedirectUrl="/pricing">
                  <button type="button" className={`studio-button mt-auto w-full ${featured ? "" : "secondary"}`}>
                    Buy credits
                  </button>
                </SignInButton>
              )}
            </article>
          );
        })}
      </div>

      <section className="studio-panel p-6">
        <h2 className="font-serif text-2xl text-zinc-100">How credits work</h2>
        <div className="mt-4 grid gap-4 text-sm sm:grid-cols-2">
          <div>
            <p className="font-mono text-xs uppercase tracking-wider text-cyan-300">Uses 1 credit per run</p>
            <ul className="mt-2 space-y-1.5 text-zinc-400">
              <li>• Research Copilot (Stream &amp; Agentic answers)</li>
              <li>• Ask this paper (paper-scoped Q&amp;A)</li>
              <li>• Deep Dive (structured paper brief)</li>
            </ul>
          </div>
          <div>
            <p className="font-mono text-xs uppercase tracking-wider text-emerald-300">Always free</p>
            <ul className="mt-2 space-y-1.5 text-zinc-400">
              <li>• Discover feed &amp; Research Radar</li>
              <li>• Paper Reader, Prepare Paper &amp; Quick Search</li>
              <li>• Leaderboards &amp; Project Matcher</li>
            </ul>
          </div>
        </div>
        <p className="mt-4 text-xs text-zinc-400">
          Credits are only deducted when an answer succeeds and never expire. Payments and invoicing are processed by{" "}
          <strong className="font-medium text-zinc-300">Dodo Payments</strong>. Review our{" "}
          <Link href="/refund-policy" className="text-cyan-300 hover:underline">Refund Policy</Link>,{" "}
          <Link href="/terms" className="text-cyan-300 hover:underline">Terms</Link>, and{" "}
          <Link href="/contact" className="text-cyan-300 hover:underline">Contact</Link> pages for support.
        </p>
      </section>

      {user && (
        <section className="mt-10">
          <div className="mb-3 flex items-center justify-between gap-4">
            <h2 className="font-serif text-2xl text-zinc-100">Recent credit activity</h2>
            <button
              type="button"
              className="text-xs text-zinc-400 hover:text-cyan-300"
              onClick={() => setRefresh((n) => n + 1)}
            >
              Refresh
            </button>
          </div>
          {historyLoading && history.length === 0 ? (
            <p className="text-sm text-zinc-400">Loading credit activity…</p>
          ) : history.length === 0 ? (
            <p className="studio-panel p-4 text-sm text-zinc-400">No credit activity yet.</p>
          ) : (
            <div className="studio-panel divide-y divide-zinc-800 px-5">
              {history.map((row) => (
                <div className="flex justify-between gap-4 py-3.5" key={row.id}>
                  <div>
                    <p className="text-sm text-zinc-100">{formatPackLabel(row)}</p>
                    <small className="block text-xs text-zinc-400">
                      {new Date(row.created_at).toLocaleString()}
                    </small>
                  </div>
                  <div className="text-right font-mono tabular-nums">
                    <span className={row.delta > 0 ? "text-emerald-300" : "text-zinc-200"}>
                      {row.delta > 0 ? "+" : ""}
                      {row.delta}
                    </span>
                    <small className="block text-xs text-zinc-400">
                      {row.balance_after} remaining
                    </small>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </section>
  );
}
