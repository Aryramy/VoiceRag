"use client";

import React from "react";

interface MarkdownRendererProps {
  content: string;
  onCitationClick?: (index: number) => void;
  className?: string;
}

export function MarkdownRenderer({
  content,
  onCitationClick,
  className = "",
}: MarkdownRendererProps) {
  if (!content) return null;

  // Render paragraphs, lists, bold/code, and citation pills [1], [2]
  const renderFormattedText = (text: string) => {
    // Regex for citation numbers [1], [2] or chunks
    const parts = text.split(/(\[\d+\])/g);

    return parts.map((part, i) => {
      const match = part.match(/^\[(\d+)\]$/);
      if (match) {
        const citationNum = parseInt(match[1], 10);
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

      // Format bold text **bold**
      const boldParts = part.split(/(\*\*[^*]+\*\*)/g);
      return boldParts.map((subPart, j) => {
        if (subPart.startsWith("**") && subPart.endsWith("**")) {
          return (
            <strong key={`${i}-${j}`} className="font-semibold text-content-primary">
              {subPart.slice(2, -2)}
            </strong>
          );
        }

        // Format inline code `code`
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

  // Split content into blocks: code blocks, headings, unordered lists, ordered lists, paragraphs
  const blocks = content.split(/\n\n+/);

  return (
    <div className={`space-y-3.5 text-sm leading-relaxed text-content-primary ${className}`}>
      {blocks.map((block, idx) => {
        const trimmed = block.trim();
        if (!trimmed) return null;

        // Fenced code blocks ```
        if (trimmed.startsWith("```") && trimmed.endsWith("```")) {
          const lines = trimmed.slice(3, -3).trim().split("\n");
          const lang = lines[0].match(/^[a-z]+/i) ? lines[0] : "";
          const code = lang ? lines.slice(1).join("\n") : lines.join("\n");
          return (
            <div key={idx} className="my-3 overflow-hidden rounded-lg border border-border bg-surface-subtle">
              {lang && (
                <div className="px-3.5 py-1 text-xs font-mono uppercase tracking-wider text-content-muted border-b border-border/60">
                  {lang}
                </div>
              )}
              <pre className="p-3.5 overflow-x-auto text-xs font-mono text-content-primary">
                <code>{code}</code>
              </pre>
            </div>
          );
        }

        // Headings
        if (trimmed.startsWith("### ")) {
          return (
            <h4 key={idx} className="text-base font-semibold text-content-primary mt-4 mb-1">
              {renderFormattedText(trimmed.replace("### ", ""))}
            </h4>
          );
        }
        if (trimmed.startsWith("## ")) {
          return (
            <h3 key={idx} className="text-lg font-bold text-content-primary mt-5 mb-1.5">
              {renderFormattedText(trimmed.replace("## ", ""))}
            </h3>
          );
        }
        if (trimmed.startsWith("# ")) {
          return (
            <h2 key={idx} className="text-xl font-bold text-content-primary mt-6 mb-2">
              {renderFormattedText(trimmed.replace("# ", ""))}
            </h2>
          );
        }

        // Bullet lists
        if (trimmed.split("\n").every((line) => line.trim().startsWith("- ") || line.trim().startsWith("* "))) {
          const items = trimmed.split("\n").map((line) => line.trim().replace(/^[-*]\s+/, ""));
          return (
            <ul key={idx} className="list-disc pl-5 space-y-1 my-2 text-content-secondary">
              {items.map((item, itemIdx) => (
                <li key={itemIdx}>{renderFormattedText(item)}</li>
              ))}
            </ul>
          );
        }

        // Standard paragraph
        return (
          <p key={idx} className="leading-relaxed">
            {renderFormattedText(trimmed)}
          </p>
        );
      })}
    </div>
  );
}
