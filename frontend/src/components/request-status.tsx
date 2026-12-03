"use client";

import { AlertCircle, Check, Loader2, RefreshCw } from "lucide-react";

export type ProgressState = "complete" | "active" | "pending";

export function ProgressList({
  steps,
}: Readonly<{ steps: Array<{ label: string; state: ProgressState }> }>) {
  return (
    <ol className="space-y-2.5">
      {steps.map((step, index) => (
        <li key={step.label} className="flex items-center gap-2.5">
          <span
            className={`flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full border ${
              step.state === "complete"
                ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                : step.state === "active"
                  ? "border-indigo-300/40 bg-indigo-300/10 text-indigo-200"
                  : "border-zinc-800 text-zinc-700"
            }`}
          >
            {step.state === "complete" ? (
              <Check size={11} />
            ) : step.state === "active" ? (
              <Loader2 size={11} className="animate-spin" />
            ) : (
              <span className="font-mono text-[8px]">{index + 1}</span>
            )}
          </span>
          <span
            className={`text-[11px] ${
              step.state === "active"
                ? "text-zinc-200"
                : step.state === "complete"
                  ? "text-zinc-400"
                  : "text-zinc-600"
            }`}
          >
            {step.label}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function ErrorBanner({
  title,
  message,
  onRetry,
  retryLabel = "Try again",
}: Readonly<{
  title: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}>) {
  return (
    <div className="rounded-xl border border-rose-400/20 bg-rose-400/[0.055] p-3.5">
      <div className="flex items-start gap-2.5">
        <AlertCircle size={15} className="mt-0.5 shrink-0 text-rose-300" />
        <div className="min-w-0 flex-1">
          <div className="text-xs font-medium text-rose-100">{title}</div>
          <p className="mt-1 text-[11px] leading-relaxed text-rose-100/65">
            {message}
          </p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 inline-flex items-center gap-1.5 text-[10px] font-medium text-rose-200 hover:text-white"
            >
              <RefreshCw size={11} /> {retryLabel}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
