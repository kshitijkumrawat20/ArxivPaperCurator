"use client";

import { citedSources } from "@/lib/paper-text";
import { SignInButton } from "@clerk/nextjs";
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  BrainCircuit,
  ChevronDown,
  Gauge,
  GitCompare,
  ListChecks,
  Loader2,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CopyButton } from "@/components/copy-button";
import { MarkdownContent } from "@/components/markdown-content";
import { trackEvent } from "@/lib/analytics";
import { BRAND_NAME } from "@/lib/brand";
import styles from "./copilot.module.css";
import {
  ApiError,
  isOutOfCredits,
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
  requiresSignIn?: boolean;
  needsCredits?: boolean;
  feedback?: -1 | 1;
}

const suggestions = [
  {
    label: "Evaluate",
    icon: ListChecks,
    question: "How do researchers evaluate retrieval-augmented generation?",
  },
  {
    label: "Explore",
    icon: Gauge,
    question: "Which techniques make language model inference faster?",
  },
  {
    label: "Compare",
    icon: GitCompare,
    question: "How do methods for grounding LLM answers in scientific papers differ?",
  },
];

const modes = [
  { id: "stream", label: "Stream", icon: Zap, hint: "Read the answer as it arrives." },
  { id: "agentic", label: "Agentic", icon: BrainCircuit, hint: "Review the steps used to find evidence." },
] as const;

function SourceLink({ source }: { source: string }) {
  let url: URL;
  try {
    url = new URL(source);
  } catch {
    return <span>{source}</span>;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") {
    return <span>{source}</span>;
  }
  const paperId = url.pathname.match(/(\d{4}\.\d{4,5}(?:v\d+)?)/)?.[1];
  if (paperId) {
    return (
      <Link href={`/papers/${encodeURIComponent(paperId)}`} title={source}>
        <BookOpen size={14} />
        <span>arXiv {paperId}</span>
      </Link>
    );
  }
  return (
    <a href={url.href} target="_blank" rel="noreferrer" title={source}>
      <span>{url.hostname.replace(/^www\./, "")}</span>
      <ArrowUpRight size={14} />
    </a>
  );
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
  const transcript = useRef<HTMLDivElement>(null);
  const followAnswer = useRef(true);
  const busyRef = useRef(false);
  const started = messages.length > 0;

  // Readers can scroll up to inspect sources while an answer is still arriving.
  useEffect(() => {
    const log = transcript.current;
    if (log && followAnswer.current) log.scrollTop = log.scrollHeight;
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
      requiresSignIn: false,
      needsCredits: false,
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
          sources: citedSources(response.answer, response.sources),
          reasoningSteps: response.reasoning_steps,
          traceId: response.trace_id,
          pending: false,
        }));
      }
    } catch (error) {
      updateAssistant((message) => ({
        ...message,
        error: explainError(error),
        needsCredits: isOutOfCredits(error),
        requiresSignIn: error instanceof ApiError && error.status === 401,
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
    trackEvent("copilot_query_submitted", { mode: requestMode });
    followAnswer.current = true;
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
    if (!message.traceId) return;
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

  const composer = (
    <form
      className={styles.composer}
      onSubmit={(event) => {
        event.preventDefault();
        void sendQuestion();
      }}
    >
      <label htmlFor="copilot-input" className="sr-only">Ask a research question</label>
      <textarea
        id="copilot-input"
        value={input}
        onChange={(event) => setInput(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            void sendQuestion();
          }
        }}
        rows={started ? 1 : 2}
        disabled={busy}
        placeholder={started ? "Ask another question..." : "Ask about a topic, method, or result..."}
      />
      <div className={styles.toolbar}>
        <div className={styles.modes} role="group" aria-label="Answer mode">
          {modes.map(({ id, label, icon: Icon, hint }) => (
            <button
              type="button"
              key={id}
              title={hint}
              aria-pressed={mode === id}
              disabled={busy}
              onClick={() => setMode(id)}
            >
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>
        <span className={styles.hint}>{modes.find(item => item.id === mode)?.hint}</span>
        <button type="submit" aria-label="Send question" disabled={!input.trim() || busy} className={styles.submit}>
          {busy ? <Loader2 size={18} className="animate-spin" /> : <ArrowUp size={20} />}
        </button>
      </div>
    </form>
  );

  if (!started) {
    return (
      <div className={styles.page}>
        <div className={styles.welcome}>
          <header className={styles.intro}>
            <div className={`studio-kicker ${styles.kicker}`}>
              <Sparkles size={17} /> {BRAND_NAME} Copilot
            </div>
            <h1>What are you <em>researching?</em></h1>
            <p className="studio-description">
              Ask grounded RAG questions across {BRAND_NAME}&apos;s AI research paper catalog and trace every claim back to source papers.
            </p>
          </header>
          {composer}
          <section className={styles.suggestions} aria-label="Suggested questions">
            {suggestions.map(({ label, question, icon: Icon }) => (
              <button key={label} type="button" onClick={() => void sendQuestion(question)}>
                <span className={styles.suggestionTitle}>
                  <Icon size={16} /> {label} <ArrowUpRight size={15} />
                </span>
                {question}
              </button>
            ))}
          </section>
        </div>
      </div>
    );
  }

  return (
    <div className={`${styles.page} ${styles.active}`}>
      <div
        className={`${styles.transcript} scrollbar-thin`}
        ref={transcript}
        role="region"
        aria-label="Research conversation"
        tabIndex={0}
        onScroll={event => {
          const log = event.currentTarget;
          followAnswer.current = log.scrollHeight - log.clientHeight - log.scrollTop < 64;
        }}
      >
        <div className={styles.thread}>
          <h1 className={`studio-kicker ${styles.heading}`}><Sparkles size={16} /> {BRAND_NAME} Copilot</h1>
          {messages.map(message => {
            if (message.role === "user") {
              return <h2 className={styles.question} key={message.id}>{message.content}</h2>;
            }
            const { question, mode: answerMode } = message;
            return (
              <article className={styles.answer} key={message.id} aria-label="Copilot answer">
                <div className={styles.byline}>
                  <Sparkles size={16} />
                  {message.pending ? (
                    <span role="status">
                      {answerMode === "agentic" ? "Reviewing the evidence" :
                        message.content ? "Writing the answer" :
                        message.sources.length ? "Reading source papers" : "Searching the catalog"}
                      <Loader2 size={14} className="animate-spin" />
                    </span>
                  ) : (
                    <>Answer <small>{answerMode === "agentic" ? "Agentic" : "Stream"}</small></>
                  )}
                </div>

                {!message.pending && !message.error && message.sources.length > 0 && (
                  <div className={styles.sources}>
                    <h3>Sources</h3>
                    {message.sources.map((source, index) => (
                      <SourceLink key={`${index}-${source}`} source={source} />
                    ))}
                  </div>
                )}
                {message.content && (
                  <MarkdownContent className={styles.prose}>{message.content.replace(/\[arXiv:(\d{4}\.\d{4,5}(?:v\d+)?)\](?!\()/gi, "[arXiv:$1](/papers/$1)")}</MarkdownContent>
                )}
                {message.reasoningSteps.length > 0 && (
                  <details className={styles.steps}>
                    <summary>
                      <ChevronDown size={16} />
                      Research process ({message.reasoningSteps.length} {message.reasoningSteps.length === 1 ? "step" : "steps"})
                    </summary>
                    <ol>
                      {message.reasoningSteps.map((step, index) => (
                        <li key={`${index}-${step}`}>{step}</li>
                      ))}
                    </ol>
                  </details>
                )}
                {!message.pending && (message.error || !message.content) && (
                  <div className={`studio-panel ${styles.problem}`} role="alert">
                    <p>{message.error || "Copilot returned no answer. Try asking a more specific question."}</p>
                    {message.needsCredits && <Link href="/pricing" className="text-cyan-300 underline">Buy credits</Link>}
                    {message.requiresSignIn && (
                      <SignInButton mode="modal" fallbackRedirectUrl="/copilot">
                        <button type="button">Sign in</button>
                      </SignInButton>
                    )}
                    {question && answerMode && (
                      <button type="button" disabled={busy}
                        onClick={() => void runAnswer(question, message.id, answerMode)}>
                        <RefreshCw size={14} /> Retry answer
                      </button>
                    )}
                  </div>
                )}
                {!message.pending && (message.content || message.traceId) && (
                  <div className={styles.actions}>
                    {message.content && <CopyButton text={message.content} label="Copy answer" showLabel />}
                    {message.traceId && (
                      <>
                        <span>Helpful?</span>
                        {([1, -1] as const).map(score => (
                          <button
                            key={score}
                            type="button"
                            aria-label={score === 1 ? "Helpful answer" : "Not helpful"}
                            aria-pressed={message.feedback === score}
                            disabled={feedbackBusy !== null}
                            onClick={() => void rateAnswer(message, score)}
                          >
                            {feedbackBusy === message.id ? (
                              <Loader2 size={15} className="animate-spin" />
                            ) : score === 1 ? <ThumbsUp size={15} /> : <ThumbsDown size={15} />}
                          </button>
                        ))}
                      </>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      </div>
      <footer className={styles.dock}>
        {feedbackNotice && (
          <div className={styles.notice} role="status">
            {feedbackNotice}
            <button type="button" aria-label="Dismiss feedback message" onClick={() => setFeedbackNotice(null)}>
              <X size={15} />
            </button>
          </div>
        )}
        {composer}
        <p>Check important claims against the original papers.</p>
      </footer>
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
      content: event.answer,
      sources: citedSources(event.answer, event.sources ?? []),
      pending: false,
    };
  }
  if ("chunks_used" in event) {
    return message;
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
