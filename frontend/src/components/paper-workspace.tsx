"use client";

import {
  AlertCircle,
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  FileText,
  Loader2,
  BarChart3,
  ChevronDown,
  Code2,
  Sigma,
  Library,
  NotebookText,
  X,
  Search,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { SignInButton, useClerk } from "@clerk/nextjs";
import { useAuth } from "@/components/auth-provider";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CopyButton } from "@/components/copy-button";
import {
  HighlightedText,
  InlineMathContent,
  MarkdownContent,
} from "@/components/markdown-content";
import { sanitizeReaderText } from "@/lib/paper-text";
import { ReaderOutline } from "@/components/reader-outline";
import "./paper-workspace.css";
import { PaperThumbnail } from "@/components/paper-thumbnail";
import { PaperCard } from "@/components/paper-card";
import {
  BenchmarksPanel,
  CodeAndReproCard,
  MathSymbolsPanel,
  PaperInsightsSkeleton,
  PaperTriageBanner,
} from "@/components/paper-insights";
import { ErrorBanner, ProgressList } from "@/components/request-status";
import { PaperVoteButton } from "@/components/paper-vote-button";
import { SavedPaperButton } from "@/components/saved-paper-button";
import { DeepDiveSkeleton, PaperReaderSkeleton } from "@/components/skeletons";
import { trackEvent } from "@/lib/analytics";
import {
  ApiError,
  isOutOfCredits,
  ingestPaper,
  askAboutPaper,
  getCachedDeepDive,
  getDeepDive,
  getPaper,
  getPaperInsights,
  generatePaperInsights,
  preparePaper,
  searchPapers,
  type DeepDiveResponse,
  type PaperAskResponse,
  type PaperPreparationResponse,
  type PaperInsights,
  type PaperResponse,
  type SearchHit,
} from "@/lib/api";

const views = [
  { id: "reader", label: "Reader", icon: BookOpen },
  { id: "benchmarks", label: "Results", icon: BarChart3 },
  { id: "equations", label: "Equations", icon: Sigma },
  { id: "code", label: "Code & models", icon: Code2 },
  { id: "brief", label: "Deep dive", icon: NotebookText },
  { id: "related", label: "Related", icon: Library },
  { id: "chat", label: "Ask AI", icon: Sparkles },
] as const;
const extraViews = views.filter(
  ({ id }) => !["reader", "benchmarks", "chat"].includes(id),
);

function scrollToPaperView() {
  requestAnimationFrame(() => {
    document.getElementById("paper-view-content")?.scrollIntoView({ block: "start" });
  });
}

type WorkspaceTab = (typeof views)[number]["id"];
type ReaderMode = "reader" | "pdf";
type PipelineState = "not-prepared" | "preparing" | "ready" | "error";

interface ParsedSection {
  title: string;
  content: string;
  level: number;
}

interface AskTurn {
  id: string;
  question: string;
  response?: PaperAskResponse;
  needsCredits?: boolean;
  error?: string;
}

function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error
    ? error.message
    : "The request could not be completed.";
}

function valueAsText(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (Array.isArray(value)) {
    return value.map(valueAsText).filter(Boolean).join("\n");
  }
  if (typeof value === "object" && value !== null) {
    return Object.entries(value)
      .map(([key, item]) => {
        const text = valueAsText(item);
        return text ? `${key}: ${text}` : "";
      })
      .filter(Boolean)
      .join("\n");
  }
  return "";
}

function parseSections(sections: PaperResponse["sections"]): ParsedSection[] {
  return (sections ?? []).map((section, index) => {
    const titleValue =
      section.title ?? section.section_title ?? section.heading ?? section.name;
    const contentValue =
      section.content ?? section.text ?? section.raw_text ?? section.body;
    const levelValue = section.level;
    return {
      title:
        typeof titleValue === "string" && titleValue.trim()
          ? sanitizeReaderText(titleValue.trim())
          : `Section ${index + 1}`,
      content: sanitizeReaderText(valueAsText(contentValue)),
      level: typeof levelValue === "number" ? levelValue : 1,
    };
  });
}

function shortDate(value: string): string {
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf())
    ? value
    : new Intl.DateTimeFormat("en", {
        year: "numeric",
        month: "long",
        day: "numeric",
      }).format(parsed);
}

function normalizeText(value: string): string {
  return value.toLowerCase().replace(/\s+/g, " ").trim();
}

function escapeBibtex(value: string): string {
  return value.replace(/[\\{}]/g, "\\$&");
}

function paperBibtex(paper: PaperResponse): string {
  const year = paper.published_date.match(/\d{4}/)?.[0] ?? "unknown";
  const firstAuthor =
    (paper.authors[0]?.split(/\s+/).pop() ?? "arxiv").replace(
      /[^a-zA-Z0-9_-]/g,
      "",
    ) || "arxiv";
  const key = `${firstAuthor}_${year}_${paper.arxiv_id.replace(/[^a-zA-Z0-9]/g, "")}`;
  const author = paper.authors.map(escapeBibtex).join(" and ");
  return [
    `@article{${key},`,
    `  title = {${escapeBibtex(paper.title)}},`,
    `  author = {${author}},`,
    `  year = {${year}},`,
    `  eprint = {${escapeBibtex(paper.arxiv_id)}},`,
    "  archivePrefix = {arXiv},",
    paper.categories[0]
      ? `  primaryClass = {${escapeBibtex(paper.categories[0])}},`
      : null,
    "}",
  ]
    .filter((line): line is string => line !== null)
    .join("\n");
}

export function PaperWorkspace({ arxivId }: Readonly<{ arxivId: string }>) {
  const { user } = useAuth();
  const { openSignIn } = useClerk();
  const router = useRouter();
  const [paper, setPaper] = useState<PaperResponse | null>(null);
  const [paperLoading, setPaperLoading] = useState(true);
  const [notCatalogued, setNotCatalogued] = useState(false);
  const [paperError, setPaperError] = useState<string | null>(null);
  const [readerMode, setReaderMode] = useState<ReaderMode>("reader");
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>("reader");
  const [abstractOpen, setAbstractOpen] = useState(true);
  const [triageOpen, setTriageOpen] = useState(
    () =>
      typeof window === "undefined" ||
      window.matchMedia("(min-width: 1050px)").matches,
  );
  const [searchTerm, setSearchTerm] = useState("");
  const [highlightedTarget, setHighlightedTarget] = useState<string | null>(
    null,
  );
  const [evidenceNotice, setEvidenceNotice] = useState<string | null>(null);

  const [pipelineState, setPipelineState] =
    useState<PipelineState>("not-prepared");
  const [preparation, setPreparation] =
    useState<PaperPreparationResponse | null>(null);
  const [pipelinePhase, setPipelinePhase] = useState<
    "preparing" | "synthesizing" | null
  >(null);
  const [preparationError, setPreparationError] = useState<string | null>(null);
  const [brief, setBrief] = useState<DeepDiveResponse | null>(null);
  const [checkedBrief, setCheckedBrief] = useState("");
  const [briefError, setBriefError] = useState<string | null>(null);
  const [briefNeedsCredits, setBriefNeedsCredits] = useState(false);
  const [insights, setInsights] = useState<PaperInsights | null>(null);
  const [insightsLoading, setInsightsLoading] = useState(true);
  const [insightsGenerating, setInsightsGenerating] = useState(false);
  const [insightsNotFound, setInsightsNotFound] = useState(false);
  const [insightsError, setInsightsError] = useState<string | null>(null);

  const [askInput, setAskInput] = useState("");
  const [askTurns, setAskTurns] = useState<AskTurn[]>([]);
  const [askLoading, setAskLoading] = useState(false);

  const [searchHits, setChunkHits] = useState<SearchHit[]>([]);
  const [chunksLoading, setChunksLoading] = useState(false);
  const [chunksError, setChunksError] = useState<string | null>(null);
  const [relatedHits, setRelatedHits] = useState<SearchHit[]>([]);
  const [relatedLoading, setRelatedLoading] = useState(false);
  const [relatedError, setRelatedError] = useState<string | null>(null);

  const [evidenceOrigin, setEvidenceOrigin] = useState<WorkspaceTab>("chat");
  const evidenceButtonId = useRef("");
  const askEndRef = useRef<HTMLDivElement | null>(null);
  const highlightTimeoutRef = useRef<number | null>(null);

  const chunkHits = useMemo(() => {
    const cited = (brief?.arxiv_id === paper?.arxiv_id ? brief?.evidence_chunks : undefined) ?? [];
    const ids = new Set(cited.map((chunk) => chunk.chunk_id));
    return [...cited, ...searchHits.filter((hit) => !hit.chunk_id || !ids.has(hit.chunk_id))];
  }, [brief, paper?.arxiv_id, searchHits]);

  useEffect(() => {
    if (workspaceTab !== "brief" || !user || !paper || paper.arxiv_id !== arxivId) return;
    const controller = new AbortController();
    setCheckedBrief("");
    getCachedDeepDive(arxivId, controller.signal).then(result => {
      if (!controller.signal.aborted) setBrief(result);
    }).catch(error => {
      if (!controller.signal.aborted && !(error instanceof ApiError && error.status === 404)) {
        setBriefError(getErrorMessage(error));
      }
    }).finally(() => {
      if (!controller.signal.aborted) setCheckedBrief(arxivId);
    });
    return () => controller.abort();
  }, [workspaceTab, arxivId, paper?.arxiv_id, user?.id]);

  const sections = useMemo(
    () => parseSections(paper?.sections),
    [paper?.sections],
  );
  const insightTasks = useMemo(
    () =>
      Array.from(
        new Set([
          ...(paper?.insight_summary?.tasks ?? []),
          ...(insights?.benchmarks.map((benchmark) => benchmark.task) ?? []),
        ]),
      ),
    [insights?.benchmarks, paper?.insight_summary?.tasks],
  );
  const insightMethods =
    insights?.methods ?? paper?.insight_summary?.methods ?? [];
  const bibtex = useMemo(() => (paper ? paperBibtex(paper) : ""), [paper]);
  const pdfUrl = `https://arxiv.org/pdf/${encodeURIComponent(arxivId)}.pdf`;
  const arxivUrl = `https://arxiv.org/abs/${encodeURIComponent(arxivId)}`;

  const loadPaper = useCallback(
    async (signal?: AbortSignal) => {
      setPaperLoading(true);
      setNotCatalogued(false);
      setPaperError(null);
      try {
        const result = await getPaper(arxivId, signal);
        if (signal?.aborted) return;
        if (result.arxiv_id !== arxivId) router.replace(`/papers/${encodeURIComponent(result.arxiv_id)}`);
        setPaper(result);
      } catch (error) {
        if (signal?.aborted) return;
        if (error instanceof ApiError && error.status === 404) setNotCatalogued(true);
        else setPaperError(getErrorMessage(error));
        setPaper((current) => (current?.arxiv_id === arxivId ? current : null));
      } finally {
        if (!signal?.aborted) setPaperLoading(false);
      }
    },
    [arxivId, user?.id, router],
  );

  const loadInsights = useCallback(
    async (signal?: AbortSignal) => {
      setInsightsLoading(true);
      setInsightsError(null);
      setInsightsNotFound(false);
      try {
        const result = await getPaperInsights(arxivId, signal);
        setInsights(result);
      } catch (error) {
        if (signal?.aborted) return;
        setInsights(null);
        if (error instanceof ApiError && error.status === 404) {
          setInsightsNotFound(true);
        } else {
          setInsightsError(getErrorMessage(error));
        }
      } finally {
        if (!signal?.aborted) setInsightsLoading(false);
      }
    },
    [arxivId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadPaper(controller.signal);
    return () => controller.abort();
  }, [loadPaper]);

  useEffect(() => {
    const controller = new AbortController();
    void loadInsights(controller.signal);
    return () => controller.abort();
  }, [loadInsights]);

  const loadChunks = useCallback(
    async (source: PaperResponse, signal?: AbortSignal) => {
      setChunksLoading(true);
      setChunksError(null);
      try {
        const response = await searchPapers(
          {
            query: source.title.slice(0, 500),
            size: 100,
            from: 0,
            use_hybrid: false,
          },
          signal,
        );
        setChunkHits(
          response.hits.filter((hit) => hit.arxiv_id === source.arxiv_id),
        );
      } catch (error) {
        if (signal?.aborted) return;
        setChunksError(getErrorMessage(error));
        setChunkHits([]);
      } finally {
        if (!signal?.aborted) setChunksLoading(false);
      }
    },
    [],
  );

  const loadRelated = useCallback(
    async (source: PaperResponse, signal?: AbortSignal) => {
      setRelatedLoading(true);
      setRelatedError(null);
      const query = `${source.title}\n${source.abstract}`.slice(0, 500);
      try {
        const response = await searchPapers(
          { query, size: 25, from: 0, use_hybrid: true },
          signal,
        );
        const seen = new Set([source.arxiv_id]);
        setRelatedHits(
          response.hits
            .filter((hit) => {
              if (seen.has(hit.arxiv_id)) return false;
              seen.add(hit.arxiv_id);
              return true;
            })
            .slice(0, 5),
        );
      } catch (error) {
        if (signal?.aborted) return;
        setRelatedError(getErrorMessage(error));
        setRelatedHits([]);
      } finally {
        if (!signal?.aborted) setRelatedLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!paper) return;
    const controller = new AbortController();
    void loadChunks(paper, controller.signal);
    void loadRelated(paper, controller.signal);
    return () => controller.abort();
  }, [paper, loadChunks, loadRelated]);

  useEffect(() => {
    const list = askEndRef.current?.parentElement;
    if (list && askTurns.length) list.scrollTop = list.scrollHeight;
  }, [askTurns, askLoading]);

  useEffect(
    () => () => {
      if (highlightTimeoutRef.current !== null) {
        window.clearTimeout(highlightTimeoutRef.current);
      }
    },
    [],
  );

  async function performPreparation(): Promise<boolean> {
    setPipelineState("preparing");
    setPreparationError(null);
    try {
      const target = notCatalogued ? (await ingestPaper(arxivId)).arxiv_id : arxivId;
      const result = await preparePaper(target);
      setPreparation(result);
      if (!result.parsed || !result.indexed) {
        setPipelineState("error");
        setPreparationError(
          result.parsed
            ? "The PDF is parsed, but its chunks are not indexed yet. Retry preparation to finish indexing."
            : "The PDF has not been parsed. Retry preparation to download and parse the paper.",
        );
        return false;
      }
      setPipelineState("ready");
      setPreparationError(null);
      if (notCatalogued || (paper && !paper.raw_text && !sections.length)) {
        // Refresh the reader once the previously unavailable full text is ready.
        void loadPaper();
      } else if (paper) {
        void loadChunks(paper);
      }
      return true;
    } catch (error) {
      setPipelineState("error");
      setPreparationError(getErrorMessage(error));
      return false;
    }
  }

  async function handlePrepare() {
    if (!user) {
      void openSignIn();
      return;
    }
    trackEvent("paper_prepare_clicked");
    setPipelinePhase("preparing");
    await performPreparation();
    setPipelinePhase(null);
  }

  async function generateBrief() {
    if (!user) {
      void openSignIn();
      return;
    }
    trackEvent("deep_dive_started");
    chooseView("brief");
    setBriefError(null);
    setBriefNeedsCredits(false);
    if (pipelineState !== "ready") {
      setPipelinePhase("preparing");
      const prepared = await performPreparation();
      if (!prepared) {
        setPipelinePhase(null);
        return;
      }
    }
    setPipelinePhase("synthesizing");
    try {
      const result = await getDeepDive(arxivId);
      setBrief(result);
      setBriefError(null);
      setBriefNeedsCredits(false);
    } catch (error) {
      setBriefError(getErrorMessage(error));
      setBriefNeedsCredits(isOutOfCredits(error));
    } finally {
      setPipelinePhase(null);
    }
  }

  async function generateInsights() {
    if (!user) {
      void openSignIn();
      return;
    }
    setInsightsGenerating(true);
    setInsightsError(null);
    try {
      const result = await generatePaperInsights(arxivId);
      setInsights(result);
      setInsightsNotFound(false);
    } catch (error) {
      setInsightsError(getErrorMessage(error));
    } finally {
      setInsightsGenerating(false);
    }
  }

  async function submitQuestion(question = askInput) {
    if (!user) {
      void openSignIn();
      return;
    }
    const normalized = question.trim();
    if (!normalized || askLoading) return;
    trackEvent("paper_ask_submitted");
    const turnId = `ask-${Date.now()}`;
    setAskInput("");
    setAskLoading(true);
    setAskTurns((current) => [
      ...current,
      { id: turnId, question: normalized },
    ]);
    try {
      const response = await askAboutPaper(arxivId, {
        query: normalized,
        top_k: 5,
        use_hybrid: true,
      });
      setAskTurns((current) =>
        current.map((turn) =>
          turn.id === turnId ? { ...turn, response } : turn,
        ),
      );
    } catch (error) {
      const message = getErrorMessage(error);
      setAskTurns((current) =>
        current.map((turn) =>
          turn.id === turnId ? { ...turn, error: message, needsCredits: isOutOfCredits(error) } : turn,
        ),
      );
    } finally {
      setAskLoading(false);
    }
  }

  async function retryQuestion(turnId: string, question: string) {
    if (!user) {
      void openSignIn();
      return;
    }
    if (askLoading) return;
    setAskTurns((current) =>
      current.map((turn) =>
        turn.id === turnId
          ? { ...turn, error: undefined, needsCredits: false, response: undefined }
          : turn,
      ),
    );
    setAskLoading(true);
    try {
      const response = await askAboutPaper(arxivId, {
        query: question,
        top_k: 5,
        use_hybrid: true,
      });
      setAskTurns((current) =>
        current.map((turn) =>
          turn.id === turnId ? { ...turn, response, error: undefined } : turn,
        ),
      );
    } catch (error) {
      const message = getErrorMessage(error);
      setAskTurns((current) =>
        current.map((turn) =>
          turn.id === turnId ? { ...turn, error: message, needsCredits: isOutOfCredits(error) } : turn,
        ),
      );
    } finally {
      setAskLoading(false);
    }
  }

  function focusEvidence(
    buttonId: string,
    reference: {
      chunk_id?: string | null;
      chunk_index?: number | null;
      section_name?: string | null;
      section_title?: string | null;
      excerpt: string;
    },
  ) {
    const excerptNeedle = normalizeText(reference.excerpt).slice(0, 90);
    const sectionName = reference.section_name ?? reference.section_title ?? "";
    const exactChunk = chunkHits.findIndex((hit) => reference.chunk_id && hit.chunk_id === reference.chunk_id);
    const containsExcerpt = (text?: string | null) =>
      Boolean(text && excerptNeedle && normalizeText(text).includes(excerptNeedle));
    const chunkIndex = exactChunk >= 0 ? exactChunk : chunkHits.findIndex((hit) => containsExcerpt(hit.chunk_text));
    const matchingSection = sections.findIndex((section) => containsExcerpt(section.content));
    const sectionIndex = matchingSection >= 0 ? matchingSection : sections.findIndex(
      (section) => sectionName && normalizeText(section.title) === normalizeText(sectionName),
    );

    const rawMatch =
      !sections.length &&
      excerptNeedle.length > 20 &&
      normalizeText(paper?.raw_text ?? "").includes(excerptNeedle);
    const target =
      chunkIndex >= 0
        ? `chunk-${chunkIndex}`
        : sectionIndex >= 0
          ? `section-${sectionIndex}`
          : rawMatch
            ? "section-0"
            : null;

    setEvidenceOrigin(workspaceTab);
    evidenceButtonId.current = buttonId;
    chooseView("reader", false);
    setReaderMode("reader");
    setEvidenceNotice(
      target
        ? `Evidence from ${sectionName || reference.chunk_id || "this paper"}`
        : "No matching passage was found in the available text.",
    );
    setHighlightedTarget(target);
    setSearchTerm(
      target ? reference.excerpt.trim().split(/\s+/).slice(0, 5).join(" ") : "",
    );
    if (highlightTimeoutRef.current !== null)
      window.clearTimeout(highlightTimeoutRef.current);
    highlightTimeoutRef.current = window.setTimeout(
      () => setHighlightedTarget(null),
      5000,
    );
    requestAnimationFrame(() => {
      const element = document.getElementById(
        target ? `reader-${target}` : "reader-notice",
      );
      const sources = element?.closest("details");
      if (sources) sources.open = true;
      element?.focus({ preventScroll: true });
      (element?.querySelector("mark") ?? element)?.scrollIntoView({
        block: "center",
      });
    });
  }

  function dismissEvidenceNotice() {
    setEvidenceNotice(null);
    setHighlightedTarget(null);
    setSearchTerm("");
  }

  const ready = pipelineState === "ready";
  const preparationSteps = [
    {
      label: "Fetch PDF and parse sections with Docling",
      state:
        ready || Boolean(preparation?.parsed && pipelinePhase !== "preparing")
          ? ("complete" as const)
          : pipelinePhase === "preparing"
            ? ("active" as const)
            : ("pending" as const),
    },
    {
      label: "Index full-text chunks",
      state: ready
        ? ("complete" as const)
        : pipelinePhase === "preparing" && preparation?.parsed
          ? ("active" as const)
          : ("pending" as const),
    },
    {
      label: "Synthesize structured brief",
      state: brief
        ? ("complete" as const)
        : pipelinePhase === "synthesizing"
          ? ("active" as const)
          : ("pending" as const),
    },
  ];

  const reading = workspaceTab === "reader" || workspaceTab === "chat";
  const readingPosition = useRef<number | null>(null);
  const selectedExtra = extraViews.find(({ id }) => id === workspaceTab);
  const counts = {
    benchmarks: insights?.benchmarks.length,
    equations: insights?.key_equations.length,
  };

  function chooseView(view: WorkspaceTab, scroll = true) {
    setWorkspaceTab(view);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", view);
    url.hash = "";
    window.history.replaceState(window.history.state, "", url);
    if (!scroll || view === workspaceTab) return;

    // On desktop, toggling Ask AI only swaps the right rail.
    const keepsReader = (tab: WorkspaceTab) =>
      tab === "reader" || (tab === "chat" && window.innerWidth >= 1050);
    if (keepsReader(workspaceTab) && keepsReader(view)) return;
    if (keepsReader(workspaceTab)) readingPosition.current = window.scrollY;
    const saved = readingPosition.current;
    if (keepsReader(view) && saved !== null) {
      requestAnimationFrame(() => window.scrollTo({ top: saved }));
    } else {
      scrollToPaperView();
    }
  }

  useEffect(() => {
    if (!paper) return;
    function syncView() {
      readingPosition.current = null;
      const url = new URL(window.location.href);
      const requested = views.find(
        (view) => view.id === url.searchParams.get("tab"),
      );
      setWorkspaceTab(
        requested?.id ?? (url.hash === "#results" ? "benchmarks" : "reader"),
      );
      if (requested || url.hash === "#results") {
        scrollToPaperView();
      }
    }
    syncView();
    window.addEventListener("popstate", syncView);
    return () => window.removeEventListener("popstate", syncView);
  }, [paper?.arxiv_id]);

  return (
    <div className="paper-desk">
      <div className="paper-actions">
        <div className="paper-origin">
          <button
            type="button"
            aria-label="Back to papers"
            onClick={() => {
              const sameOriginReferrer =
                document.referrer &&
                new URL(document.referrer).origin === window.location.origin;
              if (window.history.length > 1 && sameOriginReferrer)
                router.back();
              else router.push("/discover");
            }}
            className="focus-ring inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2 py-2 text-xs text-zinc-400 transition hover:bg-zinc-800/70 hover:text-zinc-200"
          >
            <ArrowLeft size={14} />{" "}
            <span className="hidden sm:inline">Back</span>
          </button>
          <span className="hidden h-5 w-px bg-zinc-800 sm:block" />
          <span className="inline-flex min-w-0 items-center gap-1.5 rounded-md border border-zinc-800 bg-zinc-900/70 px-2.5 py-1.5 font-mono text-[11px] text-zinc-300">
            <span className="text-zinc-400">arXiv:</span>
            <span className="truncate">{arxivId}</span>
            <CopyButton
              text={arxivId}
              label="Copy arXiv ID"
              className="ml-1 rounded p-0.5"
            />
          </span>
          <a
            href={paper?.pdf_url || pdfUrl}
            target="_blank"
            rel="noreferrer"
            className="focus-ring inline-flex items-center gap-1.5 rounded-lg px-2 py-2 text-[11px] text-zinc-400 transition hover:text-zinc-200"
          >
            <span className="hidden sm:inline">Open PDF</span>
            <span className="sm:hidden">PDF</span>
            <ArrowUpRight size={12} />
          </a>
          <a
            href={arxivUrl}
            target="_blank"
            rel="noreferrer"
            className="focus-ring inline-flex items-center gap-1.5 rounded-lg px-2 py-2 text-[11px] text-zinc-400 transition hover:text-zinc-200"
          >
            arXiv <ArrowUpRight size={12} />
          </a>
        </div>

        <div className="paper-tools">
          {paper && (
            <CopyButton
              text={bibtex}
              label="Copy BibTeX"
              copiedLabel="Copied BibTeX"
              showLabel
              className="rounded-full border border-zinc-800 bg-zinc-900/60 px-2.5 py-1.5 text-[10px] hover:border-zinc-700"
            />
          )}
          {paper && <PaperVoteButton paper={paper} />}
          {paper && <SavedPaperButton arxivId={arxivId} />}
          <button
            type="button"
            onClick={() => void handlePrepare()}
            disabled={pipelineState === "preparing" || paperLoading || (!paper && !notCatalogued)}
            title={
              pipelineState === "ready"
                ? "Check preparation and indexing status"
                : "Prepare and index this paper"
            }
            className={`focus-ring inline-flex items-center rounded-full border px-2.5 py-1.5 text-[10px] transition disabled:cursor-wait disabled:opacity-70 ${
              pipelineState === "ready"
                ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/15"
                : pipelineState === "error"
                  ? "border-rose-500/30 bg-rose-500/15 text-rose-200 hover:bg-rose-500/15"
                  : pipelineState === "preparing"
                    ? "border-cyan-500/30 bg-cyan-500/15 text-indigo-100"
                    : "border-zinc-800 bg-zinc-900/60 text-zinc-400 hover:border-zinc-700 hover:text-zinc-300"
            }`}
          >
            <span
              className={`mr-1.5 mt-[3px] h-1.5 w-1.5 rounded-full ${
                pipelineState === "ready"
                  ? "bg-emerald-300"
                  : pipelineState === "error"
                    ? "bg-rose-300"
                    : pipelineState === "preparing"
                      ? "pulse-soft bg-indigo-300"
                      : "bg-zinc-600"
              }`}
            />
            {pipelineState === "ready"
              ? `Indexed${preparation ? ` · ${preparation.chunks_indexed} chunks` : ""}`
              : pipelineState === "preparing"
                ? "Preparing paper"
                : pipelineState === "error"
                  ? "Retry preparation"
                  : "Prepare paper"}
          </button>
        </div>
      </div>

      {paperLoading && !paper && (
        <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-7 lg:px-10">
          <PaperReaderSkeleton />
        </div>
      )}
      {notCatalogued && <p className="mx-auto max-w-[1440px] p-6">Not yet in catalog. Prepare this paper to add it.</p>}
      {paperError && (
        <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-7 lg:px-10">
          <ErrorBanner
            title="Paper details could not be loaded"
            message={paperError}
            onRetry={() => void loadPaper()}
            retryLabel="Retry loading paper"
          />
        </div>
      )}

      {paper && (
        <div className="paper-body">
          <header className="paper-masthead">
            <PaperThumbnail
              arxivId={arxivId}
              title={paper.title}
              className="paper-cover"
            />
            <div className="min-w-0">
              <div className="publication">
                <Link href="/discover">Papers</Link>
                <span aria-hidden="true">/</span>
                <time dateTime={paper.published_date}>
                  {shortDate(paper.published_date)}
                </time>
                {paper.pdf_processed && (
                  <span title={paper.parser_used ?? undefined}>
                    <Check size={13} /> Parsed
                  </span>
                )}
              </div>
              <h1>
                <InlineMathContent>{paper.title}</InlineMathContent>
              </h1>
              <div className="paper-authors">
                {paper.authors.length > 4 ? (
                  <details className="group max-w-4xl">
                    <summary className="focus-ring inline-flex cursor-pointer list-none items-center gap-2 rounded-sm">
                      <span>{paper.authors.slice(0, 4).join(", ")}</span>
                      <span className="font-mono text-cyan-300">
                        <span className="group-open:hidden">
                          +{paper.authors.length - 4} more
                        </span>
                        <span className="hidden group-open:inline">
                          Show fewer
                        </span>
                      </span>
                    </summary>
                    <p className="mt-2 text-zinc-400">
                      {paper.authors.slice(4).join(", ")}
                    </p>
                  </details>
                ) : (
                  paper.authors.join(", ")
                )}
              </div>
              <div className="paper-categories">
                {paper.categories.map((category) => (
                  <Link
                    key={category}
                    href={`/discover?category=${encodeURIComponent(category)}`}
                  >
                    {category}
                  </Link>
                ))}
              </div>
            </div>
          </header>

          <nav id="workspace-tabs" aria-label="Paper views">
            {views.map(({ id, label, icon: Icon }) => {
              const count =
                id === "benchmarks" || id === "equations"
                  ? counts[id]
                  : undefined;
              return (
                <button
                  key={id}
                  type="button"
                  data-view={id}
                  aria-pressed={workspaceTab === id}
                  aria-controls="paper-view-content"
                  onClick={() => chooseView(id)}
                >
                  <Icon size={16} />
                  {label}
                  {count !== undefined && <span>{count}</span>}
                </button>
              );
            })}
            <label className="more-views" data-active={Boolean(selectedExtra)}>
              <span>
                {selectedExtra?.id === "code" ? "Code" : selectedExtra?.label ?? "More"}
              </span>
              <ChevronDown size={14} />
              <select
                aria-label="More paper views"
                value={selectedExtra?.id ?? ""}
                onChange={(event) =>
                  chooseView(event.target.value as WorkspaceTab)
                }
              >
                <option value="" disabled>
                  More views
                </option>
                {extraViews.map(({ id, label }) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </nav>
          <div id="paper-view-content" data-view={workspaceTab}>
            {workspaceTab === "code" && (
              <section className="paper-code">
                {insightsLoading || insightsGenerating ? (
                  <PaperInsightsSkeleton />
                ) : insights ? (
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/80 text-zinc-100 p-4">
                    <CodeAndReproCard insights={insights} title={paper.title} />
                  </div>
                ) : (
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/80 text-zinc-100 p-4">
                    <h2 className="mb-3 text-sm font-semibold text-zinc-100">
                      Code &amp; Models
                    </h2>
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2.5">
                      <span className="text-[10px] text-zinc-300">
                        No official repository linked
                      </span>
                      <a
                        href={`https://github.com/search?q=${encodeURIComponent(`${paper.title} arXiv code`)}&type=repositories`}
                        target="_blank"
                        rel="noreferrer"
                        className="focus-ring inline-flex items-center gap-1 text-[10px] text-cyan-400 transition hover:text-cyan-300"
                      >
                        Search GitHub <ArrowUpRight size={10} />
                      </a>
                    </div>
                    <p className="mt-3 text-[10px] leading-relaxed text-zinc-400">
                      Generate paper insights to find linked repositories,
                      artifacts, and implementation details.
                    </p>
                    {insightsError && (
                      <p
                        role="alert"
                        className="mt-2 text-[10px] text-rose-300"
                      >
                        {insightsError}
                      </p>
                    )}
                  </div>
                )}
                {(insightTasks.length > 0 || insightMethods.length > 0) && (
                  <div className="space-y-2 border-t border-zinc-800 pt-3">
                    {insightTasks.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="mr-1 font-mono text-[9px] uppercase tracking-wider text-zinc-400">
                          Tasks
                        </span>
                        {insightTasks.map((task) => (
                          <Link
                            key={task}
                            href={`/tasks?task=${encodeURIComponent(task)}`}
                            className="focus-ring rounded-full border border-cyan-500/30 bg-cyan-500/15 px-2.5 py-1.5 text-[10px] text-cyan-400 transition hover:border-cyan-500/30 hover:text-cyan-300"
                          >
                            {task}
                          </Link>
                        ))}
                      </div>
                    )}
                    {insightMethods.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="mr-1 font-mono text-[9px] uppercase tracking-wider text-zinc-400">
                          Methods
                        </span>
                        {insightMethods.map((method) => (
                          <span
                            key={method}
                            className="rounded-full border border-zinc-800 bg-zinc-950/60 px-2.5 py-1.5 font-mono text-[9px] text-zinc-400"
                          >
                            {method}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {(paper.parser_used || paper.pdf_processing_date) && (
                  <div className="mt-2 flex flex-wrap items-center gap-x-2 text-[10px] text-zinc-400">
                    {paper.parser_used && (
                      <span>Parsed with {paper.parser_used}</span>
                    )}
                    {paper.parser_used && paper.pdf_processing_date && (
                      <span className="text-zinc-400">·</span>
                    )}
                    {paper.pdf_processing_date && (
                      <span>
                        Processed {shortDate(paper.pdf_processing_date)}
                      </span>
                    )}
                  </div>
                )}
              </section>
            )}
            {preparationError && workspaceTab !== "brief" && (
              <div className="mt-6">
                <ErrorBanner
                  title="Paper preparation did not finish"
                  message={preparationError}
                  onRetry={() => void handlePrepare()}
                  retryLabel="Retry preparation"
                />
              </div>
            )}

            <div
              className={`mt-5 ${workspaceTab === "benchmarks" ? "" : "hidden"}`}
            >
              <section
                id="results"
                className="scroll-mt-24 rounded-xl border border-zinc-800 bg-zinc-900/80 text-zinc-100 p-4 sm:p-5"
                aria-label="Results and benchmarks"
              >
                {insightsLoading || insightsGenerating ? (
                  <div
                    role="status"
                    className="flex items-center justify-center gap-2 py-10 text-[11px] text-zinc-400"
                  >
                    <Loader2 size={14} className="animate-spin text-cyan-300" />
                    Loading benchmark results…
                  </div>
                ) : (
                  <BenchmarksPanel benchmarks={insights?.benchmarks ?? []} />
                )}
              </section>
            </div>

            <section
              id="workbench"
              className={`mt-5 ${workspaceTab === "equations" ? "" : "hidden"}`}
            >
              {insightsLoading || insightsGenerating ? (
                <div className="py-10 text-center text-xs text-zinc-400">
                  Loading equations…
                </div>
              ) : (
                <MathSymbolsPanel equations={insights?.key_equations ?? []} />
              )}
            </section>
            <div className={reading ? "reading-layout" : "paper-secondary"}>
              {reading && (
                <ReaderOutline
                  sections={sections}
                  hasRawText={Boolean(paper.raw_text)}
                  onAbstractJump={() => setAbstractOpen(true)}
                  search={searchTerm}
                  onSearch={setSearchTerm}
                  pdf={readerMode === "pdf"}
                  onModeChange={(mode) => {
                    if (mode !== readerMode) {
                      setReaderMode(mode);
                      scrollToPaperView();
                    }
                  }}
                />
              )}
              {workspaceTab === "reader" && (
                <aside className="paper-notes">
                  <button
                    type="button"
                    aria-expanded={triageOpen}
                    aria-controls="paper-triage"
                    onClick={() => setTriageOpen((open) => !open)}
                  >
                    <Sparkles size={16} />
                    30-second summary
                    <ChevronDown size={15} />
                  </button>
                  <div id="paper-triage" hidden={!triageOpen}>
                    {insightsLoading || insightsGenerating ? (
                      <PaperInsightsSkeleton />
                    ) : insights ? (
                      <PaperTriageBanner insights={insights} />
                    ) : (
                      <InsightsFallback
                        notFound={insightsNotFound}
                        error={insightsError}
                        generating={insightsGenerating}
                        onGenerate={() => void generateInsights()}
                        onRetry={() => void loadInsights()}
                      />
                    )}
                  </div>
                  <button
                    type="button"
                    className="notes-question"
                    onClick={() => chooseView("chat")}
                  >
                    Ask about this paper <ArrowUpRight size={15} />
                  </button>
                </aside>
              )}
              <section
                hidden={!reading}
                aria-label="Paper reader"
                className="reading-column"
              >
                <article>
                  {evidenceNotice && (
                    <div id="reader-notice" tabIndex={-1} role="status">
                      <span>{evidenceNotice}</span>
                      <button
                        type="button"
                        onClick={() => {
                          dismissEvidenceNotice();
                          chooseView(evidenceOrigin, false);
                          requestAnimationFrame(() => {
                            const button = document.getElementById(
                              evidenceButtonId.current,
                            );
                            if (button) {
                              button.focus({ preventScroll: true });
                              button.scrollIntoView({ block: "center" });
                            } else
                              scrollToPaperView();
                          });
                        }}
                      >
                        Back to{" "}
                        {evidenceOrigin === "brief" ? "deep dive" : "answer"}
                      </button>
                      <button
                        type="button"
                        onClick={dismissEvidenceNotice}
                        aria-label="Dismiss evidence notice"
                      >
                        <X size={15} />
                      </button>
                    </div>
                  )}
                  {readerMode === "pdf" ? (
                    <div className="h-[76vh] min-h-[480px] overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950">
                      <iframe
                        title={`PDF preview for ${paper.title}`}
                        src={paper.pdf_url || pdfUrl}
                        className="h-full w-full border-0 bg-white"
                      />
                    </div>
                  ) : (
                    <>
                      <section
                        id="reader-abstract"
                        data-reader-anchor
                        tabIndex={-1}
                      >
                        <h2>
                          <button
                            type="button"
                            aria-expanded={abstractOpen}
                            aria-controls="paper-abstract"
                            onClick={() => setAbstractOpen((open) => !open)}
                          >
                            Abstract <ChevronDown size={17} />
                          </button>
                        </h2>
                        <div
                          className="paper-prose"
                          id="paper-abstract"
                          hidden={!abstractOpen}
                        >
                          <HighlightedText
                            text={sanitizeReaderText(paper.abstract)}
                            query={searchTerm}
                          />
                        </div>
                      </section>
                      <div className="reader-sections">
                        {sections.length > 0 ? (
                          sections.map((section, index) => {
                            const target = `section-${index}`;
                            const active = highlightedTarget === target;
                            return (
                              <section
                                id={`reader-section-${index}`}
                                key={`${index}-${section.title}`}
                                data-reader-anchor
                                tabIndex={-1}
                                data-highlighted={active}
                              >
                                <h2>
                                  <InlineMathContent>
                                    {section.title}
                                  </InlineMathContent>
                                </h2>
                                <div className="paper-prose">
                                  <MarkdownContent highlight={searchTerm}>
                                    {section.content ||
                                      "No parsed section text is available."}
                                  </MarkdownContent>
                                </div>
                              </section>
                            );
                          })
                        ) : paper.raw_text ? (
                          <section
                            id="reader-section-0"
                            data-reader-anchor
                            tabIndex={-1}
                            data-highlighted={highlightedTarget === "section-0"}
                          >
                            <h2 className="mb-3 text-sm font-semibold text-zinc-200">
                              Extracted full text
                            </h2>
                            <div className="paper-prose whitespace-pre-wrap">
                              <HighlightedText
                                text={sanitizeReaderText(paper.raw_text)}
                                query={searchTerm}
                              />
                            </div>
                          </section>
                        ) : (
                          <div className="rounded-xl border border-dashed border-zinc-800 p-6 text-center">
                            <FileText
                              size={18}
                              className="mx-auto text-zinc-400"
                            />
                            <p className="mt-2 text-xs text-zinc-400">
                              Parsed sections are not available yet.
                            </p>
                            <p className="mt-1 text-[10px] text-zinc-400">
                              Prepare the PDF to extract its full text with
                              Docling.
                            </p>
                          </div>
                        )}
                      </div>

                      <details
                        id="reader-sources"
                        data-reader-anchor
                        tabIndex={-1}
                      >
                        <summary>Source excerpts ({chunkHits.length})</summary>
                        {chunksLoading && !chunkHits.length ? (
                          <div className="rounded-xl border border-zinc-800 bg-zinc-900/80 text-zinc-100 p-4">
                            <ProgressList
                              steps={[
                                {
                                  label:
                                    "Searching the chunk index for this paper",
                                  state: "active",
                                },
                                {
                                  label: "Filtering hits to this arXiv ID",
                                  state: "pending",
                                },
                              ]}
                            />
                          </div>
                        ) : chunksError && !chunkHits.length ? (
                          <ErrorBanner
                            title="Indexed chunks could not be loaded"
                            message={chunksError}
                            onRetry={() => {
                              if (paper) void loadChunks(paper);
                            }}
                            retryLabel="Retry chunk search"
                          />
                        ) : chunkHits.length > 0 ? (
                          <div className="space-y-2">
                            {chunkHits.map((hit, index) => {
                              const target = `chunk-${index}`;
                              const active = highlightedTarget === target;
                              return (
                                <article
                                  id={`reader-chunk-${index}`}
                                  tabIndex={-1}
                                  key={
                                    hit.chunk_id ??
                                    `${index}-${hit.section_name}`
                                  }
                                  className={`scroll-mt-24 rounded-lg border p-3 transition-colors ${
                                    active
                                      ? "border-amber-500/30 bg-amber-500/15"
                                      : "border-zinc-800 bg-zinc-950/60"
                                  }`}
                                >
                                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                                    <span className="font-mono text-[9px] uppercase tracking-wider text-cyan-300">
                                      Retrieved hit{" "}
                                      {String(index + 1).padStart(2, "0")}
                                    </span>
                                    <span className="font-mono text-[9px] text-zinc-400">
                                      {hit.section_name ??
                                        "Section unavailable"}
                                      {hit.chunk_id ? ` · ${hit.chunk_id}` : ""}
                                    </span>
                                  </div>
                                  <p className="whitespace-pre-wrap text-[11px] leading-[1.8] text-zinc-400">
                                    <HighlightedText
                                      text={sanitizeReaderText(hit.chunk_text ?? "Chunk text was not returned by search.")}
                                      query={searchTerm}
                                    />
                                  </p>
                                </article>
                              );
                            })}
                          </div>
                        ) : (
                          <div className="rounded-lg border border-dashed border-zinc-800 px-4 py-5 text-center text-[11px] text-zinc-400">
                            No matching indexed chunk hits were returned for
                            this paper. Prepare or re-index it to make full-text
                            retrieval available.
                          </div>
                        )}
                      </details>
                    </>
                  )}
                </article>
              </section>

              <section
                hidden={!["chat", "brief", "related"].includes(workspaceTab)}
                aria-label={
                  workspaceTab === "chat"
                    ? "Ask this paper"
                    : workspaceTab === "brief"
                      ? "Deep dive"
                      : "Related papers"
                }
                className={
                  workspaceTab === "chat" ? "paper-chat" : "paper-panel"
                }
              >
                <header className="border-b border-zinc-800 px-5 py-4 sm:px-6">
                  {workspaceTab === "chat" && (
                    <button
                      type="button"
                      aria-label="Close Ask AI"
                      className="float-right p-1"
                      onClick={() => chooseView("reader")}
                    >
                      <X size={16} />
                    </button>
                  )}
                  <h2 className="text-base font-semibold text-zinc-100">
                    {workspaceTab === "chat"
                      ? "Ask this paper"
                      : workspaceTab === "brief"
                        ? "Deep dive"
                        : "Related papers"}
                  </h2>
                  <p className="mt-1 text-xs text-zinc-400">
                    {workspaceTab === "chat"
                      ? "Explore the findings. Follow citations back to the paper."
                      : workspaceTab === "brief"
                        ? "Contributions, methods, and limitations in one place."
                        : "Explore related work from the indexed collection."}
                  </p>
                </header>
                <div className="mx-auto w-full max-w-4xl px-5 py-5 sm:px-6">
                  {paperLoading && (
                    <div role="status" aria-label="Loading Deep Dive workspace">
                      <DeepDiveSkeleton />
                      <span className="sr-only">
                        Loading research workspace...
                      </span>
                    </div>
                  )}

                  {paper && workspaceTab === "brief" && (
                    <div className="space-y-4">
                      {!brief && user && checkedBrief !== arxivId && <p role="status">Checking for a saved brief...</p>}
                      {!brief && (!user || checkedBrief === arxivId) && (
                        <div className="rounded-xl border border-cyan-500/30 bg-gradient-to-br from-indigo-400/[0.075] to-emerald-400/[0.025] p-4">
                          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-zinc-100">
                            <Sparkles size={14} className="text-indigo-200" />
                            Evidence-grounded Deep Dive
                          </div>
                          <p className="mb-4 text-[11px] leading-relaxed text-zinc-400">
                            Synthesize the paper&apos;s contributions, methods,
                            limitations, and evidence gaps. Preparation and
                            indexing run automatically when needed.
                          </p>
                          <button
                            type="button"
                            onClick={() => void generateBrief()}
                            disabled={pipelinePhase !== null}
                            className="focus-ring inline-flex items-center gap-2 rounded-lg bg-indigo-300 px-3 py-2.5 text-[11px] font-semibold text-indigo-950 transition hover:bg-indigo-200 disabled:cursor-wait disabled:opacity-60"
                          >
                            {pipelinePhase ? (
                              <Loader2 size={13} className="animate-spin" />
                            ) : (
                              <Sparkles size={13} />
                            )}
                            {pipelinePhase === "preparing"
                              ? "Prepare & index paper..."
                              : pipelinePhase === "synthesizing"
                                ? "Synthesizing brief..."
                                : pipelineState === "ready"
                                  ? "Generate Deep Dive"
                                  : "Prepare & Generate Deep Dive"}
                          </button>
                        </div>
                      )}

                      {(pipelinePhase || preparationError || briefError) && (
                        <div className="rounded-xl border border-zinc-800 bg-zinc-900/80 text-zinc-100 p-4">
                          <div className="mb-3 flex items-center justify-between gap-3">
                            <h3 className="text-[11px] font-medium text-zinc-300">
                              {pipelinePhase === "synthesizing"
                                ? "Building your evidence brief"
                                : pipelinePhase === "preparing"
                                  ? "Preparing the paper"
                                  : "Research workflow"}
                            </h3>
                            <span className="font-mono text-[9px] text-zinc-400">
                              {brief?.cached ? "CACHED" : "LIVE"}
                            </span>
                          </div>
                          <ProgressList steps={preparationSteps} />
                        </div>
                      )}

                      {preparationError && (
                        <ErrorBanner
                          title="Could not prepare paper"
                          message={preparationError}
                          onRetry={() => void generateBrief()}
                          retryLabel="Retry prepare & generate"
                        />
                      )}
                      {briefError && (
                        <div className="space-y-2">
                          <ErrorBanner
                            title="Deep Dive generation failed"
                            message={briefError}
                            onRetry={() => void generateBrief()}
                            retryLabel="Retry Deep Dive"
                          />
                          {briefNeedsCredits && (
                            <Link href="/pricing" className="inline-block text-xs text-cyan-300 underline">
                              Buy credits
                            </Link>
                          )}
                        </div>
                      )}

                      {brief && (
                        <div className="space-y-3">
                          <div className="flex items-center justify-between rounded-lg border border-emerald-500/30 bg-emerald-500/15 px-3 py-2.5">
                            <div className="flex items-center gap-2 text-[10px] text-emerald-300">
                              <CheckCircle2 size={13} />
                              {brief.cached
                                ? "Cached · 0 credits"
                                : "Brief generated"}
                            </div>
                            <span className="font-mono text-[9px] text-zinc-400">
                              {brief.chunks_used} evidence chunks
                            </span>
                          </div>

                          <section className="rounded-xl border border-cyan-500/30 bg-gradient-to-br from-indigo-300/[0.075] to-transparent p-4">
                            <div className="mb-2 font-mono text-[9px] uppercase tracking-[0.14em] text-cyan-300">
                              Executive Summary
                            </div>
                            <MarkdownContent className="text-[12px] leading-relaxed">
                              {brief.brief.executive_summary}
                            </MarkdownContent>
                          </section>

                          <StudioCard
                            title="Key Contributions"
                            accent="emerald"
                          >
                            <ul className="space-y-2">
                              {brief.brief.key_contributions.map(
                                (item, index) => (
                                  <li
                                    key={`${index}-${item}`}
                                    className="flex gap-2.5 text-[11px] leading-relaxed text-zinc-300"
                                  >
                                    <span className="mt-0.5 font-mono text-[9px] text-emerald-300">
                                      {String(index + 1).padStart(2, "0")}
                                    </span>
                                    <MarkdownContent>{item}</MarkdownContent>
                                  </li>
                                ),
                              )}
                            </ul>
                          </StudioCard>

                          <StudioCard title="Methodology">
                            <MarkdownContent>
                              {brief.brief.methodology}
                            </MarkdownContent>
                          </StudioCard>

                          <StudioCard title="Experimental Results">
                            <MarkdownContent>
                              {brief.brief.experimental_results}
                            </MarkdownContent>
                          </StudioCard>

                          <StudioCard title="Limitations" accent="amber">
                            <div className="space-y-3">
                              <div>
                                <div className="mb-1.5 text-[9px] uppercase tracking-wider text-zinc-400">
                                  Author-stated
                                </div>
                                <ul className="list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-zinc-400 marker:text-amber-300">
                                  {brief.brief.author_stated_limitations.map(
                                    (item, index) => (
                                      <li key={`${index}-${item}`}>{item}</li>
                                    ),
                                  )}
                                </ul>
                              </div>
                              <div>
                                <div className="mb-1.5 text-[9px] uppercase tracking-wider text-zinc-400">
                                  System-inferred caveats
                                </div>
                                <ul className="list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-zinc-400 marker:text-amber-300">
                                  {brief.brief.system_inferred_caveats.map(
                                    (item, index) => (
                                      <li key={`${index}-${item}`}>{item}</li>
                                    ),
                                  )}
                                </ul>
                              </div>
                            </div>
                          </StudioCard>

                          <div className="rounded-xl border border-amber-500/30 bg-gradient-to-br from-amber-300/[0.075] to-emerald-300/[0.025] p-4">
                            <div className="mb-2 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-amber-300">
                              <AlertCircle size={13} /> Information Gaps
                            </div>
                            <ul className="list-disc space-y-1.5 pl-4 text-[11px] leading-relaxed text-zinc-300 marker:text-amber-300">
                              {brief.brief.information_gaps.map(
                                (item, index) => (
                                  <li key={`${index}-${item}`}>{item}</li>
                                ),
                              )}
                            </ul>
                          </div>

                          <StudioCard title="Practical Engineering Takeaways">
                            <div className="space-y-2">
                              {brief.brief.practical_engineering_takeaways.map(
                                (item, index) => (
                                  <div
                                    key={`${index}-${item.takeaway}`}
                                    className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3"
                                  >
                                    <MarkdownContent>
                                      {item.takeaway}
                                    </MarkdownContent>
                                    <span className="mt-2 inline-block font-mono text-[8px] uppercase tracking-wider text-zinc-400">
                                      {item.basis.replaceAll("_", " ")}
                                    </span>
                                  </div>
                                ),
                              )}
                            </div>
                          </StudioCard>

                          <StudioCard title="Evidence Snippets" accent="indigo">
                            <p className="mb-3 text-[10px] leading-relaxed text-zinc-400">
                              Select an excerpt to locate its chunk or parsed
                              section in the reader.
                            </p>
                            <div className="space-y-2">
                              {brief.brief.evidence_references.map(
                                (reference, index) => (
                                  <button
                                    key={`${reference.chunk_id}-${index}`}
                                    id={`brief-evidence-${index}`}
                                    type="button"
                                    onClick={(event) =>
                                      focusEvidence(event.currentTarget.id, {
                                        chunk_id: reference.chunk_id,
                                        section_name: reference.section_name,
                                        excerpt: reference.excerpt,
                                      })
                                    }
                                    className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-left transition hover:border-cyan-500/30 hover:bg-cyan-500/15"
                                  >
                                    <span className="mb-1.5 flex flex-wrap items-center gap-1.5 font-mono text-[9px] text-cyan-300">
                                      <span className="rounded border border-cyan-500/30 px-1.5 py-0.5">
                                        {reference.section_name ??
                                          "Paper evidence"}
                                      </span>
                                      <span>{reference.chunk_id}</span>
                                    </span>
                                    <span className="block text-[10px] leading-relaxed text-zinc-400">
                                      “{reference.excerpt}”
                                    </span>
                                  </button>
                                ),
                              )}
                            </div>
                          </StudioCard>
                        </div>
                      )}
                    </div>
                  )}

                  {paper && workspaceTab === "chat" && !user && (
                    <div className="chat-welcome">
                      <Sparkles size={24} />
                      <p className="text-sm text-zinc-200">
                        Sign in to ask this paper a question.
                      </p>
                      <p className="mt-2 text-xs text-zinc-400">
                        The paper, results, equations, and reader remain public.
                      </p>
                      <SignInButton mode="modal">
                        <button
                          type="button"
                          className="focus-ring mt-4 rounded-md border border-cyan-500/30 bg-cyan-500/15 px-4 py-2 text-xs text-cyan-300"
                        >
                          Sign in to Ask AI
                        </button>
                      </SignInButton>
                    </div>
                  )}
                  {paper && workspaceTab === "chat" && user && (
                    <div className="chat-thread">
                      <div className="mb-4 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-[10px] leading-relaxed text-zinc-400">
                        Answers use passages from arXiv paper{" "}
                        <span className="font-mono text-zinc-300">
                          {arxivId}
                        </span>
                        .
                      </div>
                      {askTurns.length === 0 && (
                        <div className="mb-5 grid gap-2">
                          <div className="text-[10px] font-mono uppercase tracking-[0.13em] text-zinc-400">
                            Start with a question
                          </div>
                          {[
                            "What problem does this solve and what are the key results?",
                            "What datasets, baselines, and metrics were evaluated?",
                            "What limitations or failure modes do the authors note?",
                          ].map((prompt) => (
                            <button
                              type="button"
                              key={prompt}
                              onClick={() => void submitQuestion(prompt)}
                              disabled={askLoading}
                              className="focus-ring w-full rounded-lg border border-zinc-800 bg-zinc-950/60 p-2.5 text-left text-[10px] leading-relaxed text-zinc-400 transition hover:border-zinc-700 hover:text-zinc-300 disabled:opacity-50"
                            >
                              {prompt}
                            </button>
                          ))}
                        </div>
                      )}

                      <div className="chat-turns space-y-4">
                        {askTurns.map((turn) => (
                          <article key={turn.id} className="space-y-3">
                            <div className="ml-auto max-w-[92%] rounded-xl rounded-tr-sm border border-zinc-700/70 bg-zinc-800/60 px-3 py-2.5 text-[11px] leading-relaxed text-zinc-200">
                              {turn.question}
                            </div>
                            {turn.error && (
                              <ErrorBanner
                                title="Paper question failed"
                                message={turn.error}
                                onRetry={() =>
                                  void retryQuestion(turn.id, turn.question)
                                }
                                retryLabel="Retry question"
                              />
                            )}
                            {turn.error && turn.needsCredits && <Link href="/pricing" className="text-cyan-300 underline">Buy credits</Link>}
                            {turn.response && (
                              <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3.5">
                                <div className="mb-2 flex justify-end">
                                  <CopyButton
                                    text={turn.response.answer}
                                    label="Copy answer"
                                    className="p-1.5 text-[10px]"
                                  />
                                </div>
                                <MarkdownContent className="text-[11px]">
                                  {turn.response.answer}
                                </MarkdownContent>
                                {turn.response.evidence.length > 0 && (
                                  <div className="mt-4 border-t border-zinc-800 pt-3">
                                    <div className="mb-2 text-[9px] font-mono uppercase tracking-wider text-zinc-400">
                                      Evidence · {turn.response.chunks_used}{" "}
                                      chunks
                                    </div>
                                    <div className="flex flex-wrap gap-1.5">
                                      {turn.response.evidence.map(
                                        (item, index) => (
                                          <button
                                            type="button"
                                            key={
                                              item.chunk_id ??
                                              `${index}-${item.excerpt}`
                                            }
                                            id={`answer-${turn.id}-evidence-${index}`}
                                            onClick={(event) =>
                                              focusEvidence(
                                                event.currentTarget.id,
                                                {
                                                  chunk_id: item.chunk_id,
                                                  chunk_index: item.chunk_index,
                                                  section_title:
                                                    item.section_title,
                                                  excerpt: item.excerpt,
                                                },
                                              )
                                            }
                                            title={item.excerpt}
                                            className="focus-ring inline-flex items-center gap-1 rounded-md border border-cyan-500/30 bg-cyan-500/15 px-2 py-1 font-mono text-[9px] text-cyan-300 hover:border-cyan-500/30"
                                          >
                                            <FileText size={10} />
                                            {item.chunk_index !== null &&
                                            item.chunk_index !== undefined
                                              ? `Chunk ${String(item.chunk_index).padStart(2, "0")}`
                                              : (item.chunk_id ??
                                                `Evidence ${index + 1}`)}
                                            {item.section_title
                                              ? ` · ${item.section_title}`
                                              : ""}
                                          </button>
                                        ),
                                      )}
                                    </div>
                                  </div>
                                )}
                              </div>
                            )}
                          </article>
                        ))}
                        {askLoading && (
                          <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3.5">
                            <ProgressList
                              steps={[
                                {
                                  label: "Retrieving chunks from this paper",
                                  state: "active",
                                },
                                {
                                  label: "Drafting an evidence-grounded answer",
                                  state: "pending",
                                },
                              ]}
                            />
                          </div>
                        )}
                        <div ref={askEndRef} />
                      </div>

                      <form
                        onSubmit={(event) => {
                          event.preventDefault();
                          void submitQuestion();
                        }}
                        className="mt-3 flex items-end gap-2 rounded-xl border border-zinc-800 bg-[var(--surface-raised)] p-2 transition focus-within:border-zinc-700"
                      >
                        <label htmlFor="paper-question" className="sr-only">
                          Ask this paper
                        </label>
                        <textarea
                          id="paper-question"
                          rows={1}
                          value={askInput}
                          onChange={(event) => setAskInput(event.target.value)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter" && !event.shiftKey) {
                              event.preventDefault();
                              void submitQuestion();
                            }
                          }}
                          disabled={askLoading}
                          placeholder="Ask a question about this paper..."
                          className="max-h-28 min-h-8 flex-1 resize-y bg-transparent px-2 py-1.5 text-[11px] leading-relaxed text-zinc-200 outline-none placeholder:text-zinc-400 disabled:opacity-50"
                        />
                        <button
                          type="submit"
                          disabled={!askInput.trim() || askLoading}
                          aria-label="Submit paper question"
                          className="focus-ring flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-300 text-indigo-950 hover:bg-indigo-200 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-400"
                        >
                          {askLoading ? (
                            <Loader2 size={13} className="animate-spin" />
                          ) : (
                            <ArrowUpRight size={14} />
                          )}
                        </button>
                      </form>
                    </div>
                  )}

                  {paper && workspaceTab === "related" && (
                    <div>
                      <div className="mb-4 rounded-xl border border-cyan-500/30 bg-cyan-500/15 p-3.5">
                        <div className="mb-1 flex items-center gap-2 text-[11px] font-medium text-zinc-200">
                          <Search size={13} className="text-indigo-200" />
                          Related across the corpus
                        </div>
                        <p className="text-[10px] leading-relaxed text-zinc-400">
                          Hybrid search uses this paper&apos;s title and
                          abstract to find semantically similar indexed papers.
                        </p>
                      </div>
                      {relatedLoading ? (
                        <div className="rounded-xl border border-zinc-800 bg-zinc-900/80 text-zinc-100 p-4">
                          <ProgressList
                            steps={[
                              {
                                label: "Embedding title and abstract query",
                                state: "active",
                              },
                              {
                                label: "Searching the indexed paper corpus",
                                state: "pending",
                              },
                              {
                                label: "Filtering current paper from matches",
                                state: "pending",
                              },
                            ]}
                          />
                        </div>
                      ) : relatedError ? (
                        <ErrorBanner
                          title="Related papers could not be loaded"
                          message={relatedError}
                          onRetry={() => {
                            if (paper) void loadRelated(paper);
                          }}
                          retryLabel="Retry related search"
                        />
                      ) : relatedHits.length > 0 ? (
                        <div className="space-y-3">
                          {relatedHits.map((hit, index) => (
                            <PaperCard
                              key={hit.arxiv_id}
                              index={index}
                              paper={{
                                arxiv_id: hit.arxiv_id,
                                title: hit.title,
                                abstract:
                                  hit.abstract ?? hit.chunk_text ?? undefined,
                                authors: hit.authors ?? undefined,
                                published_date: hit.published_date ?? undefined,
                                pdf_url: hit.pdf_url,
                                score: hit.score,
                              }}
                            />
                          ))}
                        </div>
                      ) : (
                        <div className="rounded-xl border border-dashed border-zinc-800 px-4 py-8 text-center">
                          <Search size={17} className="mx-auto text-zinc-400" />
                          <p className="mt-2 text-xs text-zinc-400">
                            No related corpus papers were returned.
                          </p>
                          <button
                            type="button"
                            onClick={() => {
                              if (paper) void loadRelated(paper);
                            }}
                            className="mt-2 text-[10px] text-cyan-300 hover:text-cyan-300"
                          >
                            Retry search
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {pipelinePhase === "preparing" && (
                  <div className="border-t border-zinc-800 bg-zinc-950/60 px-5 py-3 sm:px-6">
                    <ProgressList steps={preparationSteps} />
                  </div>
                )}
              </section>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function StudioCard({
  title,
  accent = "zinc",
  children,
}: Readonly<{
  title: string;
  accent?: "zinc" | "emerald" | "amber" | "indigo";
  children: React.ReactNode;
}>) {
  const accentText = {
    zinc: "text-zinc-400",
    emerald: "text-emerald-300",
    amber: "text-amber-300",
    indigo: "text-cyan-300",
  }[accent];
  return (
    <section className="rounded-xl border border-zinc-800 bg-zinc-950/35 p-3.5">
      <h3
        className={`mb-2 font-mono text-[9px] uppercase tracking-[0.14em] ${accentText}`}
      >
        {title}
      </h3>
      <div className="text-[11px] leading-relaxed text-zinc-400">
        {children}
      </div>
    </section>
  );
}

function InsightsFallback({
  notFound,
  error,
  generating,
  onGenerate,
  onRetry,
}: Readonly<{
  notFound: boolean;
  error: string | null;
  generating: boolean;
  onGenerate: () => void;
  onRetry: () => void;
}>) {
  return (
    <div className="rounded-xl border border-dashed border-zinc-800 bg-zinc-950/60 px-4 py-6 text-center">
      {generating ? (
        <Loader2 size={16} className="mx-auto animate-spin text-cyan-300" />
      ) : (
        <Sparkles size={16} className="mx-auto text-zinc-400" />
      )}
      <p className="mt-2 text-[11px] font-medium text-zinc-300">
        {generating
          ? "Generating paper insights..."
          : notFound
            ? "No summary yet."
            : "Paper insights could not be loaded."}
      </p>
      {error && (
        <p
          role="alert"
          className="mx-auto mt-1 max-w-md text-[10px] text-rose-300"
        >
          {error}
        </p>
      )}
      <button
        type="button"
        disabled={generating}
        onClick={notFound || !error ? onGenerate : onRetry}
        className="focus-ring mt-3 inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-[10px] font-medium text-zinc-200 transition hover:border-zinc-600 hover:bg-zinc-800 disabled:cursor-wait disabled:opacity-60"
      >
        {generating && <Loader2 size={12} className="animate-spin" />}
        {generating
          ? "Generating..."
          : notFound || !error
            ? "Generate summary"
            : "Retry loading insights"}
      </button>
    </div>
  );
}
