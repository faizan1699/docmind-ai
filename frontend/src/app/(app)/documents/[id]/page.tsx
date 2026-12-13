"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  MessageSquareText,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  LoadingBlock,
  PageHeader,
  StatusBadge,
} from "@/components/ui";
import { apiBlob, apiJson } from "@/lib/api";
import { gql } from "@/lib/graphql";
import type { Document, DocumentPage } from "@/lib/types";
import { formatBytes, formatDate } from "@/lib/utils";

const DOCUMENT_QUERY = `
  query Document($id: ID!) {
    document(documentId: $id) {
      id filename originalFilename mimeType fileSize pageCount status errorMessage
      createdAt updatedAt indexedAt
    }
  }
`;

function HighlightedText({ text, query }: { text: string; query: string }) {
  const nodes = useMemo(() => {
    const needle = query.trim().slice(0, 220);
    if (!needle) return [text];
    const lower = text.toLowerCase();
    const target = needle.toLowerCase();
    const parts: React.ReactNode[] = [];
    let cursor = 0;
    let index = lower.indexOf(target);
    if (index < 0) return [text];
    let key = 0;
    while (index >= 0) {
      if (index > cursor) parts.push(text.slice(cursor, index));
      parts.push(
        <mark className="citation-highlight" key={`mark-${key++}`}>
          {text.slice(index, index + needle.length)}
        </mark>,
      );
      cursor = index + needle.length;
      index = lower.indexOf(target, cursor);
    }
    if (cursor < text.length) parts.push(text.slice(cursor));
    return parts;
  }, [query, text]);

  return <>{nodes}</>;
}

function DocumentViewer() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const documentId = params.id;
  const highlight = searchParams.get("highlight") ?? "";
  const initialPage = Math.max(1, Number(searchParams.get("page") ?? "1") || 1);
  const [page, setPage] = useState(initialPage);
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);

  useEffect(() => {
    setPage(initialPage);
  }, [initialPage]);

  const documentQuery = useQuery({
    queryKey: ["document", documentId],
    queryFn: () => gql<{ document: Document }>(DOCUMENT_QUERY, { id: documentId }),
    enabled: Boolean(documentId),
  });

  const pageQuery = useQuery({
    queryKey: ["document-page", documentId, page],
    queryFn: () => apiJson<DocumentPage>(`/api/v1/documents/${documentId}/pages/${page}`),
    enabled: Boolean(documentId),
  });

  useEffect(() => {
    let objectUrl: string | null = null;
    let active = true;
    setFileError(null);
    apiBlob(`/api/v1/documents/${documentId}/file`)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setPdfUrl(objectUrl);
      })
      .catch(() => {
        if (active) setFileError("The stored PDF could not be loaded.");
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [documentId]);

  const document = documentQuery.data?.document;
  const pageCount = document?.pageCount ?? 0;
  const pageText = pageQuery.data?.chunks.map((chunk) => chunk.content).join("\n\n") ?? "";

  if (documentQuery.isLoading) return <LoadingBlock label="Opening document" />;
  if (documentQuery.isError || !document) {
    return (
      <EmptyState
        action={
          <Link href="/documents">
            <Button variant="secondary">Back to library</Button>
          </Link>
        }
        description="The document does not exist or belongs to another workspace."
        icon={<FileText className="size-5" />}
        title="Document not found"
      />
    );
  }

  const goToPage = (next: number) => {
    const bounded = Math.min(Math.max(1, next), Math.max(1, pageCount || next));
    setPage(bounded);
  };

  return (
    <>
      <Link
        className="mb-5 inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 transition hover:text-white"
        href="/documents"
      >
        <ArrowLeft className="size-3.5" />
        Back to library
      </Link>

      <PageHeader
        actions={
          <>
            {pdfUrl ? (
              <a
                className="inline-flex h-10 items-center gap-2 rounded-xl border border-white/10 bg-white/[0.06] px-4 text-sm text-slate-100 transition hover:bg-white/[0.1]"
                download={document.filename}
                href={pdfUrl}
              >
                <Download className="size-4" />
                Download
              </a>
            ) : null}
            <Link href={`/chat?document=${document.id}`}>
              <Button>
                <MessageSquareText className="size-4" />
                Ask this document
              </Button>
            </Link>
          </>
        }
        description={`${document.pageCount ?? "—"} pages · ${formatBytes(document.fileSize)} · uploaded ${formatDate(document.createdAt)}`}
        eyebrow="Document"
        title={document.filename}
      />

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <StatusBadge status={document.status} />
        <Badge tone="neutral">Original: {document.originalFilename}</Badge>
        <Badge tone="neutral">{document.mimeType}</Badge>
        <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
          <ShieldCheck className="size-3.5 text-emerald-400" />
          Owner-scoped
        </span>
      </div>

      {document.errorMessage ? (
        <div className="mb-5 rounded-xl border border-rose-400/20 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {document.errorMessage}
        </div>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[1.25fr_0.75fr]">
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
            <p className="text-sm font-medium text-white">PDF viewer</p>
            <div className="flex items-center gap-1">
              <Button
                aria-label="Previous page"
                disabled={page <= 1}
                onClick={() => goToPage(page - 1)}
                size="sm"
                variant="ghost"
              >
                <ChevronLeft className="size-4" />
              </Button>
              <span className="min-w-16 text-center text-xs text-slate-400">
                {page} / {pageCount || "—"}
              </span>
              <Button
                aria-label="Next page"
                disabled={Boolean(pageCount) && page >= pageCount}
                onClick={() => goToPage(page + 1)}
                size="sm"
                variant="ghost"
              >
                <ChevronRight className="size-4" />
              </Button>
            </div>
          </div>
          {pdfUrl ? (
            <iframe
              className="h-[74vh] w-full bg-slate-900"
              key={`${pdfUrl}-${page}`}
              src={`${pdfUrl}#page=${page}&toolbar=1&navpanes=0`}
              title={document.filename}
            />
          ) : fileError ? (
            <div className="flex h-[60vh] items-center justify-center px-6 text-center text-sm text-rose-200">
              {fileError}
            </div>
          ) : (
            <div className="flex h-[60vh] flex-col items-center justify-center gap-3 text-sm text-slate-400">
              <FileText className="size-8 text-slate-600" />
              Loading PDF…
            </div>
          )}
        </Card>

        <Card className="flex max-h-[80vh] flex-col overflow-hidden">
          <div className="border-b border-white/[0.06] px-5 py-3">
            <p className="text-sm font-medium text-white">Page {page} text</p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Indexed chunks for citation verification
            </p>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">
            {pageQuery.isLoading ? (
              <LoadingBlock label="Loading page" />
            ) : pageQuery.isError ? (
              <p className="text-sm text-rose-200">This page could not be loaded.</p>
            ) : pageText ? (
              <div className="whitespace-pre-wrap text-[13px] leading-7 text-slate-300">
                <HighlightedText query={highlight} text={pageText} />
              </div>
            ) : (
              <p className="py-8 text-center text-sm text-slate-500">
                No extractable text was indexed for this page.
              </p>
            )}
          </div>
          {highlight ? (
            <div className="border-t border-white/[0.06] px-5 py-3 text-[11px] text-amber-200/80">
              Highlighting the cited passage from your conversation.
            </div>
          ) : null}
        </Card>
      </div>
    </>
  );
}

export default function DocumentPage() {
  return (
    <Suspense fallback={<LoadingBlock label="Opening document" />}>
      <DocumentViewer />
    </Suspense>
  );
}
