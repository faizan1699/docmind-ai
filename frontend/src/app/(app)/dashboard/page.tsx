"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Boxes,
  Files,
  MessageSquareText,
  Plus,
  Sparkles,
  Upload,
} from "lucide-react";
import Link from "next/link";

import { Button, Card, EmptyState, PageHeader, Skeleton, StatusBadge } from "@/components/ui";
import { gql } from "@/lib/graphql";
import type { ConversationSummary, Document } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";

const DASHBOARD_QUERY = `
  query Dashboard {
    documents(page: 1, pageSize: 5) {
      total
      items { id filename status pageCount createdAt updatedAt }
    }
    indexed: documents(status: INDEXED, pageSize: 1) { total }
    processing: documents(status: PROCESSING, pageSize: 1) { total }
    queued: documents(status: QUEUED, pageSize: 1) { total }
    failed: documents(status: FAILED, pageSize: 1) { total }
    conversations(page: 1, pageSize: 4) {
      total
      items { id title lastMessageAt updatedAt }
    }
    collections(page: 1, pageSize: 1) { total }
  }
`;

type DashboardData = {
  documents: { total: number; items: Document[] };
  indexed: { total: number };
  processing: { total: number };
  queued: { total: number };
  failed: { total: number };
  conversations: { total: number; items: ConversationSummary[] };
  collections: { total: number };
};

export default function DashboardPage() {
  const user = useAuthStore((state) => state.user);
  const { data, isLoading, isError } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => gql<DashboardData>(DASHBOARD_QUERY),
  });

  const firstName = user?.name.split(" ")[0] ?? "there";
  const activeIngestion = (data?.processing.total ?? 0) + (data?.queued.total ?? 0);

  return (
    <>
      <PageHeader
        actions={
          <Link href="/documents?upload=1">
            <Button>
              <Upload className="size-4" />
              Upload PDF
            </Button>
          </Link>
        }
        description="A live view of your library, conversations and grounded analysis."
        eyebrow="Workspace"
        title={`Good to see you, ${firstName}.`}
      />

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton className="h-28" key={index} />
          ))}
        </div>
      ) : isError || !data ? (
        <Card className="p-6 text-sm text-rose-200">
          The dashboard could not be loaded. Refresh the page or check the API connection.
        </Card>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              detail={
                activeIngestion > 0
                  ? `${activeIngestion} currently ingesting`
                  : `${data.indexed.total} ready for questions`
              }
              href="/documents"
              icon={<Files className="size-4" />}
              label="Documents"
              value={data.documents.total}
            />
            <StatCard
              detail={`${data.failed.total} need attention`}
              href="/documents?status=FAILED"
              icon={<Sparkles className="size-4" />}
              label="Indexed"
              value={data.indexed.total}
            />
            <StatCard
              detail="Grounded, cited conversations"
              href="/chat"
              icon={<MessageSquareText className="size-4" />}
              label="Conversations"
              value={data.conversations.total}
            />
            <StatCard
              detail="Curated document groups"
              href="/collections"
              icon={<Boxes className="size-4" />}
              label="Collections"
              value={data.collections.total}
            />
          </div>

          {data.documents.total === 0 ? (
            <div className="mt-8">
              <EmptyState
                action={
                  <Link href="/documents?upload=1">
                    <Button>
                      <Plus className="size-4" />
                      Add your first PDF
                    </Button>
                  </Link>
                }
                description="Upload a contract, paper or report. DocMind extracts every page, builds a hybrid index and makes the content available for grounded chat."
                icon={<Upload className="size-5" />}
                title="Your workspace is ready for its first document"
              />
            </div>
          ) : (
            <div className="mt-8 grid gap-6 xl:grid-cols-[1.35fr_0.65fr]">
              <Card className="overflow-hidden">
                <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
                  <div>
                    <h2 className="text-sm font-semibold text-white">Recent documents</h2>
                    <p className="mt-0.5 text-xs text-slate-500">Your latest uploads and their status</p>
                  </div>
                  <Link
                    className="inline-flex items-center gap-1 text-xs font-medium text-brand-300 hover:text-brand-200"
                    href="/documents"
                  >
                    View library <ArrowRight className="size-3.5" />
                  </Link>
                </div>
                <div className="divide-y divide-white/[0.05]">
                  {data.documents.items.map((document) => (
                    <Link
                      className="flex items-center gap-4 px-5 py-3.5 transition hover:bg-white/[0.03]"
                      href={`/documents/${document.id}`}
                      key={document.id}
                    >
                      <div className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-brand-500/10 text-brand-300">
                        <Files className="size-4" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-slate-100">{document.filename}</p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {document.pageCount ? `${document.pageCount} pages · ` : ""}
                          {formatDate(document.createdAt)}
                        </p>
                      </div>
                      <StatusBadge status={document.status} />
                    </Link>
                  ))}
                </div>
              </Card>

              <div className="space-y-6">
                <Card className="p-5">
                  <div className="flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-white">Recent conversations</h2>
                    <Link className="text-xs text-brand-300 hover:text-brand-200" href="/chat">
                      Open chat
                    </Link>
                  </div>
                  <div className="mt-4 space-y-3">
                    {data.conversations.items.length ? (
                      data.conversations.items.map((conversation) => (
                        <Link
                          className="flex items-start gap-3 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3 transition hover:bg-white/[0.05]"
                          href={`/chat/${conversation.id}`}
                          key={conversation.id}
                        >
                          <MessageSquareText className="mt-0.5 size-4 shrink-0 text-brand-300" />
                          <div className="min-w-0">
                            <p className="truncate text-sm text-slate-200">{conversation.title}</p>
                            <p className="mt-0.5 text-[11px] text-slate-500">
                              {conversation.lastMessageAt
                                ? formatDate(conversation.lastMessageAt)
                                : "No messages yet"}
                            </p>
                          </div>
                        </Link>
                      ))
                    ) : (
                      <p className="rounded-xl border border-dashed border-white/10 px-3 py-6 text-center text-xs text-slate-500">
                        Ask your first grounded question.
                      </p>
                    )}
                  </div>
                </Card>

                <Card className="p-5">
                  <h2 className="text-sm font-semibold text-white">Quick actions</h2>
                  <div className="mt-4 space-y-2">
                    {[
                      { href: "/chat", label: "Ask the library", icon: MessageSquareText },
                      { href: "/collections", label: "Build a collection", icon: Boxes },
                      { href: "/tools", label: "Summarize or study", icon: Sparkles },
                    ].map((action) => (
                      <Link
                        className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-300 transition hover:bg-white/[0.05] hover:text-white"
                        href={action.href}
                        key={action.href}
                      >
                        <action.icon className="size-4 text-brand-300" />
                        {action.label}
                        <ArrowRight className="ml-auto size-3.5 text-slate-600" />
                      </Link>
                    ))}
                  </div>
                </Card>
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}

function StatCard({
  label,
  value,
  detail,
  href,
  icon,
}: {
  label: string;
  value: number;
  detail: string;
  href: string;
  icon: React.ReactNode;
}) {
  return (
    <Link href={href}>
      <Card className="group h-full p-5 transition hover:border-brand-400/25 hover:bg-white/[0.05]">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium uppercase tracking-wider text-slate-500">{label}</span>
          <span className="flex size-8 items-center justify-center rounded-lg bg-white/[0.04] text-slate-400 transition group-hover:text-brand-300">
            {icon}
          </span>
        </div>
        <p className="mt-3 text-3xl font-semibold tracking-tight text-white">{value}</p>
        <p className="mt-1 text-xs text-slate-500">{detail}</p>
      </Card>
    </Link>
  );
}
