"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenCheck,
  Check,
  ChevronRight,
  FileText,
  Layers,
  ListChecks,
  Loader2,
  Search,
  Sparkles,
  SplitSquareHorizontal,
  Wand2,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { gql } from "@/lib/graphql";
import type { Citation, Document, DocumentConnection, ToolItem, ToolResult } from "@/lib/types";
import { cn } from "@/lib/utils";

const LIBRARY_QUERY = `
  query ToolLibrary {
    documents(status: INDEXED, pageSize: 100) {
      total
      items { id filename pageCount status }
    }
  }
`;

const TOOL_RESULT_FIELDS = `
  tool title overview
  citations { documentId filename page chunkIndex chunkId excerpt }
  items {
    title content options answer explanation
    citations { documentId filename page chunkIndex chunkId excerpt }
  }
`;

const mutations: Record<string, string> = {
  summary: "summarize",
  compare: "compareDocuments",
  extract: "extractKeyInformation",
  flashcards: "generateFlashcards",
  quiz: "generateQuiz",
};

const tools = [
  {
    id: "summary",
    name: "Summary",
    detail: "Key points from each document",
    icon: Sparkles,
  },
  {
    id: "compare",
    name: "Compare",
    detail: "Shared themes and differences",
    icon: SplitSquareHorizontal,
  },
  {
    id: "extract",
    name: "Key facts",
    detail: "Obligations, values and findings",
    icon: ListChecks,
  },
  {
    id: "flashcards",
    name: "Flashcards",
    detail: "Fill-in-the-blank study cards",
    icon: Layers,
  },
  {
    id: "quiz",
    name: "Quiz",
    detail: "Multiple-choice practice",
    icon: BookOpenCheck,
  },
];

function CitationChip({ citation }: { citation: Citation }) {
  return (
    <Link
      className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-white/10 bg-slate-950/60 px-2 py-1 text-[11px] text-slate-400 transition hover:border-brand-400/30 hover:text-brand-200"
      href={`/documents/${citation.documentId}?page=${citation.page}&highlight=${encodeURIComponent(citation.excerpt.slice(0, 180))}`}
      title={citation.excerpt}
    >
      <FileText className="size-3 shrink-0" />
      <span className="truncate">{citation.filename}</span>
      <span className="shrink-0 text-slate-600">p. {citation.page}</span>
    </Link>
  );
}

function ToolItemCard({
  item,
  index,
  tool,
}: {
  item: ToolItem;
  index: number;
  tool: string;
}) {
  const [revealed, setRevealed] = useState(false);
  const [choice, setChoice] = useState<string | null>(null);
  const interactive = tool === "flashcards" || tool === "quiz";

  return (
    <div className="rounded-2xl border border-white/[0.07] bg-white/[0.025] p-4">
      <div className="flex items-start gap-3">
        <span className="flex size-6 shrink-0 items-center justify-center rounded-lg bg-brand-500/10 text-[11px] font-semibold text-brand-300">
          {index + 1}
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-medium leading-relaxed text-slate-100">{item.title}</h3>
          {!interactive && item.content ? (
            <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-400">
              {item.content}
            </p>
          ) : null}
          {tool === "quiz" && item.options.length ? (
            <div className="mt-3 space-y-2">
              {item.options.map((option) => {
                const selected = choice === option;
                const correct = revealed && option === item.answer;
                const wrong = revealed && selected && option !== item.answer;
                return (
                  <button
                    className={cn(
                      "flex w-full items-center gap-2.5 rounded-xl border px-3 py-2 text-left text-xs transition",
                      correct
                        ? "border-emerald-400/30 bg-emerald-500/10 text-emerald-100"
                        : wrong
                          ? "border-rose-400/30 bg-rose-500/10 text-rose-100"
                          : selected
                            ? "border-brand-400/30 bg-brand-500/10 text-white"
                            : "border-white/10 bg-slate-950/40 text-slate-300 hover:bg-white/[0.05]",
                    )}
                    disabled={revealed}
                    key={option}
                    onClick={() => setChoice(option)}
                    type="button"
                  >
                    <span className="flex size-4 items-center justify-center rounded-full border border-current/30">
                      {correct ? (
                        <Check className="size-3" />
                      ) : selected ? (
                        <span className="size-1.5 rounded-full bg-current" />
                      ) : null}
                    </span>
                    {option}
                  </button>
                );
              })}
              {!revealed ? (
                <Button
                  disabled={!choice}
                  onClick={() => setRevealed(true)}
                  size="sm"
                  variant="secondary"
                >
                  Check answer
                </Button>
              ) : null}
            </div>
          ) : null}
          {tool === "flashcards" ? (
            <div className="mt-3">
              {revealed ? (
                <div className="rounded-xl border border-emerald-400/20 bg-emerald-500/[0.07] px-3 py-2.5">
                  <p className="text-xs font-medium text-emerald-200">{item.content}</p>
                  {item.explanation ? (
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                      {item.explanation}
                    </p>
                  ) : null}
                </div>
              ) : (
                <Button onClick={() => setRevealed(true)} size="sm" variant="secondary">
                  Reveal answer
                  <ChevronRight className="size-3.5" />
                </Button>
              )}
            </div>
          ) : null}
          {item.explanation && tool === "quiz" && revealed ? (
            <p className="mt-3 rounded-xl border border-white/[0.06] bg-slate-950/40 px-3 py-2 text-xs leading-relaxed text-slate-400">
              {item.explanation}
            </p>
          ) : null}
          {item.citations.length ? (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {item.citations.map((citation) => (
                <CitationChip citation={citation} key={citation.chunkId} />
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default function ToolsPage() {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [tool, setTool] = useState("summary");
  const [maxItems, setMaxItems] = useState(5);
  const [result, setResult] = useState<ToolResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const libraryQuery = useQuery({
    queryKey: ["chat-library"],
    queryFn: () => gql<{ documents: DocumentConnection }>(LIBRARY_QUERY),
  });

  const runMutation = useMutation({
    mutationFn: () => {
      const field = mutations[tool];
      return gql<Record<string, ToolResult>>(
        `mutation RunTool($input: ToolInput!) {
          ${field}(input: $input) { ${TOOL_RESULT_FIELDS} }
        }`,
        { input: { documentIds: selected, maxItems } },
      );
    },
    onSuccess: (data) => {
      setError(null);
      setResult(data[mutations[tool]]);
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (cause) => {
      setResult(null);
      setError(cause instanceof Error ? cause.message : "The tool could not run.");
    },
  });

  const documents = libraryQuery.data?.documents.items ?? [];
  const filtered = documents.filter((document) =>
    document.filename.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const selectedTool = tools.find((item) => item.id === tool) ?? tools[0];
  const runnable = selected.length >= (tool === "compare" ? 2 : 1);

  return (
    <>
      <PageHeader
        description="Turn indexed documents into grounded summaries, comparisons, key facts and study material. Every item keeps its citations."
        eyebrow="AI tools"
        title="Study and analyze"
      />

      <div className="grid gap-5 xl:grid-cols-[380px_1fr]">
        <div className="space-y-4">
          <Card className="p-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-white">1. Choose documents</h2>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Select up to 10 indexed PDFs
                </p>
              </div>
              <Badge tone={selected.length ? "brand" : "neutral"}>{selected.length} selected</Badge>
            </div>
            <div className="relative mb-2">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-slate-500" />
              <Input
                className="h-9 pl-9 text-xs"
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Filter documents…"
                value={search}
              />
            </div>
            <div className="max-h-64 space-y-1 overflow-y-auto rounded-xl border border-white/10 bg-slate-950/40 p-2">
              {libraryQuery.isLoading ? (
                <div className="flex justify-center py-8">
                  <Spinner />
                </div>
              ) : filtered.length ? (
                filtered.map((document: Document) => {
                  const checked = selected.includes(document.id);
                  const disabled = !checked && selected.length >= 10;
                  return (
                    <button
                      className={cn(
                        "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs transition",
                        checked
                          ? "bg-brand-500/15 text-white"
                          : "text-slate-300 hover:bg-white/[0.05]",
                        disabled && "cursor-not-allowed opacity-40",
                      )}
                      disabled={disabled}
                      key={document.id}
                      onClick={() =>
                        setSelected((current) =>
                          current.includes(document.id)
                            ? current.filter((id) => id !== document.id)
                            : [...current, document.id],
                        )
                      }
                      type="button"
                    >
                      <span
                        className={cn(
                          "flex size-4 items-center justify-center rounded border",
                          checked
                            ? "border-brand-400 bg-brand-500 text-white"
                            : "border-white/15",
                        )}
                      >
                        {checked ? <Check className="size-3" /> : null}
                      </span>
                      <span className="min-w-0 flex-1 truncate">{document.filename}</span>
                      {document.pageCount ? (
                        <span className="text-[10px] text-slate-500">{document.pageCount}p</span>
                      ) : null}
                    </button>
                  );
                })
              ) : (
                <p className="px-2 py-6 text-center text-xs text-slate-500">
                  {documents.length ? "No matching documents." : "Upload and index a PDF first."}
                </p>
              )}
            </div>
            {selected.length ? (
              <button
                className="mt-2 text-[11px] text-slate-500 hover:text-slate-300"
                onClick={() => setSelected([])}
                type="button"
              >
                Clear selection
              </button>
            ) : null}
          </Card>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-white">2. Pick a tool</h2>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Deterministic fallback keeps results grounded if the provider fails.
            </p>
            <div className="mt-3 space-y-1.5">
              {tools.map((item) => (
                <button
                  className={cn(
                    "flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition",
                    tool === item.id
                      ? "border-brand-400/30 bg-brand-500/10"
                      : "border-transparent hover:bg-white/[0.04]",
                  )}
                  key={item.id}
                  onClick={() => {
                    setTool(item.id);
                    setResult(null);
                    setError(null);
                  }}
                  type="button"
                >
                  <span
                    className={cn(
                      "flex size-8 items-center justify-center rounded-lg",
                      tool === item.id
                        ? "bg-brand-500/20 text-brand-200"
                        : "bg-white/[0.04] text-slate-400",
                    )}
                  >
                    <item.icon className="size-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-xs font-medium text-slate-100">{item.name}</span>
                    <span className="block text-[10px] text-slate-500">{item.detail}</span>
                  </span>
                  {tool === item.id ? <Check className="size-4 text-brand-300" /> : null}
                </button>
              ))}
            </div>
            <div className="mt-4">
              <div className="mb-1.5 flex items-center justify-between">
                <Label className="mb-0">Maximum items</Label>
                <span className="text-xs text-slate-400">{maxItems}</span>
              </div>
              <input
                className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-white/10 accent-brand-500"
                max={10}
                min={1}
                onChange={(event) => setMaxItems(Number(event.target.value))}
                type="range"
                value={maxItems}
              />
            </div>
            <Button
              className="mt-4 w-full"
              disabled={!runnable}
              loading={runMutation.isPending}
              onClick={() => runMutation.mutate()}
            >
              <Wand2 className="size-4" />
              Run {selectedTool.name.toLowerCase()}
            </Button>
            {!runnable ? (
              <p className="mt-2 text-center text-[11px] text-slate-500">
                {tool === "compare" ? "Select at least two documents." : "Select a document."}
              </p>
            ) : null}
          </Card>
        </div>

        <Card className="min-h-[32rem] overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-3.5">
            <div>
              <p className="text-sm font-semibold text-white">Result</p>
              <p className="text-[11px] text-slate-500">Grounded in your selected documents</p>
            </div>
            {result ? (
              <Badge tone="success">
                {result.items.length} item{result.items.length === 1 ? "" : "s"}
              </Badge>
            ) : null}
          </div>

          {runMutation.isPending ? (
            <div className="flex min-h-[28rem] flex-col items-center justify-center gap-4 px-8 text-center">
              <div className="flex size-14 items-center justify-center rounded-2xl bg-brand-500/10">
                <Loader2 className="size-6 animate-spin text-brand-300" />
              </div>
              <div>
                <p className="text-sm font-medium text-white">Reading your documents</p>
                <p className="mt-1 text-xs text-slate-500">
                  Sampling chunks, generating and validating citations…
                </p>
              </div>
            </div>
          ) : error ? (
            <div className="flex min-h-[28rem] items-center justify-center px-8">
              <div className="max-w-md rounded-2xl border border-rose-400/20 bg-rose-500/10 px-5 py-4 text-center">
                <p className="text-sm font-medium text-rose-100">Tool failed</p>
                <p className="mt-1 text-xs leading-relaxed text-rose-200/80">{error}</p>
              </div>
            </div>
          ) : result ? (
            <div className="max-h-[calc(100vh-14rem)] overflow-y-auto p-5">
              <div className="mb-5">
                <h2 className="text-xl font-semibold tracking-tight text-white">{result.title}</h2>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{result.overview}</p>
                {result.citations.length ? (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {result.citations.slice(0, 6).map((citation) => (
                      <CitationChip citation={citation} key={citation.chunkId} />
                    ))}
                    {result.citations.length > 6 ? (
                      <Badge tone="neutral">+{result.citations.length - 6} sources</Badge>
                    ) : null}
                  </div>
                ) : null}
              </div>
              <div className="space-y-3">
                {result.items.map((item, index) => (
                  <ToolItemCard
                    index={index}
                    item={item}
                    key={`${item.title}-${index}`}
                    tool={result.tool}
                  />
                ))}
              </div>
            </div>
          ) : (
            <div className="flex min-h-[28rem] items-center justify-center p-6">
              <EmptyState
                description="Select documents, choose a tool and run it. Summaries, comparisons, key facts, flashcards and quizzes all keep page-level citations."
                icon={<Sparkles className="size-5" />}
                title="Your analysis will appear here"
              />
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
