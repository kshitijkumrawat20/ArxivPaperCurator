"use client";

import { BookOpen, ChevronDown, FileText, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

type OutlineProps = {
  sections: { title: string; level: number }[];
  hasRawText: boolean;
  pdf: boolean;
  onAbstractJump: () => void;
  onModeChange: (mode: "reader" | "pdf") => void;
  search: string;
  onSearch: (value: string) => void;
};

export function ReaderOutline({
  sections,
  hasRawText,
  pdf,
  onModeChange,
  search,
  onSearch,
  onAbstractJump,
}: OutlineProps) {
  const [current, setCurrent] = useState("reader-abstract");
  const listRef = useRef<HTMLDivElement>(null);
  const entries = [
    { id: "reader-abstract", title: "Abstract", level: 1 },
    ...(sections.length
      ? sections
      : hasRawText
        ? [{ title: "Extracted full text", level: 1 }]
        : []
    ).map(({ title, level }, i) => ({
      id: `reader-section-${i}`,
      title,
      level,
    })),
    { id: "reader-sources", title: "Source excerpts", level: 1 },
  ];

  useEffect(() => {
    if (pdf) return;
    const nodes = document.querySelectorAll<HTMLElement>(
      "[data-reader-anchor]",
    );
    let frame = 0;
    function update() {
      frame = 0;
      let active = "reader-abstract";
      const readingLine = Math.max(190, window.innerHeight * 0.35);
      for (const node of nodes) {
        if (node.getBoundingClientRect().top > readingLine) break;
        active = node.id;
      }
      setCurrent(active);
    }
    function scheduleUpdate() {
      if (!frame) frame = requestAnimationFrame(update);
    }
    update();
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", scheduleUpdate);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
    };
  }, [pdf, sections, hasRawText]);

  useEffect(() => {
    const list = listRef.current;
    const item = list?.querySelector<HTMLElement>('[aria-current="location"]');
    if (!list || !item) return;
    if (
      item.offsetTop < list.scrollTop ||
      item.offsetTop + item.offsetHeight > list.scrollTop + list.clientHeight
    ) {
      list.scrollTop = item.offsetTop - list.clientHeight / 2;
    }
  }, [current]);

  function jump(id: string) {
    const target = document.getElementById(id);
    if (id === "reader-abstract") onAbstractJump();
    if (target instanceof HTMLDetailsElement) target.open = true;
    target?.focus({ preventScroll: true });
    requestAnimationFrame(() => target?.scrollIntoView({ block: "start" }));
    setCurrent(id);
  }

  return (
    <aside className="reader-outline" aria-label="Reading controls">
      <div className="reader-modes">
        <button
          type="button"
          aria-pressed={!pdf}
          onClick={() => onModeChange("reader")}
        >
          <BookOpen size={15} /> Text
        </button>
        <button
          type="button"
          aria-pressed={pdf}
          onClick={() => onModeChange("pdf")}
        >
          <FileText size={15} /> PDF
        </button>
      </div>
      {!pdf && (
        <>
          <div className="reader-find">
            <Search size={15} />
            <input
              value={search}
              onChange={(event) => onSearch(event.target.value)}
              placeholder="Find in paper"
              aria-label="Highlight text in paper"
            />
            {search && (
              <button
                type="button"
                aria-label="Clear highlights"
                onClick={() => onSearch("")}
              >
                <X size={15} />
              </button>
            )}
          </div>
          <nav aria-label="Paper contents">
            <h2>Contents</h2>
            <div ref={listRef} className="reader-entries">
              {entries.map((entry) => (
                <button
                  type="button"
                  key={entry.id}
                  aria-current={current === entry.id ? "location" : undefined}
                  style={{
                    paddingLeft:
                      13 + Math.max(0, Math.min(3, entry.level - 1)) * 12,
                  }}
                  onClick={() => jump(entry.id)}
                >
                  {entry.title}
                </button>
              ))}
            </div>
          </nav>
          <label className="reader-jump">
            <select
              aria-label="Jump to paper section"
              value={current}
              onChange={(event) => jump(event.target.value)}
            >
              {entries.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.title}
                </option>
              ))}
            </select>
            <ChevronDown size={15} />
          </label>
        </>
      )}
    </aside>
  );
}
