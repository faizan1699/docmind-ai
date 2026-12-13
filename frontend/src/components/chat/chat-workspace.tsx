"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUp,
  BookOpenCheck,
  Check,
  FileText,
  Loader2,
  MessageSquarePlus,
  MessageSquareText,
  Plus,
  Search,
  Square,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Label,
  LoadingBlock,
  Modal,
  Spinner,
  Textarea,
} from "@/components/ui";
import { streamChat } from "@/lib/chat";
import { gql } from "@/lib/graphql";
import type {
  Citation,
  ConversationConnection,
  ConversationDetail,
  Document,
  DocumentConnection,
  Message,
} from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";

const CONVERSATIONS_QUERY = `
  query Conversations {
    conversations(page: 1, pageSize: 50) {
      total
      items { id title documentIds lastMessageAt updatedAt }
    }
  }
`;

const CONVERSATION_QUERY = `
  query Conversation($id: ID!) {
    conversation(conversationId: $id) {
      id title documentIds lastMessageAt createdAt updatedAt
      messages {
        id role content modelName latencyMs createdAt
        citations { documentId filename page chunkIndex chunkId excerpt }
      }
    }
  }
`;

const LIBRARY_QUERY = `
  query ChatLibrary {
    documents(status: INDEXED, pageSize: 100) {
      total
      items { id filename pageCount status }
    }
  }
`;

const CREATE_MUTATION = `
  mutation CreateConversation($title: String, $documentIds: [ID!]) {
    createConversation(title: $title, documentIds: $documentIds) {
      id title documentIds
    }
  }
`;

const DELETE_MUTATION = `
  mutation DeleteConversation($id: ID!) {
    deleteConversation(conversationId: $id)
  }
`;

function CitationChip({ citation }: { citation: Citation }) {
  const highlight = citation.excerpt.slice(0, 180);
  return (
    <Link
      className="group inline-flex max-w-full items-center gap-1.5 rounded-lg border border-white/10 bg-slate-950/60 px-2 py-1 text-[11px] text-slate-400 transition hover:border-brand-400/30 hover:text-brand-200"
      href={`/documents/${citation.documentId}?page=${citation.page}&highlight=${encodeURIComponent(highlight)}`}
      title={citation.excerpt}
    >
      <FileText className="size-3 shrink-0" />
      <span className="truncate">{citation.filename}</span>
      <span className="shrink-0 text-slate-600">p. {citation.page}</span>
    </Link>
  );
}

export function ChatWorkspace({
  conversationId,
  initialDocumentId,
}: {
  conversationId?: string;
  initialDocumentId?: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [newChatOpen, setNewChatOpen] = useState(Boolean(initialDocumentId));
  const [deleteTarget, setDeleteTarget] = useState<{ id: string; title: string } | null>(null);
  const [question, setQuestion] = useState("");
  const [localMessages, setLocalMessages] = useState<Message[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [liveTitle, setLiveTitle] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const conversationsQuery = useQuery({
    queryKey: ["conversations"],
    queryFn: () => gql<{ conversations: ConversationConnection }>(CONVERSATIONS_QUERY),
  });

  const conversationQuery = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () =>
      gql<{ conversation: ConversationDetail }>(CONVERSATION_QUERY, { id: conversationId }),
    enabled: Boolean(conversationId),
  });

  const conversation = conversationQuery.data?.conversation;

  useEffect(() => {
    setLocalMessages(conversation?.messages ?? []);
    setStreamError(null);
    setLiveTitle(null);
  }, [conversation]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [localMessages, streaming]);

  const deleteMutation = useMutation({
    mutationFn: (id: string) => gql(DELETE_MUTATION, { id }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["conversations"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setDeleteTarget(null);
      if (deleteTarget?.id === conversationId) router.push("/chat");
    },
  });

  const send = async () => {
    if (!conversationId || !question.trim() || streaming) return;
    const content = question.trim();
    setQuestion("");
    setStreamError(null);
    setStreaming(true);
    const userMessage: Message = {
      id: `local-user-${Date.now()}`,
      role: "USER",
      content,
      citations: [],
      modelName: null,
      latencyMs: null,
      createdAt: new Date().toISOString(),
    };
    const assistantId = `local-assistant-${Date.now()}`;
    const assistantMessage: Message = {
      id: assistantId,
      role: "ASSISTANT",
      content: "",
      citations: [],
      modelName: null,
      latencyMs: null,
      createdAt: new Date().toISOString(),
    };
    setLocalMessages((current) => [...current, userMessage, assistantMessage]);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamChat(
        conversationId,
        content,
        {
          onMeta: (meta) => {
            setLiveTitle(meta.title);
            setLocalMessages((current) =>
              current.map((message) =>
                message.id === assistantId
                  ? message
                  : message.id === userMessage.id
                    ? { ...message, id: meta.user_message_id }
                    : message,
              ),
            );
            void queryClient.invalidateQueries({ queryKey: ["conversations"] });
          },
          onToken: (delta) => {
            setLocalMessages((current) =>
              current.map((message) =>
                message.id === assistantId
                  ? { ...message, content: message.content + delta }
                  : message,
              ),
            );
          },
          onCitations: (citations) => {
            setLocalMessages((current) =>
              current.map((message) =>
                message.id === assistantId ? { ...message, citations } : message,
              ),
            );
          },
          onDone: (done) => {
            setLocalMessages((current) =>
              current.map((message) =>
                message.id === assistantId
                  ? { ...message, id: done.message_id, latencyMs: done.latency_ms }
                  : message,
              ),
            );
          },
          onError: (message) => setStreamError(message),
        },
        controller.signal,
      );
      await conversationQuery.refetch();
      await queryClient.invalidateQueries({ queryKey: ["conversations"] });
    } catch (cause) {
      if (controller.signal.aborted) {
        await conversationQuery.refetch();
        return;
      }
      setStreamError(
        cause instanceof Error ? cause.message : "The answer could not be generated.",
      );
      await conversationQuery.refetch();
    } finally {
      abortRef.current = null;
      setStreaming(false);
    }
  };

  const stop = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  const title = liveTitle ?? conversation?.title ?? "New conversation";
  const scopeCount = conversation?.documentIds.length ?? 0;

  return (
    <div className="grid min-h-[calc(100vh-9rem)] gap-5 lg:grid-cols-[280px_1fr]">
      <Card className="flex max-h-[calc(100vh-9rem)] flex-col overflow-hidden">
        <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
          <div>
            <p className="text-sm font-semibold text-white">Conversations</p>
            <p className="text-[11px] text-slate-500">
              {conversationsQuery.data?.conversations.total ?? 0} total
            </p>
          </div>
          <Button aria-label="New conversation" onClick={() => setNewChatOpen(true)} size="sm">
            <Plus className="size-4" />
          </Button>
        </div>
        <div className="flex-1 space-y-1 overflow-y-auto p-2">
          {conversationsQuery.isLoading ? (
            <div className="flex justify-center py-8">
              <Spinner />
            </div>
          ) : conversationsQuery.data?.conversations.items.length ? (
            conversationsQuery.data.conversations.items.map((item) => (
              <div
                className={cn(
                  "group flex items-center gap-1 rounded-xl px-1 transition",
                  item.id === conversationId ? "bg-brand-500/15" : "hover:bg-white/[0.04]",
                )}
                key={item.id}
              >
                <Link
                  className="flex min-w-0 flex-1 items-start gap-2.5 px-2 py-2.5"
                  href={`/chat/${item.id}`}
                >
                  <MessageSquareText
                    className={cn(
                      "mt-0.5 size-4 shrink-0",
                      item.id === conversationId ? "text-brand-300" : "text-slate-500",
                    )}
                  />
                  <span className="min-w-0">
                    <span className="block truncate text-[13px] text-slate-200">{item.title}</span>
                    <span className="mt-0.5 block text-[10px] text-slate-500">
                      {item.lastMessageAt ? formatDateTime(item.lastMessageAt) : "No messages"}
                    </span>
                  </span>
                </Link>
                <button
                  aria-label="Delete conversation"
                  className="mr-1 rounded-lg p-1.5 text-slate-600 opacity-0 transition hover:bg-rose-500/15 hover:text-rose-300 group-hover:opacity-100"
                  onClick={() => setDeleteTarget({ id: item.id, title: item.title })}
                  type="button"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            ))
          ) : (
            <p className="px-3 py-8 text-center text-xs text-slate-500">
              No conversations yet. Start one with the plus button.
            </p>
          )}
        </div>
      </Card>

      <Card className="flex min-h-[calc(100vh-9rem)] flex-col overflow-hidden">
        {!conversationId ? (
          <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
            <div className="mb-5 flex size-14 items-center justify-center rounded-2xl bg-brand-500/10 text-brand-300 ring-1 ring-brand-400/15">
              <BookOpenCheck className="size-6" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">
              Ask your documents
            </h1>
            <p className="mt-2 max-w-md text-sm leading-relaxed text-slate-400">
              Choose a document scope and ask a question. Answers stream in with citations you can
              open at the exact page — or DocMind refuses when the evidence is insufficient.
            </p>
            <Button className="mt-6" onClick={() => setNewChatOpen(true)}>
              <MessageSquarePlus className="size-4" />
              New conversation
            </Button>
          </div>
        ) : conversationQuery.isLoading ? (
          <LoadingBlock label="Loading conversation" />
        ) : conversationQuery.isError || !conversation ? (
          <div className="flex flex-1 items-center justify-center p-8">
            <EmptyState
              description="This conversation does not exist or belongs to another workspace."
              title="Conversation not found"
            />
          </div>
        ) : (
          <>
            <div className="flex items-start justify-between gap-4 border-b border-white/[0.06] px-5 py-4">
              <div className="min-w-0">
                <h1 className="truncate text-lg font-semibold text-white">{title}</h1>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <Badge tone="brand">
                    {scopeCount ? `${scopeCount} document${scopeCount === 1 ? "" : "s"}` : "Whole library"}
                  </Badge>
                  <span className="text-[11px] text-slate-500">
                    Grounded answers with page-level citations
                  </span>
                </div>
              </div>
              <Button
                onClick={() => setDeleteTarget({ id: conversation.id, title: conversation.title })}
                size="sm"
                variant="ghost"
              >
                <Trash2 className="size-4" />
              </Button>
            </div>

            <div className="flex-1 space-y-6 overflow-y-auto px-5 py-6" ref={scrollRef}>
              {!localMessages.length ? (
                <div className="mx-auto max-w-lg py-10 text-center">
                  <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-white/[0.04] text-brand-300">
                    <MessageSquareText className="size-5" />
                  </div>
                  <h2 className="text-base font-semibold text-white">Start with a question</h2>
                  <p className="mt-1.5 text-sm text-slate-400">
                    Try asking about obligations, dates, findings or definitions.
                  </p>
                  <div className="mt-5 flex flex-wrap justify-center gap-2">
                    {[
                      "What are the key obligations?",
                      "Summarize the main findings",
                      "Which dates or deadlines matter?",
                    ].map((suggestion) => (
                      <button
                        className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1.5 text-xs text-slate-300 transition hover:border-brand-400/30 hover:text-white"
                        key={suggestion}
                        onClick={() => setQuestion(suggestion)}
                        type="button"
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                localMessages.map((message) => (
                  <div
                    className={cn(
                      "flex",
                      message.role === "USER" ? "justify-end" : "justify-start",
                    )}
                    key={message.id}
                  >
                    <div
                      className={cn(
                        "max-w-[88%] rounded-2xl px-4 py-3",
                        message.role === "USER"
                          ? "rounded-tr-md bg-brand-500/20 text-slate-100"
                          : "rounded-tl-md border border-white/[0.07] bg-white/[0.035]",
                      )}
                    >
                      {message.role === "ASSISTANT" ? (
                        message.content ? (
                          <div className="prose-chat">
                            <ReactMarkdown remarkPlugins={[remarkGfm]}>
                              {message.content}
                            </ReactMarkdown>
                          </div>
                        ) : (
                          <div className="flex items-center gap-2 text-sm text-slate-500">
                            <Loader2 className="size-3.5 animate-spin" />
                            Retrieving evidence and generating…
                          </div>
                        )
                      ) : (
                        <p className="whitespace-pre-wrap text-sm leading-relaxed">{message.content}</p>
                      )}
                      {message.citations.length ? (
                        <div className="mt-3 flex flex-wrap gap-2 border-t border-white/[0.06] pt-3">
                          {message.citations.map((citation) => (
                            <CitationChip citation={citation} key={citation.chunkId} />
                          ))}
                        </div>
                      ) : null}
                      {message.role === "ASSISTANT" && message.latencyMs ? (
                        <p className="mt-2 text-[10px] text-slate-600">
                          {(message.latencyMs / 1000).toFixed(1)}s · validated citations
                        </p>
                      ) : null}
                    </div>
                  </div>
                ))
              )}

              {streamError ? (
                <div className="flex items-center justify-between rounded-xl border border-rose-400/20 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                  <span>{streamError}</span>
                  <button onClick={() => setStreamError(null)} type="button">
                    <X className="size-3.5" />
                  </button>
                </div>
              ) : null}
            </div>

            <div className="border-t border-white/[0.06] p-4">
              <div className="relative">
                <Textarea
                  className="min-h-12 pr-14"
                  disabled={streaming}
                  maxLength={4000}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      void send();
                    }
                  }}
                  placeholder="Ask a question about the selected documents…"
                  rows={1}
                  value={question}
                />
                {streaming ? (
                  <Button
                    aria-label="Stop generating"
                    className="absolute bottom-2 right-2"
                    onClick={stop}
                    size="sm"
                    variant="secondary"
                  >
                    <Square className="size-3.5" />
                  </Button>
                ) : (
                  <Button
                    aria-label="Send message"
                    className="absolute bottom-2 right-2"
                    disabled={!question.trim()}
                    onClick={() => void send()}
                    size="sm"
                  >
                    <ArrowUp className="size-4" />
                  </Button>
                )}
              </div>
              <p className="mt-2 text-center text-[10px] text-slate-600">
                Answers are grounded in indexed documents. Verify important details at the cited
                page.
              </p>
            </div>
          </>
        )}
      </Card>

      <NewChatModal
        initialDocumentId={initialDocumentId}
        onClose={() => setNewChatOpen(false)}
        open={newChatOpen}
      />

      <Modal
        footer={
          <>
            <Button onClick={() => setDeleteTarget(null)} variant="ghost">
              Cancel
            </Button>
            <Button
              loading={deleteMutation.isPending}
              onClick={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
              variant="danger"
            >
              Delete conversation
            </Button>
          </>
        }
        onClose={() => setDeleteTarget(null)}
        open={Boolean(deleteTarget)}
        title="Delete this conversation?"
      >
        <p className="text-sm leading-relaxed text-slate-400">
          <span className="font-medium text-slate-200">{deleteTarget?.title}</span> and all of its
          messages and citations will be removed. This cannot be undone.
        </p>
      </Modal>
    </div>
  );
}

function NewChatModal({
  open,
  onClose,
  initialDocumentId,
}: {
  open: boolean;
  onClose: () => void;
  initialDocumentId?: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string[]>(
    initialDocumentId ? [initialDocumentId] : [],
  );

  useEffect(() => {
    if (open && initialDocumentId) setSelected([initialDocumentId]);
  }, [initialDocumentId, open]);

  const libraryQuery = useQuery({
    queryKey: ["chat-library"],
    queryFn: () => gql<{ documents: DocumentConnection }>(LIBRARY_QUERY),
    enabled: open,
  });

  const createMutation = useMutation({
    mutationFn: () =>
      gql<{ createConversation: { id: string } }>(CREATE_MUTATION, {
        title: title.trim() || null,
        documentIds: selected.length ? selected : null,
      }),
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: ["conversations"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setTitle("");
      setSelected([]);
      setSearch("");
      onClose();
      router.push(`/chat/${data.createConversation.id}`);
    },
  });

  const documents = libraryQuery.data?.documents.items ?? [];
  const filtered = documents.filter((document) =>
    document.filename.toLowerCase().includes(search.trim().toLowerCase()),
  );

  return (
    <Modal
      description="Leave the scope empty to search your whole indexed library."
      footer={
        <>
          <Button onClick={onClose} variant="ghost">
            Cancel
          </Button>
          <Button
            loading={createMutation.isPending}
            onClick={() => createMutation.mutate()}
          >
            Start conversation
          </Button>
        </>
      }
      onClose={onClose}
      open={open}
      title="New conversation"
    >
      <div className="space-y-4">
        <div>
          <Label htmlFor="chat-title">Title (optional)</Label>
          <Input
            id="chat-title"
            onChange={(event) => setTitle(event.target.value)}
            placeholder="Contract review"
            value={title}
          />
        </div>
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <Label className="mb-0">Document scope</Label>
            <span className="text-[11px] text-slate-500">{selected.length} selected</span>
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
          <div className="max-h-52 space-y-1 overflow-y-auto rounded-xl border border-white/10 bg-slate-950/40 p-2">
            {libraryQuery.isLoading ? (
              <div className="flex justify-center py-6">
                <Spinner />
              </div>
            ) : filtered.length ? (
              filtered.map((document: Document) => {
                const checked = selected.includes(document.id);
                return (
                  <button
                    className={cn(
                      "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs transition",
                      checked ? "bg-brand-500/15 text-white" : "text-slate-300 hover:bg-white/[0.05]",
                    )}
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
              <p className="px-2 py-5 text-center text-xs text-slate-500">
                {documents.length ? "No matching documents." : "Upload an indexed PDF first."}
              </p>
            )}
          </div>
        </div>
        {createMutation.isError ? (
          <p className="text-xs text-rose-300">
            {createMutation.error instanceof Error
              ? createMutation.error.message
              : "The conversation could not be created."}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
