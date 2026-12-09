"use client";

import { isValidElement, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { CopyButton } from "@/components/copy-button";

function nodeText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(nodeText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) {
    return nodeText(node.props.children);
  }
  return "";
}

export function MarkdownContent({
  children,
  className = "",
}: Readonly<{ children: string; className?: string }>) {
  return (
    <div className={`markdown-content ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore" }]]}
        components={{
          h1: ({ children: heading }) => (
            <h1 className="mb-3 mt-6 text-xl font-semibold tracking-tight text-zinc-100 first:mt-0">
              {heading}
            </h1>
          ),
          h2: ({ children: heading }) => (
            <h2 className="mb-2 mt-5 text-base font-semibold text-zinc-100 first:mt-0">
              {heading}
            </h2>
          ),
          h3: ({ children: heading }) => (
            <h3 className="mb-2 mt-4 text-sm font-semibold text-zinc-200">
              {heading}
            </h3>
          ),
          p: ({ children: paragraph }) => (
            <p className="my-3 leading-[1.85] text-zinc-300 first:mt-0 last:mb-0">
              {paragraph}
            </p>
          ),
          a: ({ href, children: link }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="font-medium text-indigo-300 underline decoration-indigo-400/30 underline-offset-4 hover:text-indigo-200"
            >
              {link}
            </a>
          ),
          ul: ({ children: list }) => (
            <ul className="my-3 list-disc space-y-1.5 pl-5 text-zinc-300 marker:text-indigo-300/70">
              {list}
            </ul>
          ),
          ol: ({ children: list }) => (
            <ol className="my-3 list-decimal space-y-1.5 pl-5 text-zinc-300 marker:font-mono marker:text-indigo-300/70">
              {list}
            </ol>
          ),
          li: ({ children: item }) => (
            <li className="pl-1 leading-[1.8]">{item}</li>
          ),
          blockquote: ({ children: quote }) => (
            <blockquote className="my-4 border-l-2 border-indigo-400/50 pl-4 text-zinc-400">
              {quote}
            </blockquote>
          ),
          pre: ({ children: code }) => (
            <div className="group relative my-4">
              <CopyButton
                text={nodeText(code)}
                label="Copy code"
                className="absolute right-2 top-2 z-10 rounded-md border border-zinc-800 bg-zinc-900/90 p-1.5 opacity-100 transition-opacity sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"
              />
              <pre className="scrollbar-thin overflow-x-auto rounded-lg border border-zinc-800 bg-[#09090b] p-4 pr-12 font-mono text-[11px] leading-relaxed text-zinc-300">
                {code}
              </pre>
            </div>
          ),
          code: ({ className: language, children: code }) => (
            <code
              className={
                language
                  ? `${language} font-mono`
                  : "rounded border border-zinc-800/80 bg-zinc-950/80 px-1.5 py-0.5 font-mono text-[0.88em] text-emerald-200/90"
              }
            >
              {code}
            </code>
          ),
          table: ({ children: table }) => (
            <div className="scrollbar-thin my-4 overflow-x-auto rounded-lg border border-zinc-800">
              <table className="min-w-full border-collapse text-left text-xs">
                {table}
              </table>
            </div>
          ),
          thead: ({ children: head }) => (
            <thead className="bg-zinc-900/90 text-zinc-200">{head}</thead>
          ),
          th: ({ children: cell }) => (
            <th className="border-b border-zinc-800 px-3 py-2.5 font-medium">
              {cell}
            </th>
          ),
          td: ({ children: cell }) => (
            <td className="border-b border-zinc-800/70 px-3 py-2.5 align-top text-zinc-400 last:border-0">
              {cell}
            </td>
          ),
          hr: () => <hr className="my-5 border-zinc-800" />,
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

export function InlineMathContent({
  children,
  className = "",
}: Readonly<{ children: string; className?: string }>) {
  return (
    <span className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore" }]]}
        components={{
          p: ({ children: content }) => <>{content}</>,
        }}
      >
        {children}
      </ReactMarkdown>
    </span>
  );
}
