"use client";

import React, { useState, useEffect } from "react";
import { Drawer } from "@/components/ui/Drawer";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { Badge } from "@/components/ui/Badge";
import {
  FileText,
  Search,
  CheckCircle2,
  Quote,
  Copy,
  Check,
  ExternalLink,
  BookOpen,
} from "lucide-react";

export interface SourceDocument {
  id?: number;
  filename: string;
  visibility?: "public" | "admin_only" | "quarantined";
  chunk_count: number;
  uploaded_at?: string;
}

export interface CitationItem {
  chunk_id: string;
  source_file: string;
  text: string;
  score?: number;
}

interface SourcesDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  activeCitation?: CitationItem | null;
  onSelectCitation?: (citation: CitationItem | null) => void;
  initialTab?: "sources" | "citations";
}

export function SourcesDrawer({
  isOpen,
  onClose,
  activeCitation,
  onSelectCitation,
  initialTab = "sources",
}: SourcesDrawerProps) {
  const [tab, setTab] = useState<string>(initialTab);
  const [sources, setSources] = useState<SourceDocument[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [copied, setCopied] = useState<boolean>(false);

  // Sync tab if initialTab or activeCitation changes
  useEffect(() => {
    if (activeCitation) {
      setTab("citations");
    } else if (initialTab) {
      setTab(initialTab);
    }
  }, [activeCitation, initialTab]);

  // Fetch approved sources from GET /api/sources
  useEffect(() => {
    if (!isOpen) return;
    let isMounted = true;
    setIsLoading(true);

    fetch("/api/sources")
      .then((res) => {
        if (!res.ok) throw new Error("Failed to load sources");
        return res.json();
      })
      .then((data) => {
        if (isMounted) {
          setSources(data.sources || []);
        }
      })
      .catch((err) => {
        console.error("SourcesDrawer fetch error:", err);
      })
      .finally(() => {
        if (isMounted) setIsLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [isOpen]);

  const handleCopyQuote = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const filteredSources = sources.filter((s) =>
    s.filename.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <Drawer
      isOpen={isOpen}
      onClose={onClose}
      width="w-full sm:w-[440px]"
      title={
        <div className="flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-accent" />
          <span className="font-serif">Grounding & Sources</span>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-4">
        {/* Tab switcher */}
        <SegmentedControl
          value={tab}
          onChange={setTab}
          options={[
            {
              value: "sources",
              label: `Knowledge Base (${sources.length})`,
            },
            {
              value: "citations",
              label: activeCitation ? "Active Citation" : "Citations",
            },
          ]}
          size="sm"
        />

        {/* TAB 1: Approved Sources */}
        {tab === "sources" && (
          <div className="flex flex-col gap-3 flex-1 overflow-hidden">
            {/* Search filter */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-content-muted" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter approved documents..."
                className="w-full pl-9 pr-3 py-1.5 text-xs rounded-md bg-canvas border border-border text-content-primary placeholder:text-content-muted focus:outline-none focus:ring-1 focus:ring-accent"
              />
            </div>

            {/* Document list */}
            <div className="flex-1 overflow-y-auto space-y-2.5 pr-1">
              {isLoading ? (
                <div className="py-12 text-center text-xs text-content-muted animate-pulse">
                  Loading verified knowledge base...
                </div>
              ) : filteredSources.length === 0 ? (
                <div className="py-12 text-center text-xs text-content-muted">
                  {searchQuery
                    ? "No documents match your search."
                    : "No approved documents found in knowledge base."}
                </div>
              ) : (
                filteredSources.map((doc, idx) => (
                  <div
                    key={doc.id || idx}
                    className="p-3 rounded-lg border border-border bg-surface hover:bg-surface-hover transition-colors"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2.5 min-w-0">
                        <div className="p-1.5 rounded-md bg-accent/10 text-accent shrink-0 mt-0.5">
                          <FileText className="w-4 h-4" />
                        </div>
                        <div className="min-w-0">
                          <div className="text-xs font-medium text-content-primary truncate">
                            {doc.filename}
                          </div>
                          <div className="text-[11px] text-content-muted mt-0.5">
                            {doc.chunk_count} indexed chunks
                            {doc.uploaded_at &&
                              ` • ${new Date(doc.uploaded_at).toLocaleDateString()}`}
                          </div>
                        </div>
                      </div>
                      <Badge variant={doc.visibility === "admin_only" ? "warning" : "approved"}>
                        {doc.visibility === "admin_only" ? "Admin Only" : "Public Verified"}
                      </Badge>
                    </div>
                  </div>
                ))
              )}
            </div>

            {/* Grounding guarantee footer */}
            <div className="p-3 rounded-lg bg-surface border border-border text-[11px] text-content-muted leading-relaxed">
              <div className="flex items-center gap-1.5 font-medium text-content-primary mb-1">
                <CheckCircle2 className="w-3.5 h-3.5 text-success" />
                <span>Grounding Guarantee</span>
              </div>
              All assistant responses strictly adhere to approved documents in this
              verified knowledge base. Queries outside these materials fail closed.
            </div>
          </div>
        )}

        {/* TAB 2: Cited Passages */}
        {tab === "citations" && (
          <div className="flex flex-col gap-3 flex-1 overflow-hidden">
            {activeCitation ? (
              <div className="flex flex-col gap-3 flex-1 overflow-y-auto pr-1">
                <div className="p-3.5 rounded-lg border border-border bg-surface space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-content-primary truncate">
                      <FileText className="w-3.5 h-3.5 text-accent shrink-0" />
                      <span className="truncate">{activeCitation.source_file}</span>
                    </div>
                    {activeCitation.score !== undefined && (
                      <Badge variant="neutral">
                        Score: {activeCitation.score.toFixed(3)}
                      </Badge>
                    )}
                  </div>

                  <div className="text-[11px] font-mono text-content-muted px-2 py-1 rounded bg-canvas border border-border inline-block">
                    Chunk: {activeCitation.chunk_id}
                  </div>

                  {/* Quoted passage */}
                  <div className="relative p-3 rounded-md bg-canvas border-l-2 border-accent text-xs text-content-primary leading-relaxed whitespace-pre-wrap font-sans">
                    <Quote className="w-3 h-3 text-accent/40 absolute top-2 right-2" />
                    {activeCitation.text}
                  </div>

                  {/* Actions */}
                  <div className="flex items-center justify-between pt-1">
                    <button
                      onClick={() => handleCopyQuote(activeCitation.text)}
                      className="inline-flex items-center gap-1.5 text-xs text-content-muted hover:text-content-primary transition-colors py-1 px-2 rounded hover:bg-surface-hover"
                    >
                      {copied ? (
                        <>
                          <Check className="w-3.5 h-3.5 text-success" />
                          <span className="text-success">Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="w-3.5 h-3.5" />
                          <span>Copy snippet</span>
                        </>
                      )}
                    </button>
                    {onSelectCitation && (
                      <button
                        onClick={() => onSelectCitation(null)}
                        className="text-xs text-content-muted hover:text-content-primary transition-colors"
                      >
                        Clear selection
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <div className="py-16 text-center text-xs text-content-muted space-y-2">
                <Quote className="w-6 h-6 mx-auto opacity-30 text-content-muted" />
                <p>Click any citation pill ([1], [2]) in an assistant answer to inspect its verified source chunk.</p>
              </div>
            )}
          </div>
        )}
      </div>
    </Drawer>
  );
}
