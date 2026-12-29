"use client";

import {
  Children,
  createContext,
  isValidElement,
  memo,
  useContext,
  useMemo,
  type ReactNode,
} from "react";
import { normalizeMathDelimiters } from "@/lib/paper-text";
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

function searchPattern(query = "") {
  const term = query.trim();
  if (!term) return null;
  const literal = term
    .replace(/[.*+?^$(){}|[\]\\]/g, "\\$&")
    .replace(/\s+/g, "\\s+");
  return new RegExp("(" + literal + ")", "iu");
}

function markMatches(text: string, pattern: RegExp | null) {
  if (!pattern?.test(text)) return text;
  return text.split(pattern).map((part, index) =>
    index % 2 ? (
      <mark key={index} className="rounded bg-amber-500/20 text-inherit">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

export function HighlightedText({
  text,
  query,
}: Readonly<{ text: string; query?: string }>) {
  return <>{markMatches(text, searchPattern(query))}</>;
}

// Only visible prose listens for searches. Keep code, KaTeX and URL attributes intact.
const SearchPattern = createContext<RegExp | null>(null);

function Prose({ children }: Readonly<{ children: ReactNode }>) {
  const pattern = useContext(SearchPattern);
  if (!pattern) return children;
  return Children.map(children, (child) =>
    typeof child === "string" ? markMatches(child, pattern) : child,
  );
}

export function MarkdownContent({
  children,
  className = "",
  highlight,
}: Readonly<{ children: string; className?: string; highlight?: string }>) {
  const pattern = useMemo(() => searchPattern(highlight), [highlight]);
  return (
    <div className={`markdown-content ${className}`}>
      <SearchPattern.Provider value={pattern}>
        <MarkdownBody>{normalizeMathDelimiters(children)}</MarkdownBody>
      </SearchPattern.Provider>
    </div>
  );
}

// Parsing long sections and typesetting equations should not run on each keystroke.
const MarkdownBody = memo(function MarkdownBody({
  children,
}: Readonly<{ children: string }>) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore" }]]}
      components={{
        h1: ({ children: heading }) => (
          <h1 className="mb-3 mt-6 text-xl font-semibold tracking-tight text-zinc-100 first:mt-0">
            <Prose>{heading}</Prose>
          </h1>
        ),
        h2: ({ children: heading }) => (
          <h2 className="mb-2 mt-5 text-base font-semibold text-zinc-100 first:mt-0">
            <Prose>{heading}</Prose>
          </h2>
        ),
        h3: ({ children: heading }) => (
          <h3 className="mb-2 mt-4 text-sm font-semibold text-zinc-200">
            <Prose>{heading}</Prose>
          </h3>
        ),
        h4: ({ children }) => (
          <h4>
            <Prose>{children}</Prose>
          </h4>
        ),
        h5: ({ children }) => (
          <h5>
            <Prose>{children}</Prose>
          </h5>
        ),
        h6: ({ children }) => (
          <h6>
            <Prose>{children}</Prose>
          </h6>
        ),
        strong: ({ children }) => (
          <strong>
            <Prose>{children}</Prose>
          </strong>
        ),
        em: ({ children }) => (
          <em>
            <Prose>{children}</Prose>
          </em>
        ),
        del: ({ children }) => (
          <del>
            <Prose>{children}</Prose>
          </del>
        ),
        p: ({ children: paragraph }) => (
          <p className="my-3 leading-[1.85] text-zinc-300 first:mt-0 last:mb-0">
            <Prose>{paragraph}</Prose>
          </p>
        ),
        a: ({ href, children: link }) => /^https?:/i.test(href ?? "") && !/^https?:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/:?#]|$)/i.test(href ?? "") ? <>{link}</> : (
          <a
            href={href}
            target="_blank"
            rel="noreferrer"
            className="font-medium text-indigo-300 underline decoration-indigo-400/30 underline-offset-4 hover:text-indigo-200"
          >
            <Prose>{link}</Prose>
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
          <li className="pl-1 leading-[1.8]">
            <Prose>{item}</Prose>
          </li>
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
            <pre className="scrollbar-thin overflow-x-auto rounded-lg border border-zinc-800 bg-[var(--canvas)] p-4 pr-12 font-mono text-[11px] leading-relaxed text-zinc-300">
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
            <Prose>{cell}</Prose>
          </th>
        ),
        td: ({ children: cell }) => (
          <td className="border-b border-zinc-800/70 px-3 py-2.5 align-top text-zinc-400 last:border-0">
            <Prose>{cell}</Prose>
          </td>
        ),
        hr: () => <hr className="my-5 border-zinc-800" />,
      }}
    >
      {children}
    </ReactMarkdown>
  );
});

export function InlineMathContent({
  children,
  className = "",
}: Readonly<{ children: string; className?: string }>) {
  return (
    <span className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[
          [rehypeKatex, { throwOnError: false, strict: "ignore", macros: { "\\bd": "\\mathrm{bd}" } }],
        ]}
        components={{
          p: ({ children: content }) => <>{content}</>,
        }}
      >
        {children}
      </ReactMarkdown>
    </span>
  );
}
