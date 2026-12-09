"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function CopyButton({
  text,
  label = "Copy",
  copiedLabel,
  showLabel = false,
  className = "",
}: Readonly<{
  text: string;
  label?: string;
  copiedLabel?: string;
  showLabel?: boolean;
  className?: string;
}>) {
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);
  const timeoutRef = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
    },
    [],
  );

  async function copyText() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setFailed(false);
      if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
      timeoutRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
      setFailed(true);
      if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
      timeoutRef.current = window.setTimeout(() => setFailed(false), 2400);
    }
  }

  return (
    <button
      type="button"
      onClick={() => void copyText()}
      aria-label={
        copied
          ? copiedLabel ?? `${label} copied`
          : failed
            ? `${label} failed`
            : label
      }
      title={copied ? copiedLabel ?? "Copied" : failed ? "Clipboard unavailable" : label}
      className={`focus-ring inline-flex items-center gap-1.5 rounded-md text-zinc-500 transition hover:bg-zinc-800/80 hover:text-zinc-200 ${
        copied ? "text-emerald-300" : failed ? "text-rose-300" : ""
      } ${className}`}
    >
      {copied ? <Check size={13} /> : <Copy size={13} />}
      <span className={showLabel ? "text-[9px]" : "sr-only"}>
        {copied ? copiedLabel ?? "Copied" : failed ? "Copy failed" : label}
      </span>
    </button>
  );
}
