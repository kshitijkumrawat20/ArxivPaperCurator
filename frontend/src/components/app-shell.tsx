"use client";

import {
  Activity,
  ArrowUpRight,
  Command,
  Compass,
  FlaskConical,
  Menu,
  MessageSquareText,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getHealth, type HealthResponse } from "@/lib/api";

const navigation = [
  { href: "/", label: "Discover & Radar", icon: Compass },
  { href: "/match", label: "Project Matcher", icon: FlaskConical },
  { href: "/copilot", label: "Research Copilot", icon: MessageSquareText },
];

export function AppShell({ children }: Readonly<{ children: React.ReactNode }>) {
  const pathname = usePathname();
  const router = useRouter();
  const isPaperWorkspace = pathname.startsWith("/papers/");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [searchValue, setSearchValue] = useState("");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const refreshHealth = useCallback(async (signal?: AbortSignal) => {
    try {
      const result = await getHealth(signal);
      setHealth(result);
      setHealthError(null);
    } catch (error) {
      if (signal?.aborted) return;
      setHealthError(
        error instanceof ApiError ? error.message : "Backend is unreachable",
      );
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refreshHealth(controller.signal);
    const interval = window.setInterval(() => {
      void refreshHealth(controller.signal);
    }, 30_000);
    return () => {
      controller.abort();
      window.clearInterval(interval);
    };
  }, [refreshHealth]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
      if (event.key === "Escape") setPaletteOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function submitQuickSearch(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = searchValue.trim();
    if (!query) return;
    setPaletteOpen(false);
    setSearchValue("");
    router.push(`/?q=${encodeURIComponent(query)}`);
  }

  const backendReady = health?.status === "ok";
  const backendLabel = healthError
    ? "Offline"
    : health?.status === "degraded"
      ? "Degraded"
      : health
        ? "Operational"
        : "Connecting";

  return (
    <div className="min-h-screen">
        <aside
          className={`fixed inset-y-0 left-0 z-30 flex w-[248px] flex-col border-r border-zinc-800/80 bg-[#0c0c0e]/95 px-4 py-5 backdrop-blur-xl transition-transform lg:translate-x-0 ${
            mobileNavOpen ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          <Link
            href="/"
            className="focus-ring mb-9 flex items-center gap-3 rounded-xl px-2 py-1.5"
            onClick={() => setMobileNavOpen(false)}
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-indigo-400/20 bg-indigo-400/10 text-indigo-300">
              <Sparkles size={18} />
            </div>
            <div>
              <div className="text-[13px] font-semibold tracking-wide text-zinc-100">
                ARXIV CURATOR
              </div>
              <div className="mt-0.5 font-mono text-[10px] tracking-wider text-zinc-500">
                RESEARCH, REFINED
              </div>
            </div>
          </Link>

          <div className="mb-3 px-3 font-mono text-[10px] font-medium uppercase tracking-[0.18em] text-zinc-600">
            Workspace
          </div>
          <nav className="space-y-1">
            {navigation.map(({ href, label, icon: Icon }) => {
              const active =
                pathname === href ||
                (href !== "/" && pathname.startsWith(href));
              return (
                <Link
                  key={href}
                  href={href}
                  onClick={() => setMobileNavOpen(false)}
                  className={`focus-ring group flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] transition ${
                    active
                      ? "bg-zinc-800/70 text-zinc-50 shadow-inner shadow-white/[0.025]"
                      : "text-zinc-500 hover:bg-zinc-900 hover:text-zinc-200"
                  }`}
                >
                  <Icon
                    size={16}
                    className={
                      active
                        ? "text-indigo-300"
                        : "text-zinc-600 group-hover:text-zinc-300"
                    }
                  />
                  {label}
                  {active && <ArrowUpRight size={13} className="ml-auto text-zinc-600" />}
                </Link>
              );
            })}
          </nav>

          <div className="mt-auto">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="focus-ring flex w-full items-center gap-2 rounded-lg border border-zinc-800/80 bg-zinc-900/60 px-3 py-2.5 text-left text-xs text-zinc-500 hover:border-zinc-700 hover:text-zinc-300"
            >
              <Search size={14} />
              <span>Quick search</span>
              <kbd className="ml-auto flex items-center gap-0.5 rounded border border-zinc-700/70 px-1.5 py-0.5 font-mono text-[10px] text-zinc-500">
                <Command size={10} /> K
              </kbd>
            </button>
            <div className="mt-5 flex items-center gap-2 border-t border-zinc-800/70 px-2 pt-4">
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-indigo-400/25 to-emerald-400/20 text-xs font-medium text-indigo-100">
                AC
              </div>
              <div className="min-w-0">
                <div className="text-xs font-medium text-zinc-300">Research workspace</div>
                <div className="mt-0.5 truncate font-mono text-[10px] text-zinc-600">
                  LOCAL INSTANCE
                </div>
              </div>
            </div>
          </div>
        </aside>

        {mobileNavOpen && (
          <button
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileNavOpen(false)}
            className="fixed inset-0 z-20 bg-black/60 lg:hidden"
          />
        )}

        <div className="min-h-screen lg:pl-[248px]">
          <header className="sticky top-0 z-20 flex h-[62px] items-center justify-between border-b border-zinc-800/70 bg-[#09090b]/80 px-5 backdrop-blur-xl sm:px-8">
            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-label="Open navigation"
                onClick={() => setMobileNavOpen(true)}
                className="focus-ring rounded-md p-1.5 text-zinc-500 hover:text-zinc-100 lg:hidden"
              >
                <Menu size={18} />
              </button>
              <div className="font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-500">
                {navigation.find((item) => item.href === pathname)?.label ??
                  "Research workspace"}
              </div>
            </div>
            <div className="flex items-center gap-4">
              <button
                type="button"
                onClick={() => void refreshHealth()}
                title={healthError ?? `Backend ${backendLabel.toLowerCase()}`}
                className="focus-ring flex items-center gap-2 rounded-full border border-zinc-800/70 bg-zinc-900/60 px-2.5 py-1.5 text-[11px] text-zinc-400 transition hover:border-zinc-700"
              >
                <span className="relative flex h-2 w-2">
                  {health && backendReady && (
                    <span className="pulse-soft absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60" />
                  )}
                  <span
                    className={`relative inline-flex h-2 w-2 rounded-full ${
                      healthError
                        ? "bg-rose-400"
                        : health?.status === "degraded"
                          ? "bg-amber-400"
                          : health
                            ? "bg-emerald-400"
                            : "bg-zinc-500"
                    }`}
                  />
                </span>
                <Activity size={13} />
                <span className="hidden sm:inline">API {backendLabel}</span>
              </button>
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                aria-label="Open quick search"
                className="focus-ring rounded-lg p-2 text-zinc-500 hover:bg-zinc-800/70 hover:text-zinc-200"
              >
                <Search size={16} />
              </button>
            </div>
          </header>
          <main
            className={
              isPaperWorkspace
                ? "h-[calc(100vh-62px)] min-h-0 overflow-y-auto p-0 lg:overflow-hidden"
                : "mx-auto min-h-[calc(100vh-62px)] max-w-[1440px] px-5 py-8 sm:px-8 lg:px-10"
            }
          >
            {children}
          </main>
        </div>

        {paletteOpen && (
          <div
            className="fixed inset-0 z-50 flex items-start justify-center bg-black/65 px-4 pt-[17vh] backdrop-blur-sm"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) setPaletteOpen(false);
            }}
          >
            <form
              onSubmit={submitQuickSearch}
              className="surface-card w-full max-w-[600px] overflow-hidden rounded-2xl shadow-2xl shadow-black/60"
            >
              <div className="flex items-center gap-3 px-5">
                <Search size={19} className="shrink-0 text-indigo-300" />
                <input
                  autoFocus
                  value={searchValue}
                  onChange={(event) => setSearchValue(event.target.value)}
                  placeholder="Search papers, ideas, methods..."
                  aria-label="Quick search"
                  className="h-[66px] min-w-0 flex-1 bg-transparent text-sm text-zinc-100 outline-none placeholder:text-zinc-600"
                />
                <button
                  type="button"
                  aria-label="Close quick search"
                  onClick={() => setPaletteOpen(false)}
                  className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-800 hover:text-zinc-100"
                >
                  <X size={15} />
                </button>
              </div>
              <div className="flex items-center justify-between border-t border-zinc-800/80 bg-zinc-950/50 px-5 py-3 text-[11px] text-zinc-600">
                <span>Searches metadata and opens Discover</span>
                <span className="font-mono">ENTER ↵</span>
              </div>
            </form>
          </div>
        )}
    </div>
  );
}
