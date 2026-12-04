"use client";

import {
  Activity,
  ArrowDown,
  ArrowUpRight,
  ArrowUp,
  Bookmark,
  Command,
  CornerDownLeft,
  Compass,
  FlaskConical,
  LogIn,
  LogOut,
  Menu,
  MessageSquareText,
  Search,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  getHealth,
  searchPapers,
  type HealthResponse,
  type SearchHit,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";

const navigation = [
  { href: "/discover", label: "Discover & Radar", icon: Compass },
  { href: "/match", label: "Project Matcher", icon: FlaskConical },
  { href: "/copilot", label: "Research Copilot", icon: MessageSquareText },
  { href: "/saved", label: "Saved Papers", icon: Bookmark },
];

type PaletteItem = {
  kind: "route" | "paper";
  label: string;
  detail: string;
  href: string;
};

const arxivIdPattern = /^\d{4}\.\d{4,5}(?:v\d+)?$/i;

export function AppShell({ children }: Readonly<{ children: React.ReactNode }>) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, profile, loading: authLoading, signOut } = useAuth();
  const isPaperWorkspace = pathname.startsWith("/papers/");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [searchValue, setSearchValue] = useState("");
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [activePaletteIndex, setActivePaletteIndex] = useState(0);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [authActionError, setAuthActionError] = useState<string | null>(null);
  const paletteInputRef = useRef<HTMLInputElement | null>(null);

  const paletteItems = useMemo<PaletteItem[]>(() => {
    const value = searchValue.trim();
    const normalized = value.toLowerCase();
    const routes = navigation
      .filter(
        (item) =>
          !normalized ||
          item.label.toLowerCase().includes(normalized) ||
          item.href.includes(normalized),
      )
      .map((item) => ({
        kind: "route" as const,
        label: item.label,
        detail: `Go to ${item.label}`,
        href: item.href,
      }));
    const directPaper: PaletteItem[] = arxivIdPattern.test(value)
      ? [
          {
            kind: "paper",
            label: `Open Paper Workbench → ${value}`,
            detail: "Jump directly to this arXiv paper",
            href: `/papers/${encodeURIComponent(value)}`,
          },
        ]
      : [];
    const seenPaperIds = new Set<string>();
    const papers = searchHits.flatMap((hit) => {
      if (seenPaperIds.has(hit.arxiv_id)) return [];
      seenPaperIds.add(hit.arxiv_id);
      return [
        {
          kind: "paper" as const,
          label: hit.title,
          detail: `arXiv:${hit.arxiv_id}${hit.section_name ? ` · ${hit.section_name}` : ""}`,
          href: `/papers/${encodeURIComponent(hit.arxiv_id)}`,
        },
      ];
    });
    return [...directPaper, ...routes, ...papers];
  }, [searchHits, searchValue]);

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
    if (!paletteOpen) return;
    const query = searchValue.trim();
    if (query.length < 2 || arxivIdPattern.test(query)) {
      setSearchHits([]);
      setSearchLoading(false);
      setSearchError(null);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearchLoading(true);
      setSearchError(null);
      try {
        const response = await searchPapers(
          { query, size: 5, from: 0, use_hybrid: true },
          controller.signal,
        );
        setSearchHits(response.hits);
      } catch (error) {
        if (controller.signal.aborted) return;
        setSearchHits([]);
        setSearchError(
          error instanceof ApiError
            ? error.message
            : "Corpus search is temporarily unavailable.",
        );
      } finally {
        if (!controller.signal.aborted) setSearchLoading(false);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [paletteOpen, searchValue]);

  useEffect(() => {
    setActivePaletteIndex(0);
  }, [paletteItems.length, searchValue]);

  useEffect(() => {
    if (paletteOpen) paletteInputRef.current?.focus();
  }, [paletteOpen]);

  useEffect(() => {
    if (paletteOpen) {
      document
        .getElementById(`command-option-${activePaletteIndex}`)
        ?.scrollIntoView({ block: "nearest" });
    }
  }, [activePaletteIndex, paletteOpen, paletteItems.length]);

  function closePalette() {
    setPaletteOpen(false);
    setSearchValue("");
    setSearchHits([]);
    setSearchError(null);
  }

  function activatePaletteItem(item: PaletteItem) {
    closePalette();
    router.push(item.href);
  }

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
        return;
      }
      if (!paletteOpen) return;
      if (event.key === "Escape") {
        event.preventDefault();
        closePalette();
      } else if (event.key === "ArrowDown" && paletteItems.length) {
        event.preventDefault();
        setActivePaletteIndex((index) => (index + 1) % paletteItems.length);
      } else if (event.key === "ArrowUp" && paletteItems.length) {
        event.preventDefault();
        setActivePaletteIndex(
          (index) => (index - 1 + paletteItems.length) % paletteItems.length,
        );
      } else if (event.key === "Enter" && paletteItems[activePaletteIndex]) {
        event.preventDefault();
        activatePaletteItem(paletteItems[activePaletteIndex]);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activePaletteIndex, paletteItems, paletteOpen]);

  const backendReady = health?.status === "ok";
  const backendLabel = healthError
    ? "Offline"
    : health?.status === "degraded"
      ? "Degraded"
      : health
        ? "Operational"
        : "Connecting";

  if (pathname === "/" || pathname === "/login") return <>{children}</>;

  return (
    <div className="min-h-screen">
        <aside
          className={`fixed inset-y-0 left-0 z-30 flex w-[248px] flex-col border-r border-zinc-800/80 bg-[#0c0c0e]/95 px-4 py-5 backdrop-blur-xl transition-transform lg:translate-x-0 ${
            mobileNavOpen ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          <Link
            href={user ? "/discover" : "/"}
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
                {user?.email?.slice(0, 1).toUpperCase() ?? "A"}
              </div>
              <div className="min-w-0">
                <div className="truncate text-xs font-medium text-zinc-300">
                  {user?.email ?? "Research workspace"}
                </div>
                <div className="mt-0.5 truncate font-mono text-[10px] text-zinc-600">
                  {user ? "SIGNED IN" : "PUBLIC WORKSPACE"}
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
                className="focus-ring hidden min-w-0 items-center gap-2 rounded-lg border border-zinc-800/70 bg-zinc-900/50 px-3 py-2 text-left text-[11px] text-zinc-500 transition hover:border-zinc-700 hover:text-zinc-300 sm:flex sm:w-[min(34vw,280px)]"
              >
                <Search size={14} />
                <span className="flex-1 truncate">Search papers or jump to...</span>
                <kbd className="rounded border border-zinc-700/70 px-1.5 py-0.5 font-mono text-[9px] text-zinc-500">
                  <Command size={9} className="inline" /> K
                </kbd>
              </button>
              {user ? (
                <div className="relative flex items-center gap-2">
                  <span className="hidden rounded-full border border-emerald-400/15 bg-emerald-400/[0.05] px-2.5 py-1.5 font-mono text-[10px] text-emerald-200/80 sm:inline">
                    {profile?.daily_credits_remaining ?? (authLoading ? "…" : "—")}/10 credits
                  </span>
                  <button
                    type="button"
                    aria-label="Open account menu"
                    aria-expanded={userMenuOpen}
                    onClick={() => setUserMenuOpen((open) => !open)}
                    className="focus-ring flex h-8 w-8 items-center justify-center rounded-full border border-zinc-700 bg-zinc-800 text-zinc-200 transition hover:border-indigo-300/40"
                  >
                    <UserRound size={15} />
                  </button>
                  {userMenuOpen && (
                    <div className="absolute right-0 top-11 z-40 w-56 rounded-xl border border-zinc-700/80 bg-[#111113] p-2 shadow-2xl shadow-black/60">
                      <div className="truncate px-2 py-2 text-[11px] text-zinc-400">
                        {user.email ?? "Signed in"}
                      </div>
                      <div className="mx-2 border-t border-zinc-800/80" />
                      {authActionError && (
                        <div role="alert" className="px-2 py-2 text-[10px] text-rose-300">
                          {authActionError}
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          void signOut().then(
                            () => setUserMenuOpen(false),
                            (error: unknown) =>
                              setAuthActionError(
                                error instanceof Error ? error.message : "Could not sign out.",
                              ),
                          )
                        }
                        className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-xs text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
                      >
                        <LogOut size={14} /> Sign out
                      </button>
                    </div>
                  )}
                </div>
              ) : (
                <Link
                  href="/login"
                  className="focus-ring inline-flex items-center gap-1.5 rounded-lg border border-zinc-700/80 px-3 py-2 text-[11px] text-zinc-300 transition hover:border-indigo-300/30 hover:text-white"
                >
                  <LogIn size={13} /> Sign in
                </Link>
              )}
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                aria-label="Open quick search"
                className="focus-ring rounded-lg p-2 text-zinc-500 hover:bg-zinc-800/70 hover:text-zinc-200 sm:hidden"
              >
                <Search size={16} />
              </button>
            </div>
          </header>
          <main
            className={
              isPaperWorkspace
                ? "h-[calc(100vh-62px)] min-h-0 overflow-y-auto p-0 xl:overflow-hidden"
                : "mx-auto min-h-[calc(100vh-62px)] max-w-[1440px] px-5 py-8 sm:px-8 lg:px-10"
            }
          >
            {children}
          </main>
        </div>

        {paletteOpen && (
          <div
            className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/70 px-3 pb-8 pt-[10vh] backdrop-blur-md sm:px-5 sm:pt-[14vh]"
            role="presentation"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) closePalette();
            }}
          >
            <section
              role="dialog"
              aria-modal="true"
              aria-label="Command palette"
              className="surface-card w-full max-w-[640px] overflow-hidden rounded-2xl border-zinc-700/70 shadow-2xl shadow-black/70"
            >
              <div className="flex items-center gap-3 border-b border-zinc-800/80 px-4 sm:px-5">
                <Search size={19} className="shrink-0 text-indigo-300" />
                <input
                  ref={paletteInputRef}
                  value={searchValue}
                  onChange={(event) => setSearchValue(event.target.value)}
                  placeholder="Search papers, jump to a route or paste an arXiv ID..."
                  aria-label="Quick search"
                  aria-controls="command-palette-options"
                  className="h-[62px] min-w-0 flex-1 bg-transparent text-sm text-zinc-100 outline-none placeholder:text-zinc-600 sm:h-[68px]"
                />
                <button
                  type="button"
                  aria-label="Close quick search"
                  onClick={closePalette}
                  className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-800 hover:text-zinc-100"
                >
                  <X size={15} />
                </button>
              </div>
              <div
                id="command-palette-options"
                role="listbox"
                aria-label="Navigation and paper results"
                className="max-h-[min(56vh,480px)] overflow-y-auto p-2"
              >
                {!searchValue.trim() && (
                  <div className="px-3 pb-2 pt-1 font-mono text-[9px] uppercase tracking-[0.14em] text-zinc-600">
                    Quick navigation
                  </div>
                )}
                {paletteItems.map((item, index) => (
                  <button
                    key={`${item.href}-${item.label}`}
                    id={`command-option-${index}`}
                    type="button"
                    role="option"
                    aria-selected={activePaletteIndex === index}
                    onMouseEnter={() => setActivePaletteIndex(index)}
                    onClick={() => activatePaletteItem(item)}
                    className={`focus-ring flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left transition ${
                      activePaletteIndex === index
                        ? "bg-indigo-400/[0.09] text-zinc-100"
                        : "text-zinc-300 hover:bg-zinc-900/80"
                    }`}
                  >
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-950/70 text-indigo-200/80">
                      {item.kind === "route" ? (
                        <ArrowUpRight size={14} />
                      ) : (
                        <Search size={14} />
                      )}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-xs font-medium">
                        {item.label}
                      </span>
                      <span className="mt-1 block truncate font-mono text-[9px] text-zinc-600">
                        {item.detail}
                      </span>
                    </span>
                    {activePaletteIndex === index && (
                      <CornerDownLeft size={13} className="shrink-0 text-indigo-200/70" />
                    )}
                  </button>
                ))}
                {searchLoading && (
                  <div className="flex items-center gap-2 px-3 py-4 text-[11px] text-zinc-500">
                    <span className="h-3 w-3 animate-spin rounded-full border border-indigo-300/30 border-t-indigo-300" />
                    Searching indexed papers...
                  </div>
                )}
                {searchError && (
                  <p role="status" className="px-3 py-3 text-[11px] text-rose-200/80">
                    {searchError}
                  </p>
                )}
                {searchValue.trim().length >= 2 &&
                  !searchLoading &&
                  !searchError &&
                  paletteItems.length === 0 && (
                    <p className="px-3 py-5 text-center text-xs text-zinc-600">
                      No matching routes or indexed papers.
                    </p>
                  )}
                {searchValue.trim().length < 2 && searchValue.trim() && (
                  <p className="px-3 py-4 text-[10px] text-zinc-600">
                    Type at least 2 characters to search the indexed corpus.
                  </p>
                )}
              </div>
              <div className="flex items-center justify-between gap-3 border-t border-zinc-800/80 bg-zinc-950/50 px-4 py-3 text-[10px] text-zinc-600 sm:px-5">
                <span className="hidden items-center gap-3 sm:flex">
                  <span><ArrowUp size={11} /> <ArrowDown size={11} /> Navigate</span>
                  <span>Esc Close</span>
                </span>
                <span className="ml-auto flex items-center gap-1">
                  <CornerDownLeft size={11} /> Open selection
                </span>
              </div>
            </section>
          </div>
        )}
    </div>
  );
}
