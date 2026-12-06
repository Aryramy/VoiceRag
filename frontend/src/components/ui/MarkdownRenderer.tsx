"use client";

import React from "react";

interface CitationRef {
  chunk_id: string;
  source_file?: string;
  text?: string;
}

interface MarkdownRendererProps {
  content: string;
  citations?: CitationRef[];
  onCitationClick?: (index: number) => void;
  className?: string;
}

export function MarkdownRenderer({
  content,
  citations,
  onCitationClick,
  className = "",
}: MarkdownRendererProps) {
  if (!content) return null;

  const resolveChunkIndex = (rawId: string): number | null => {
    if (!citations || citations.length === 0) return null;
    const normalized = rawId.trim().replace(/^chunk_/, "");
    const idx = citations.findIndex((c) => {
      const cid = (c.chunk_id || "").trim();
      return cid === rawId.trim() || cid === normalized || cid.replace(/^chunk_/, "") === normalized;
    });
    return idx !== -1 ? idx + 1 : null;
  };

  // Render inline citation pills [1], [2], legacy [chunk_uuid], **bold**, and `code`
  const renderFormattedText = (text: string) => {
    const parts = text.split(/(`?\[(?:\d+|chunk_[^\]\s]+(?:\s*,\s*chunk_[^\]\s]+)*)\]`?)/g);

    return parts.map((part, i) => {
      const numMatch = part.match(/^`?\[(\d+)\]`?$/);
      if (numMatch) {
        const citationNum = parseInt(numMatch[1], 10);
        return (
          <button
            key={i}
            type="button"
            onClick={() => onCitationClick && onCitationClick(citationNum)}
            className="inline-flex items-center justify-center mx-1 px-1.5 py-0.2 text-[11px] font-semibold bg-accent-subtle text-accent hover:bg-accent hover:text-white border border-accent/20 rounded-md transition-all select-none align-baseline cursor-pointer"
            title={`View Source [${citationNum}]`}
          >
            {citationNum}
          </button>
        );
      }

      const chunkMatch = part.match(/^`?\[(chunk_[^\]]+)\]`?$/);
      if (chunkMatch) {
        const chunkIds = chunkMatch[1].split(/\s*,\s*/);
        return (
          <React.Fragment key={i}>
            {chunkIds.map((cid, cIdx) => {
              const resolvedNum = resolveChunkIndex(cid);
              return (
                <button
                  key={`${i}-c-${cIdx}`}
                  type="button"
                  onClick={() => resolvedNum && onCitationClick && onCitationClick(resolvedNum)}
                  className="inline-flex items-center justify-center mx-1 px-1.5 py-0.2 text-[11px] font-semibold bg-accent-subtle text-accent hover:bg-accent hover:text-white border border-accent/20 rounded-md transition-all select-none align-baseline cursor-pointer"
                  title={resolvedNum ? `View Source [${resolvedNum}]` : "Verified Source"}
                >
                  {resolvedNum ?? "•"}
                </button>
              );
            })}
          </React.Fragment>
        );
      }

      const boldParts = part.split(/(\*\*[^*]+\*\*)/g);
      return boldParts.map((subPart, j) => {
        if (subPart.startsWith("**") && subPart.endsWith("**")) {
          return (
            <strong key={`${i}-${j}`} className="font-semibold text-content-primary">
              {subPart.slice(2, -2)}
            </strong>
          );
        }

        const codeParts = subPart.split(/(`[^`]+`)/g);
        return codeParts.map((inlinePart, k) => {
          if (inlinePart.startsWith("`") && inlinePart.endsWith("`")) {
            return (
              <code
                key={`${i}-${j}-${k}`}
                className="px-1.5 py-0.5 mx-0.5 text-xs font-mono bg-surface-subtle text-accent border border-border rounded"
              >
                {inlinePart.slice(1, -1)}
              </code>
            );
          }
          return <React.Fragment key={`${i}-${j}-${k}`}>{inlinePart}</React.Fragment>;
        });
      });
    });
  };

  // Line-oriented block parser so headings, horizontal rules, nested bullets, and ordered lists
  // render cleanly even when separated by single newlines instead of blank lines.
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const nodes: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const rawLine = lines[i];
    const trimmed = rawLine.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Fenced code blocks ```
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      nodes.push(
        <div key={`code-${i}`} className="my-3 overflow-hidden rounded-lg border border-border bg-surface-subtle">
          {lang && (
            <div className="px-3.5 py-1 text-xs font-mono uppercase tracking-wider text-content-muted border-b border-border/60">
              {lang}
            </div>
          )}
          <pre className="p-3.5 overflow-x-auto text-xs font-mono text-content-primary">
            <code>{codeLines.join("\n")}</code>
          </pre>
        </div>
      );
      continue;
    }

    // Horizontal rule --- / ***
    if (/^(-{3,}|\*{3,})$/.test(trimmed)) {
      nodes.push(<hr key={`hr-${i}`} className="border-border my-2" />);
      i++;
      continue;
    }

    // Headings (#, ##, ###)
    if (trimmed.startsWith("### ")) {
      nodes.push(
        <h4 key={`h4-${i}`} className="text-base font-semibold text-content-primary mt-3 mb-1">
          {renderFormattedText(trimmed.slice(4))}
        </h4>
      );
      i++;
      continue;
    }
    if (trimmed.startsWith("## ")) {
      nodes.push(
        <h3 key={`h3-${i}`} className="text-lg font-bold text-content-primary mt-4 mb-1">
          {renderFormattedText(trimmed.slice(3))}
        </h3>
      );
      i++;
      continue;
    }
    if (trimmed.startsWith("# ")) {
      nodes.push(
        <h2 key={`h2-${i}`} className="text-xl font-bold text-content-primary mt-4 mb-1.5">
          {renderFormattedText(trimmed.slice(2))}
        </h2>
      );
      i++;
      continue;
    }

    // Bullet lists (- or *, including indented sub-bullets)
    if (/^[-*]\s+/.test(trimmed)) {
      const listItems: { text: string; indented: boolean }[] = [];
      while (i < lines.length) {
        const curRaw = lines[i];
        const curTrimmed = curRaw.trim();
        if (!/^[-*]\s+/.test(curTrimmed)) break;
        const indented = /^\s{2,}[-*]\s+/.test(curRaw);
        listItems.push({
          text: curTrimmed.replace(/^[-*]\s+/, ""),
          indented,
        });
        i++;
      }
      nodes.push(
        <ul key={`ul-${i}`} className="list-disc pl-5 space-y-1 my-1.5 text-content-secondary">
          {listItems.map((item, itemIdx) => (
            <li key={itemIdx} className={item.indented ? "ml-5" : ""}>
              {renderFormattedText(item.text)}
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered lists (1. ..., 2. ...)
    if (/^\d+\.\s+/.test(trimmed)) {
      const listItems: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        listItems.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i++;
      }
      nodes.push(
        <ol key={`ol-${i}`} className="list-decimal pl-5 space-y-1 my-1.5 text-content-secondary">
          {listItems.map((item, itemIdx) => (
            <li key={itemIdx}>{renderFormattedText(item)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // Standard paragraph (coalesce consecutive plain text lines)
    const paraLines: string[] = [];
    while (i < lines.length) {
      const curTrimmed = lines[i].trim();
      if (
        !curTrimmed ||
        curTrimmed.startsWith("```") ||
        curTrimmed.startsWith("#") ||
        /^(-{3,}|\*{3,})$/.test(curTrimmed) ||
        /^[-*]\s+/.test(curTrimmed) ||
        /^\d+\.\s+/.test(curTrimmed)
      ) {
        break;
      }
      paraLines.push(curTrimmed);
      i++;
    }
    nodes.push(
      <p key={`p-${i}`} className="leading-relaxed">
        {renderFormattedText(paraLines.join(" "))}
      </p>
    );
  }

  return (
    <div className={`space-y-2.5 text-sm leading-relaxed text-content-primary ${className}`}>
      {nodes}
    </div>
  );
}
