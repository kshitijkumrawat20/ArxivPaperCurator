"use client";

import {
  Activity,
  ArrowDown,
  ArrowUpRight,
  ArrowUp,
  Bookmark,
  FileText,
  House,
  CornerDownLeft,
  Compass,
  FlaskConical,
  Menu,
  MessageSquareText,
  Search,
  Trophy,
  Wallet,
  X,
} from "lucide-react";
import { CuratorMark } from "@/components/brand-icons";
import { SignInButton, SignUpButton, UserButton } from "@clerk/nextjs";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  getHealth,
  discover,
  type HealthResponse,
  type MetadataPaper,
} from "@/lib/api";
import { ARXIV_DISCLAIMER, BRAND_NAME, BRAND_TAGLINE, SUPPORT_EMAIL } from "@/lib/brand";
import { useAuth } from "@/components/auth-provider";

const navigation = [
  { href: "/", label: "Home", detail: "Latest papers and research highlights", icon: House },
  { href: "/discover", label: "Discover", detail: "Search the catalog or run Research Radar", icon: Compass },
  { href: "/copilot", label: "Copilot", detail: "Ask questions across papers", icon: MessageSquareText },
  { href: "/tasks", label: "Leaderboards", detail: "Compare tasks and benchmarks", icon: Trophy },
  { href: "/match", label: "Project Matcher", detail: "Find papers for your project", icon: FlaskConical },
  { href: "/pricing", label: "Pricing", detail: "View credit packs and activity", icon: Wallet },
  { href: "/saved", label: "Saved papers", detail: "Open your personal library", icon: Bookmark },
];

function Wordmark({
  onClick,
  size = 25,
  className = "journal-brand",
}: {
  onClick?: () => void;
  size?: number;
  className?: string;
}) {
  return (
    <Link href="/" onClick={onClick} className={className} aria-label={`${BRAND_NAME} home`}>
      <CuratorMark size={size} className="brand-mark" />
      <span className="brand-wordmark">
        AI<em>rXiv</em>
      </span>
    </Link>
  );
}

type PaletteItem = {
  kind: "route" | "paper";
  label: string;
  detail: string;
  href: string;
};

const arxivIdPattern = /^\d{4}\.\d{4,5}(?:v\d+)?$/i;
function PaletteIcon({ href }: { href: string }) {
  const Icon = navigation.find((item) => item.href === href)?.icon ?? FileText;
  return <Icon size={17} />;
}

export function AppShell({ children }: Readonly<{ children: React.ReactNode }>) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, profile, loading: authLoading } = useAuth();
  const canViewApiStatus =
    user?.primaryEmailAddress?.emailAddress.trim().toLowerCase() === "kshitijk146@gmail.com";
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [searchValue, setSearchValue] = useState("");
  const [searchHits, setSearchHits] = useState<MetadataPaper[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [activePaletteIndex, setActivePaletteIndex] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const sidebarRef = useRef<HTMLDialogElement>(null);
  const paletteRef = useRef<HTMLDialogElement>(null);
  const paletteInputRef = useRef<HTMLInputElement>(null);
  const [shortcut, setShortcut] = useState("Ctrl K");

  useEffect(() => {
    if (/Mac|iPhone|iPad/.test(navigator.platform)) setShortcut("⌘ K");
  }, []);

  useEffect(() => {
    const drawer = sidebarRef.current;
    const palette = paletteRef.current;
    if (!sidebarOpen) drawer?.close();
    if (!paletteOpen) palette?.close();
    if (sidebarOpen) drawer?.showModal();
    if (paletteOpen) {
      palette?.showModal();
      paletteInputRef.current?.focus();
    }
  }, [sidebarOpen, paletteOpen]);

  useEffect(() => {
    setSidebarOpen(false);
    closePalette();
  }, [pathname]);

  function openSearch() {
    setSidebarOpen(false);
    setPaletteOpen(true);
  }

  const paletteItems = useMemo<PaletteItem[]>(() => {
    const value = searchValue.trim();
    const normalized = value.toLowerCase();
    const routes = navigation
      .filter(
        (item) =>
          !normalized ||
          item.label.toLowerCase().includes(normalized) ||
          item.detail.toLowerCase().includes(normalized) ||
          item.href.includes(normalized),
      )
      .map((item) => ({
        kind: "route" as const,
        label: item.label,
        detail: item.detail,
        href: item.href,
      }));
    const directPaper: PaletteItem[] = arxivIdPattern.test(value)
      ? [
          {
            kind: "paper",
            label: `Open arXiv ${value}`,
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
          detail: `arXiv:${hit.arxiv_id}`,
          href: `/papers/${encodeURIComponent(hit.arxiv_id)}`,
        },
      ];
    });
    return [...directPaper, ...routes, ...papers];
  }, [searchHits, searchValue]);

  const refreshHealth = useCallback(async (signal?: AbortSignal) => {
    try {
      const result = await getHealth(signal);
      if (signal?.aborted) return;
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
    if (!canViewApiStatus) {
      setHealth(null);
      setHealthError(null);
      return;
    }
    const controller = new AbortController();
    void refreshHealth(controller.signal);
    const interval = window.setInterval(() => {
      void refreshHealth(controller.signal);
    }, 30_000);
    return () => {
      controller.abort();
      window.clearInterval(interval);
    };
  }, [canViewApiStatus, refreshHealth]);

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
    setSearchHits([]);
    setSearchLoading(true);
    setSearchError(null);
    const deadline = window.setTimeout(() => {
      controller.abort();
      setSearchError("Search timed out. Try again.");
      setSearchLoading(false);
    }, 10000);
    const timer = window.setTimeout(async () => {
      try {
        const response = await discover(
          { query, size: 5 },
          controller.signal,
        );
        if (!controller.signal.aborted) setSearchHits(response.papers);
      } catch (error) {
        if (controller.signal.aborted) return;
        setSearchHits([]);
        setSearchError(
          error instanceof ApiError
            ? error.message
            : "Corpus search is temporarily unavailable.",
        );
      } finally {
        window.clearTimeout(deadline);
        if (!controller.signal.aborted) setSearchLoading(false);
      }
    }, 250);
    return () => {
      window.clearTimeout(deadline);
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [paletteOpen, searchValue]);

  useEffect(() => {
    setActivePaletteIndex(0);
  }, [paletteItems.length, searchValue]);


  useEffect(() => {
    if (paletteOpen) {
      document
        .getElementById(`command-option-${activePaletteIndex}`)
        ?.scrollIntoView({ block: "nearest" });
    }
  }, [activePaletteIndex, paletteOpen, paletteItems.length]);

  function closePalette() {
    setPaletteOpen(false);
    setSearchLoading(false);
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
        if (paletteOpen) closePalette();
        else openSearch();
        return;
      }
      if (!paletteOpen || event.isComposing || event.target !== paletteInputRef.current) return;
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

  if (pathname === "/login") return <>{children}</>;

  return (
    <>
      <a href="#workspace-main" className="skip-to-page">Skip to content</a>
      <header className="journal-header">
        <div className="journal-bar">
          <button type="button" className="journal-menu shell-icon" aria-label="Open navigation"
            aria-expanded={sidebarOpen} aria-controls="workspace-sidebar" onClick={() => setSidebarOpen(true)}>
            <Menu size={20} />
          </button>
          <Wordmark />
          <nav aria-label="Main navigation" className="journal-nav">
            {navigation.filter(({ href }) => href !== "/saved").map(({ href, label }) => (
              <Link key={href} href={href} prefetch={href === "/match" ? false : undefined}
                aria-current={pathname === href ? "page" : undefined}>{label}</Link>
            ))}
          </nav>
          <div className="journal-actions">
            {canViewApiStatus && (
              <button type="button" onClick={() => void refreshHealth()} className="api-indicator"
                title={healthError ?? `Backend ${backendLabel.toLowerCase()}`} aria-label={`API ${backendLabel}. Refresh status`}>
                <Activity size={16} className={backendReady && !healthError ? "text-emerald-400" : "text-amber-400"} />
                <span>{backendLabel}</span>
              </button>
            )}
            <button type="button" className="quick-open" onClick={openSearch}
              aria-label="Open quick search" aria-keyshortcuts="Control+k Meta+k">
              <Search size={16} /> <span>Quick search</span><kbd>{shortcut}</kbd>
            </button>
            <Link className="shell-icon journal-saved" title="Saved papers" href="/saved" aria-label="Saved papers"
              aria-current={pathname === "/saved" ? "page" : undefined}>
              <Bookmark size={18} fill={pathname === "/saved" ? "currentColor" : "none"} />
            </Link>
            {!user && authLoading ? <span aria-label="Loading account" className="inline-block h-8 w-28" /> : user ? (
              <>
                <Link href="/pricing" className="credit-count">{profile?.daily_credits_remaining ?? (authLoading ? "…" : "—")} credits</Link>
                <UserButton />
              </>
            ) : (
              <>
                <SignInButton mode="modal" fallbackRedirectUrl="/discover">
                  <button type="button" className="shell-login">Sign in</button>
                </SignInButton>
                <SignUpButton mode="modal" fallbackRedirectUrl="/discover">
                  <button type="button" className="studio-button shell-register">Sign up</button>
                </SignUpButton>
              </>
            )}
          </div>
        </div>
      </header>
      <main id="workspace-main" tabIndex={-1}>{children}</main>
      <footer className="journal-footer">
        <div className="journal-footer-inner">
          <div className="journal-footer-brand">
            <Wordmark size={21} className="journal-footer-name" />
            <p className="journal-footer-tagline">{BRAND_TAGLINE}</p>
            <p className="journal-footer-disclaimer">{ARXIV_DISCLAIMER}</p>
          </div>
          <nav aria-label="Footer links" className="journal-footer-links">
            <Link href="/pricing">Pricing</Link>
            <Link href="/terms">Terms</Link>
            <Link href="/privacy">Privacy</Link>
            <Link href="/refund-policy">Refund Policy</Link>
            <Link href="/contact">Contact</Link>
            <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>
          </nav>
        </div>
      </footer>
      <dialog ref={sidebarRef} id="workspace-sidebar" aria-label="Workspace navigation"
        onClick={event => { if (event.target === event.currentTarget) setSidebarOpen(false); }}
        onCancel={() => setSidebarOpen(false)}>
        <div className="drawer-inner">
          <div className="drawer-heading">
            <Wordmark onClick={() => setSidebarOpen(false)} />
            <button type="button" className="shell-icon" aria-label="Close navigation" onClick={() => setSidebarOpen(false)}>
              <X size={19} />
            </button>
          </div>
          <button type="button" className="quick-open" onClick={openSearch}>
            <Search size={16} /> Quick search <kbd>{shortcut}</kbd>
          </button>
          <nav aria-label="Workspace">
            {navigation.map(({ href, label, icon: Icon }) => (
              <Link key={href} href={href} prefetch={href === "/match" ? false : undefined}
                onClick={() => setSidebarOpen(false)} aria-current={pathname === href ? "page" : undefined}>
                <Icon size={17} /><span>{label}</span>{pathname === href && <ArrowUpRight size={15} />}
              </Link>
            ))}
          </nav>
          <div className="drawer-account">
            {!user && authLoading ? <span aria-label="Loading account" className="inline-block h-8 w-28" /> : user ? <><span>{user.primaryEmailAddress?.emailAddress}</span><Link href="/pricing" onClick={() => setSidebarOpen(false)}>{profile?.daily_credits_remaining ?? "—"} credits</Link></> :
              <SignUpButton mode="modal" fallbackRedirectUrl="/discover">
                <button type="button" className="studio-button" onClick={() => setSidebarOpen(false)}>Create an account</button>
              </SignUpButton>}
          </div>
        </div>
      </dialog>
      <dialog ref={paletteRef} className="command-sheet" aria-label="Command palette"
        onMouseDown={event => { if (event.target === event.currentTarget) closePalette(); }}
        onCancel={closePalette}>
        <div className="command-search">
          <Search size={20} />
          <input ref={paletteInputRef} value={searchValue}
            onChange={event => setSearchValue(event.target.value)}
            placeholder="Search papers, tools, or an arXiv ID"
            aria-label="Quick search" role="combobox" aria-expanded="true" aria-autocomplete="list"
            aria-controls="command-palette-options"
            aria-activedescendant={paletteItems[activePaletteIndex] ? `command-option-${activePaletteIndex}` : undefined} />
          <button type="button" className="shell-icon" aria-label="Close quick search" onClick={closePalette}><X size={18}/></button>
        </div>
        <div className="command-content">
          <p className="studio-kicker">{searchValue.trim() ? "Matches" : "Go to"}</p>
          <div id="command-palette-options" role="listbox" aria-label="Navigation and paper results">
            {paletteItems.map((item,index) => (
              <button key={item.href} id={`command-option-${index}`} type="button" role="option" tabIndex={-1}
                aria-selected={activePaletteIndex === index}
                onMouseMove={() => setActivePaletteIndex(index)}
                onMouseDown={event => event.preventDefault()}
                onClick={() => activatePaletteItem(item)}>
                <span className="option-symbol"><PaletteIcon href={item.href}/></span>
                <span className="option-text"><strong>{item.label}</strong><small>{item.detail}</small></span>
                {activePaletteIndex === index && <CornerDownLeft size={15} />}
              </button>
            ))}
          </div>
          {searchLoading && <p role="status" className="palette-hint">Searching papers…</p>}
          {searchError && <p role="alert" className="palette-hint">{searchError}</p>}
          {!searchLoading && !searchError && !paletteItems.length && (
            <p role="status" className="palette-hint">
              {searchValue.trim().length < 2 ? "Enter at least two characters to search papers." : "No matches. Try a shorter phrase or an arXiv ID."}
            </p>
          )}
        </div>
        <footer>
          <span><ArrowUp size={13}/><ArrowDown size={13}/> Navigate</span>
          <span><CornerDownLeft size={13}/> Open</span>
          <span><kbd>Esc</kbd> Close</span>
        </footer>
      </dialog>
    </>
  );
}
