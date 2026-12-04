"use client";

import {
  ArrowUp,
  Bot,
  BrainCircuit,
  Check,
  ChevronDown,
  CircleHelp,
  Loader2,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CopyButton } from "@/components/copy-button";
import { MarkdownContent } from "@/components/markdown-content";
import { ErrorBanner, ProgressList } from "@/components/request-status";
import {
  ApiError,
  askAgentic,
  streamAsk,
  submitFeedback,
  type StreamEvent,
} from "@/lib/api";

type Mode = "stream" | "agentic";
interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources: string[];
  reasoningSteps: string[];
  traceId: string | null;
  question?: string;
  mode?: Mode;
  pending?: boolean;
  error?: string;
  feedback?: -1 | 1;
  feedbackMessage?: string;
}

const suggestions = [
  "How do researchers evaluate retrieval-augmented generation?",
  "What are recent approaches to efficient language model inference?",
  "Compare methods for grounding LLM answers in scientific papers",
];

function sourceLabel(source: string): string {
  try {
    const url = new URL(source);
    const match = url.pathname.match(/(\d{4}\.\d{4,5}(?:v\d+)?)/);
    return match?.[1] ?? url.hostname.replace(/^www\./, "");
  } catch {
    return source.length > 32 ? `${source.slice(0, 29)}...` : source;
  }
}

function sourcePaperId(source: string): string | null {
  try {
    return new URL(source).pathname.match(/(\d{4}\.\d{4,5}(?:v\d+)?)/)?.[1] ?? null;
  } catch {
    return null;
  }
}

function explainError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : "The request failed.";
}

export default function CopilotPage() {
  const [mode, setMode] = useState<Mode>("stream");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedbackBusy, setFeedbackBusy] = useState<string | null>(null);
  const [feedbackNotice, setFeedbackNotice] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const busyRef = useRef(false);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  async function runAnswer(
    question: string,
    assistantId: string,
    requestMode: Mode,
  ) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    const updateAssistant = (update: (message: ChatMessage) => ChatMessage) => {
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantId ? update(message) : message,
        ),
      );
    };

    updateAssistant((message) => ({
      ...message,
      content: "",
      sources: [],
      reasoningSteps: [],
      traceId: null,
      error: undefined,
      pending: true,
    }));
    try {
      if (requestMode === "stream") {
        for await (const event of streamAsk({
          query: question,
          top_k: 5,
          use_hybrid: true,
        })) {
          updateAssistant((message) => applyStreamEvent(message, event));
        }
        updateAssistant((message) => ({ ...message, pending: false }));
      } else {
        const response = await askAgentic({
          query: question,
          top_k: 5,
          use_hybrid: true,
        });
        updateAssistant((message) => ({
          ...message,
          content: response.answer,
          sources: response.sources,
          reasoningSteps: response.reasoning_steps,
          traceId: response.trace_id,
          pending: false,
        }));
      }
    } catch (error) {
      updateAssistant((message) => ({
        ...message,
        error: explainError(error),
        pending: false,
      }));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  async function sendQuestion(question = input) {
    const normalized = question.trim();
    if (!normalized || busyRef.current) return;
    const userId = `user-${Date.now()}`;
    const assistantId = `assistant-${Date.now()}`;
    const requestMode = mode;
    setInput("");
    setFeedbackNotice(null);
    setMessages((current) => [
      ...current,
      {
        id: userId,
        role: "user",
        content: normalized,
        sources: [],
        reasoningSteps: [],
        traceId: null,
      },
      {
        id: assistantId,
        role: "assistant",
        content: "",
        sources: [],
        reasoningSteps: [],
        traceId: null,
        question: normalized,
        mode: requestMode,
        pending: true,
      },
    ]);
    await runAnswer(normalized, assistantId, requestMode);
  }

  async function rateAnswer(message: ChatMessage, score: -1 | 1) {
    if (!message.traceId) {
      setFeedbackNotice("Feedback is available when a Langfuse trace is returned.");
      return;
    }
    setFeedbackBusy(message.id);
    setFeedbackNotice(null);
    try {
      const response = await submitFeedback({
        trace_id: message.traceId,
        score,
      });
      setMessages((current) =>
        current.map((item) =>
          item.id === message.id
            ? {
                ...item,
                feedback: score,
                feedbackMessage: response.message,
              }
            : item,
        ),
      );
      setFeedbackNotice(response.message);
    } catch (error) {
      setFeedbackNotice(explainError(error));
    } finally {
      setFeedbackBusy(null);
    }
  }

  return (
    <div className="mx-auto flex min-h-[calc(100vh-126px)] max-w-[1050px] flex-col">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-2 flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-indigo-300/75">
            <BrainCircuit size={13} /> Evidence-grounded assistant
          </div>
          <h1 className="text-2xl font-semibold tracking-[-0.035em] text-zinc-100 sm:text-[30px]">
            Research Copilot
          </h1>
          <p className="mt-2 text-sm text-zinc-500">
            Ask across your indexed library. Every answer comes with source links.
          </p>
        </div>
        <div className="flex items-center rounded-lg border border-zinc-800/80 bg-zinc-950/60 p-1">
          <button
            type="button"
            onClick={() => setMode("stream")}
            disabled={busy}
            className={`focus-ring inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-[11px] transition ${
              mode === "stream"
                ? "bg-zinc-800 text-zinc-100"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            <Zap size={12} /> Stream
          </button>
          <button
            type="button"
            onClick={() => setMode("agentic")}
            disabled={busy}
            className={`focus-ring inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-[11px] transition ${
              mode === "agentic"
                ? "bg-zinc-800 text-zinc-100"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            <BrainCircuit size={12} /> Agentic
          </button>
        </div>
      </header>

      <div className="surface-card flex min-h-[560px] flex-1 flex-col overflow-hidden rounded-2xl">
        <div className="flex items-center justify-between border-b border-zinc-800/70 px-5 py-3">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="flex h-6 w-6 items-center justify-center rounded-md bg-indigo-400/10 text-indigo-200">
              <Sparkles size={13} />
            </span>
            Curator
            <span className="rounded border border-zinc-800 px-1.5 py-0.5 font-mono text-[9px] text-zinc-600">
              {mode === "stream" ? "LIVE STREAM" : "LANGGRAPH AGENT"}
            </span>
          </div>
          <span className="hidden items-center gap-1.5 text-[10px] text-zinc-600 sm:flex">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400/80" />
            Answers grounded in retrieved papers
          </span>
        </div>

        <div className="scrollbar-thin flex-1 space-y-6 overflow-y-auto px-4 py-6 sm:px-7">
          {messages.length === 0 ? (
            <div className="flex min-h-[390px] flex-col items-center justify-center text-center">
              <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-indigo-400/15 bg-indigo-400/[0.06] text-indigo-200">
                <Bot size={23} />
              </div>
              <h2 className="text-lg font-medium tracking-tight text-zinc-200">
                What are you researching?
              </h2>
              <p className="mt-2 max-w-[430px] text-xs leading-relaxed text-zinc-600">
                Ask a question about the indexed research library. Choose Stream
                for a token-by-token answer or Agentic for visible retrieval
                reasoning.
              </p>
              <div className="mt-6 grid w-full max-w-[650px] gap-2 sm:grid-cols-3">
                {suggestions.map((suggestion) => (
                  <button
                    type="button"
                    key={suggestion}
                    onClick={() => void sendQuestion(suggestion)}
                    disabled={busy}
                    className="rounded-xl border border-zinc-800/80 bg-zinc-900/35 p-3 text-left text-[11px] leading-relaxed text-zinc-500 transition hover:border-zinc-700 hover:bg-zinc-900/70 hover:text-zinc-300"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((message) => (
              <article
                key={message.id}
                className={`flex gap-3 ${message.role === "user" ? "justify-end" : ""}`}
              >
                {message.role === "assistant" && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-indigo-400/15 bg-indigo-400/[0.07] text-indigo-200">
                    <Sparkles size={14} />
                  </div>
                )}
                <div
                  className={`min-w-0 ${
                    message.role === "user"
                      ? "max-w-[82%] rounded-2xl rounded-tr-md border border-zinc-700/70 bg-zinc-800/70 px-4 py-3"
                      : "flex-1 pt-1"
                  }`}
                >
                  {message.role === "user" ? (
                    <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-zinc-200">
                      {message.content}
                    </p>
                  ) : (
                    <>
                      {message.content && (
                        <div className="max-w-prose">
                          <div className="mb-1 flex justify-end">
                            <CopyButton
                              text={message.content}
                              label="Copy answer"
                              className="p-1.5 text-[10px]"
                            />
                          </div>
                          <MarkdownContent className="text-[13px]">
                            {message.content}
                          </MarkdownContent>
                        </div>
                      )}

                      {message.pending && (
                        <div className="mt-3 rounded-lg border border-zinc-800/70 bg-zinc-950/40 p-3">
                          <ProgressList
                            steps={
                              message.mode === "agentic"
                                ? [
                                    {
                                      label: "Running agentic retrieval over the paper corpus",
                                      state: "active",
                                    },
                                    {
                                      label: "Preparing an evidence-grounded answer",
                                      state: "pending",
                                    },
                                  ]
                                : [
                                    {
                                      label: "Searching the indexed research library",
                                      state: message.sources.length
                                        ? "complete"
                                        : "active",
                                    },
                                    {
                                      label: "Streaming answer from retrieved evidence",
                                      state: message.content
                                        ? "active"
                                        : "pending",
                                    },
                                  ]
                            }
                          />
                        </div>
                      )}
                      {message.error && (
                        <div className="mt-3">
                          <ErrorBanner
                            title="Answer generation failed"
                            message={message.error}
                            onRetry={
                              message.question && message.mode
                                ? () => {
                                    if (message.question && message.mode) {
                                      void runAnswer(
                                        message.question,
                                        message.id,
                                        message.mode,
                                      );
                                    }
                                  }
                                : undefined
                            }
                            retryLabel="Retry answer"
                          />
                        </div>
                      )}
                      {!message.pending &&
                        !message.error &&
                        !message.content && (
                          <div className="py-1 text-xs text-zinc-500">
                            No answer returned.
                          </div>
                        )}
                      {message.pending && message.content && (
                        <span className="ml-1 inline-block h-4 w-1 animate-pulse bg-indigo-300/80 align-middle" />
                      )}

                      {message.reasoningSteps.length > 0 && (
                        <details className="mt-4 rounded-lg border border-zinc-800/70 bg-zinc-950/40">
                          <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-[11px] text-zinc-500">
                            <ChevronDown size={13} />
                            Agent reasoning · {message.reasoningSteps.length} steps
                          </summary>
                          <ol className="space-y-2 border-t border-zinc-800/70 px-4 py-3">
                            {message.reasoningSteps.map((step, index) => (
                              <li
                                key={`${index}-${step}`}
                                className="flex gap-2 text-[11px] leading-relaxed text-zinc-500"
                              >
                                <span className="font-mono text-indigo-300/60">
                                  {String(index + 1).padStart(2, "0")}
                                </span>
                                {step}
                              </li>
                            ))}
                          </ol>
                        </details>
                      )}

                      {message.sources.length > 0 && (
                        <div className="mt-4 flex flex-wrap items-center gap-1.5">
                          <span className="mr-1 text-[10px] text-zinc-600">Sources</span>
                          {message.sources.map((source) => {
                            const id = sourcePaperId(source);
                            return id ? (
                              <Link
                                key={source}
                                href={`/papers/${encodeURIComponent(id)}`}
                                title={source}
                                className="focus-ring rounded-md border border-zinc-800 bg-zinc-900/70 px-2 py-1 font-mono text-[10px] text-indigo-200/80 transition hover:border-indigo-400/25 hover:text-indigo-100"
                              >
                                {sourceLabel(source)}
                              </Link>
                            ) : (
                              <a
                                key={source}
                                href={source}
                                target="_blank"
                                rel="noreferrer"
                                className="rounded-md border border-zinc-800 bg-zinc-900/70 px-2 py-1 font-mono text-[10px] text-indigo-200/80 hover:border-indigo-400/25"
                              >
                                {sourceLabel(source)}
                              </a>
                            );
                          })}
                        </div>
                      )}

                      {!message.pending && message.traceId && (
                        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-zinc-800/60 pt-3">
                          <span className="text-[10px] text-zinc-600">
                            Helpful?
                          </span>
                          {([-1, 1] as const).map((score) => (
                            <button
                              key={score}
                              type="button"
                              aria-label={score === 1 ? "Helpful answer" : "Not helpful"}
                              disabled={feedbackBusy === message.id}
                              onClick={() => void rateAnswer(message, score)}
                              className={`focus-ring rounded-md p-1.5 transition ${
                                message.feedback === score
                                  ? "bg-emerald-400/10 text-emerald-200"
                                  : "text-zinc-600 hover:bg-zinc-800 hover:text-zinc-300"
                              }`}
                            >
                              {feedbackBusy === message.id ? (
                                <Loader2 size={13} className="animate-spin" />
                              ) : score === 1 ? (
                                <ThumbsUp size={13} />
                              ) : (
                                <ThumbsDown size={13} />
                              )}
                            </button>
                          ))}
                          <span className="font-mono text-[9px] text-zinc-700">
                            {message.traceId.slice(0, 10)}
                          </span>
                          {message.feedbackMessage && (
                            <span className="flex items-center gap-1 text-[10px] text-emerald-300/70">
                              <Check size={11} /> {message.feedbackMessage}
                            </span>
                          )}
                        </div>
                      )}
                    </>
                  )}
                </div>
                {message.role === "user" && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-zinc-700 bg-zinc-800 text-[10px] font-medium text-zinc-400">
                    YOU
                  </div>
                )}
              </article>
            ))
          )}
          <div ref={endRef} />
        </div>

        <div className="border-t border-zinc-800/70 bg-zinc-950/40 p-4 sm:px-6 sm:py-5">
          {feedbackNotice && (
            <div className="mb-2 flex items-center gap-1.5 text-[10px] text-zinc-500">
              <CircleHelp size={12} /> {feedbackNotice}
              <button
                type="button"
                aria-label="Dismiss feedback message"
                onClick={() => setFeedbackNotice(null)}
                className="ml-auto text-zinc-600 hover:text-zinc-300"
              >
                ×
              </button>
            </div>
          )}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void sendQuestion();
            }}
            className="flex items-end gap-3 rounded-xl border border-zinc-800 bg-[#111113] p-2.5 transition focus-within:border-zinc-700"
          >
            <label htmlFor="copilot-input" className="sr-only">
              Ask a research question
            </label>
            <textarea
              id="copilot-input"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void sendQuestion();
                }
              }}
              disabled={busy}
              rows={1}
              placeholder="Ask a question about research..."
              className="max-h-32 min-h-9 flex-1 resize-y bg-transparent px-2 py-2 text-xs leading-relaxed text-zinc-200 outline-none placeholder:text-zinc-600 disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={!input.trim() || busy}
              aria-label="Send question"
              className="focus-ring flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-400 text-indigo-950 transition hover:bg-indigo-300 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-600"
            >
              {busy ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <ArrowUp size={16} />
              )}
            </button>
          </form>
          <p className="mt-2 text-center text-[9px] text-zinc-700">
            Curator answers from retrieved paper evidence; verify important claims against the source.
          </p>
        </div>
      </div>
    </div>
  );
}

function applyStreamEvent(
  message: ChatMessage,
  event: StreamEvent,
): ChatMessage {
  if ("done" in event && event.done) {
    return {
      ...message,
      content: message.content || event.answer,
      sources: event.sources ?? message.sources,
      pending: false,
    };
  }
  if ("chunks_used" in event) {
    return { ...message, sources: event.sources };
  }
  if ("chunk" in event) {
    return { ...message, content: message.content + event.chunk };
  }
  if ("error" in event) {
    return {
      ...message,
      error: event.error,
      pending: false,
    };
  }
  return message;
}
