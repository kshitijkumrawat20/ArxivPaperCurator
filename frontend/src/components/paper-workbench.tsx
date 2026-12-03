"use client";

import {
  AlertCircle,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronRight,
  FileText,
  Loader2,
  MessageSquareText,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  ApiError,
  askAboutPaper,
  getDeepDive,
  getPaper,
  preparePaper,
  type DeepDiveResponse,
  type PaperAskResponse,
  type PaperPreparationResponse,
  type PaperPreview,
  type PaperResponse,
} from "@/lib/api";
import { usePaperWorkbench } from "@/components/workbench-context";

type Tab = "overview" | "deep-dive" | "ask";

function messageFrom(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail;
    if (typeof detail === "object" && detail !== null && "detail" in detail) {
      return String((detail as { detail: unknown }).detail);
    }
    return error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

function PaperMeta({ paper }: Readonly<{ paper: PaperPreview }>) {
  const authors = paper.authors
    ? Array.isArray(paper.authors)
      ? paper.authors.join(", ")
      : paper.authors
    : "Unknown authors";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {(paper.categories ?? []).map((category) => (
          <span
            key={category}
            className="rounded-md border border-zinc-800 bg-zinc-900/80 px-2 py-1 font-mono text-[10px] text-zinc-500"
          >
            {category}
          </span>
        ))}
      </div>
      <p className="text-xs leading-relaxed text-zinc-500">{authors}</p>
      <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-zinc-600">
        <span>{paper.arxiv_id}</span>
        {paper.published_date && <span>{paper.published_date.slice(0, 10)}</span>}
      </div>
    </div>
  );
}

function BriefSection({
  title,
  children,
}: Readonly<{ title: string; children: React.ReactNode }>) {
  return (
    <section className="border-t border-zinc-800/70 pt-4">
      <h3 className="mb-2 font-mono text-[10px] uppercase tracking-[0.16em] text-zinc-500">
        {title}
      </h3>
      <div className="text-[13px] leading-[1.8] text-zinc-300">{children}</div>
    </section>
  );
}

export function PaperWorkbench() {
  const { paper, closePaper } = usePaperWorkbench();
  const [detail, setDetail] = useState<PaperResponse | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [preparation, setPreparation] =
    useState<PaperPreparationResponse | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [deepDive, setDeepDive] = useState<DeepDiveResponse | null>(null);
  const [generating, setGenerating] = useState(false);
  const [deepDiveError, setDeepDiveError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<PaperAskResponse | null>(null);
  const [askError, setAskError] = useState<string | null>(null);

  useEffect(() => {
    if (!paper) return;
    setDetail(null);
    setDetailError(null);
    setTab("overview");
    setPreparation(null);
    setDeepDive(null);
    setDeepDiveError(null);
    setQuestion("");
    setAnswer(null);
    setAskError(null);
    void getPaper(paper.arxiv_id)
      .then(setDetail)
      .catch((error: unknown) => setDetailError(messageFrom(error)));
  }, [paper]);

  useEffect(() => {
    if (!paper) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") closePaper();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [paper, closePaper]);

  if (!paper) return null;

  const paperId = paper.arxiv_id;

  async function onPrepare() {
    setPreparing(true);
    setDetailError(null);
    try {
      const result = await preparePaper(paperId);
      setPreparation(result);
    } catch (error) {
      setDetailError(messageFrom(error));
    } finally {
      setPreparing(false);
    }
  }

  async function onDeepDive() {
    setGenerating(true);
    setDeepDiveError(null);
    try {
      setDeepDive(await getDeepDive(paperId));
    } catch (error) {
      setDeepDiveError(messageFrom(error));
    } finally {
      setGenerating(false);
    }
  }

  async function onAsk(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    setAskError(null);
    try {
      setAnswer(
        await askAboutPaper(paperId, {
          query: question.trim(),
          top_k: 3,
          use_hybrid: true,
        }),
      );
    } catch (error) {
      setAskError(messageFrom(error));
    } finally {
      setAsking(false);
    }
  }

  const prepared = preparation?.indexed === true;
  const synopsis = detail?.abstract ?? paper.abstract_excerpt ?? paper.abstract;
  const tabs: Array<{ key: Tab; label: string; icon: typeof FileText }> = [
    { key: "overview", label: "Overview", icon: FileText },
    { key: "deep-dive", label: "Deep Dive", icon: Sparkles },
    { key: "ask", label: "Ask paper", icon: MessageSquareText },
  ];

  return (
    <div
      className="fixed inset-0 z-40 bg-black/65 backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) closePaper();
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Paper workbench: ${paper.title}`}
        className="scrollbar-thin absolute inset-y-0 right-0 flex w-full max-w-[720px] flex-col overflow-y-auto border-l border-zinc-800/80 bg-[#0d0d10] shadow-2xl shadow-black/60"
      >
        <div className="sticky top-0 z-10 border-b border-zinc-800/80 bg-[#0d0d10]/95 px-6 py-4 backdrop-blur-xl sm:px-8">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-zinc-500">
              <BookOpen size={13} className="text-indigo-300" />
              Paper workbench
            </div>
            <button
              type="button"
              onClick={closePaper}
              aria-label="Close paper workbench"
              className="focus-ring rounded-lg p-2 text-zinc-500 hover:bg-zinc-800 hover:text-zinc-100"
            >
              <X size={17} />
            </button>
          </div>
          <h2 className="mb-2 text-lg font-semibold leading-7 tracking-[-0.02em] text-zinc-100">
            {paper.title}
          </h2>
          <PaperMeta paper={paper} />
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void onPrepare()}
              disabled={preparing}
              className="focus-ring inline-flex items-center gap-2 rounded-lg border border-emerald-400/20 bg-emerald-400/[0.08] px-3 py-2 text-[11px] font-medium text-emerald-200 transition hover:bg-emerald-400/[0.14] disabled:cursor-wait disabled:opacity-60"
            >
              {preparing ? (
                <Loader2 size={13} className="animate-spin" />
              ) : prepared ? (
                <Check size={13} />
              ) : (
                <Sparkles size={13} />
              )}
              {preparing
                ? "Preparing paper..."
                : prepared
                  ? `Prepared · ${preparation?.chunks_indexed ?? 0} chunks`
                  : "Prepare full text"}
            </button>
            {(paper.pdf_url || paper.source_url) && (
              <a
                href={paper.pdf_url ?? paper.source_url ?? undefined}
                target="_blank"
                rel="noreferrer"
                className="focus-ring inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 px-3 py-2 text-[11px] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
              >
                Open paper <ArrowUpRight size={12} />
              </a>
            )}
          </div>
        </div>

        <div className="flex border-b border-zinc-800/80 px-6 sm:px-8">
          {tabs.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`focus-ring flex items-center gap-2 border-b-2 px-3 py-3 text-xs transition ${
                tab === key
                  ? "border-indigo-400 text-zinc-100"
                  : "border-transparent text-zinc-600 hover:text-zinc-300"
              }`}
            >
              <Icon size={13} />
              {label}
            </button>
          ))}
        </div>

        <div className="flex-1 px-6 py-6 sm:px-8">
          {detailError && (
            <div className="mb-5 flex gap-2 rounded-lg border border-rose-400/15 bg-rose-400/[0.06] p-3 text-xs leading-relaxed text-rose-200/80">
              <AlertCircle size={15} className="mt-0.5 shrink-0" />
              <span>{detailError}</span>
            </div>
          )}

          {tab === "overview" && (
            <div className="space-y-6">
              {detail?.pdf_processed && (
                <div className="flex items-center gap-2 text-[11px] text-emerald-300/80">
                  <Check size={13} /> PDF parsed
                  {detail.parser_used && (
                    <span className="font-mono text-zinc-600">
                      · {detail.parser_used}
                    </span>
                  )}
                </div>
              )}
              <section>
                <h3 className="mb-2 font-mono text-[10px] uppercase tracking-[0.16em] text-zinc-500">
                  Abstract
                </h3>
                <p className="text-[13px] leading-[1.85] text-zinc-300">
                  {synopsis || "No abstract is available for this paper."}
                </p>
              </section>
              <div className="rounded-xl border border-indigo-400/10 bg-indigo-400/[0.035] p-4">
                <div className="mb-2 flex items-center gap-2 text-xs font-medium text-indigo-200">
                  <Sparkles size={14} /> Start with the evidence
                </div>
                <p className="text-xs leading-relaxed text-zinc-500">
                  Prepare the full text to index paper-specific evidence. Then
                  generate a structured brief or ask grounded questions about
                  this paper.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    if (prepared) setTab("deep-dive");
                    else void onPrepare();
                  }}
                  className="mt-3 inline-flex items-center gap-1.5 text-[11px] font-medium text-indigo-300 hover:text-indigo-200"
                >
                  {prepared ? "Generate a brief" : "Prepare this paper"}
                  <ChevronRight size={13} />
                </button>
              </div>
            </div>
          )}

          {tab === "deep-dive" && (
            <div className="space-y-5">
              {!deepDive && (
                <div className="rounded-xl border border-zinc-800/80 bg-zinc-900/30 p-5">
                  <div className="mb-2 text-sm font-medium text-zinc-200">
                    Structured evidence brief
                  </div>
                  <p className="mb-4 text-xs leading-relaxed text-zinc-500">
                    Creates an evidence-grounded summary of contributions,
                    methods, results, caveats, and information gaps. A valid
                    cached brief is returned by the backend immediately.
                  </p>
                  <button
                    type="button"
                    onClick={() => void onDeepDive()}
                    disabled={!prepared || generating}
                    className="focus-ring inline-flex items-center gap-2 rounded-lg bg-indigo-400 px-3.5 py-2.5 text-xs font-semibold text-indigo-950 transition hover:bg-indigo-300 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500"
                  >
                    {generating ? (
                      <Loader2 size={14} className="animate-spin" />
                    ) : (
                      <Sparkles size={14} />
                    )}
                    {generating ? "Building evidence brief..." : "Generate Deep Dive"}
                  </button>
                  {!prepared && (
                    <p className="mt-3 text-[11px] text-amber-200/60">
                      Prepare and index the paper before generating a brief.
                    </p>
                  )}
                </div>
              )}
              {deepDiveError && (
                <div className="flex gap-2 rounded-lg border border-rose-400/15 bg-rose-400/[0.06] p-3 text-xs text-rose-200/80">
                  <AlertCircle size={15} className="shrink-0" />
                  {deepDiveError}
                </div>
              )}
              {deepDive && (
                <>
                  <div className="flex items-center justify-between rounded-lg border border-emerald-400/15 bg-emerald-400/[0.05] px-3 py-2.5 text-[11px] text-emerald-200/80">
                    <span>
                      {deepDive.cached ? "Cached brief" : "Generated brief"} ·{" "}
                      {deepDive.model}
                    </span>
                    <span className="font-mono">
                      {deepDive.chunks_used} evidence chunks
                    </span>
                  </div>
                  <BriefSection title="Executive summary">
                    {deepDive.brief.executive_summary}
                  </BriefSection>
                  <BriefSection title="Problem statement">
                    {deepDive.brief.problem_statement}
                  </BriefSection>
                  <BriefSection title="Key contributions">
                    <ul className="list-disc space-y-1 pl-5">
                      {deepDive.brief.key_contributions.map((item, index) => (
                        <li key={`${index}-${item}`}>{item}</li>
                      ))}
                    </ul>
                  </BriefSection>
                  <BriefSection title="Methodology">
                    {deepDive.brief.methodology}
                  </BriefSection>
                  <BriefSection title="Experimental results">
                    {deepDive.brief.experimental_results}
                  </BriefSection>
                  <BriefSection title="Implementation details">
                    {deepDive.brief.implementation_details}
                  </BriefSection>
                  <BriefSection title="Practical engineering takeaways">
                    <ul className="space-y-2">
                      {deepDive.brief.practical_engineering_takeaways.map(
                        (item, index) => (
                          <li
                            key={`${index}-${item.takeaway}`}
                            className="rounded-lg border border-zinc-800/70 bg-zinc-900/50 p-3"
                          >
                            <span>{item.takeaway}</span>
                            <span className="mt-1 block font-mono text-[9px] uppercase tracking-wider text-zinc-600">
                              {item.basis.replaceAll("_", " ")}
                            </span>
                          </li>
                        ),
                      )}
                    </ul>
                  </BriefSection>
                  <BriefSection title="Author-stated limitations">
                    <ul className="list-disc space-y-1 pl-5">
                      {deepDive.brief.author_stated_limitations.map(
                        (item, index) => (
                          <li key={`${index}-${item}`}>{item}</li>
                        ),
                      )}
                    </ul>
                  </BriefSection>
                  <BriefSection title="System-inferred caveats">
                    <ul className="list-disc space-y-1 pl-5">
                      {deepDive.brief.system_inferred_caveats.map(
                        (item, index) => (
                          <li key={`${index}-${item}`}>{item}</li>
                        ),
                      )}
                    </ul>
                  </BriefSection>
                  <BriefSection title="Information gaps">
                    <ul className="list-disc space-y-1 pl-5">
                      {deepDive.brief.information_gaps.map((item, index) => (
                        <li key={`${index}-${item}`}>{item}</li>
                      ))}
                    </ul>
                  </BriefSection>
                  <BriefSection title="Evidence references">
                    <div className="space-y-2">
                      {deepDive.brief.evidence_references.map((item) => (
                        <blockquote
                          key={item.chunk_id}
                          className="rounded-lg border-l-2 border-indigo-400/50 bg-zinc-900/60 px-3 py-2"
                        >
                          <div className="mb-1 font-mono text-[9px] text-zinc-600">
                            {item.section_name ?? "Paper"} · {item.chunk_id}
                          </div>
                          <p className="text-xs text-zinc-400">{item.excerpt}</p>
                        </blockquote>
                      ))}
                    </div>
                  </BriefSection>
                </>
              )}
            </div>
          )}

          {tab === "ask" && (
            <div>
              <div className="mb-4 rounded-lg border border-zinc-800/80 bg-zinc-900/30 p-3 text-xs leading-relaxed text-zinc-500">
                Answers are retrieved from this paper only. Prepare the paper to
                make its full text available.
              </div>
              <form onSubmit={(event) => void onAsk(event)} className="flex gap-2">
                <input
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  disabled={!prepared || asking}
                  placeholder="Ask a question about this paper..."
                  aria-label="Question about this paper"
                  className="focus-ring min-w-0 flex-1 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2.5 text-xs text-zinc-200 outline-none placeholder:text-zinc-700 disabled:opacity-50"
                />
                <button
                  type="submit"
                  disabled={!prepared || asking || !question.trim()}
                  aria-label="Ask question"
                  className="focus-ring flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-400 text-indigo-950 transition hover:bg-indigo-300 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-600"
                >
                  {asking ? (
                    <Loader2 size={15} className="animate-spin" />
                  ) : (
                    <MessageSquareText size={15} />
                  )}
                </button>
              </form>
              {!prepared && (
                <button
                  type="button"
                  onClick={() => void onPrepare()}
                  disabled={preparing}
                  className="mt-3 text-[11px] text-indigo-300 hover:text-indigo-200 disabled:opacity-50"
                >
                  {preparing ? "Preparing..." : "Prepare paper to enable Q&A"}
                </button>
              )}
              {askError && (
                <p className="mt-4 rounded-lg border border-rose-400/15 bg-rose-400/[0.06] p-3 text-xs text-rose-200/80">
                  {askError}
                </p>
              )}
              {answer && (
                <div className="mt-5 space-y-4">
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 text-[13px] leading-[1.8] text-zinc-300">
                    {answer.answer}
                  </div>
                  {answer.evidence.length > 0 && (
                    <div>
                      <h3 className="mb-2 font-mono text-[10px] uppercase tracking-[0.16em] text-zinc-500">
                        Evidence · {answer.chunks_used} chunks
                      </h3>
                      <div className="space-y-2">
                        {answer.evidence.map((item, index) => (
                          <blockquote
                            key={item.chunk_id ?? `${index}-${item.excerpt}`}
                            className="rounded-lg border-l-2 border-emerald-400/40 bg-zinc-900/50 px-3 py-2.5 text-xs leading-relaxed text-zinc-500"
                          >
                            {item.section_title && (
                              <span className="mb-1 block font-mono text-[9px] text-zinc-600">
                                {item.section_title}
                              </span>
                            )}
                            {item.excerpt}
                          </blockquote>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
