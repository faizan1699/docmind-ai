"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Download,
  FileText,
  Pencil,
  Plus,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Label,
  LoadingBlock,
  Modal,
  PageHeader,
  StatusBadge,
} from "@/components/ui";
import { ApiError, apiJson } from "@/lib/api";
import { gql } from "@/lib/graphql";
import type { Document, DocumentConnection, DocumentStatus } from "@/lib/types";
import { formatBytes, formatDate } from "@/lib/utils";

const DOCUMENTS_QUERY = `
  query Documents($page: Int, $pageSize: Int, $search: String, $status: DocumentStatus) {
    documents(page: $page, pageSize: $pageSize, search: $search, status: $status) {
      total
      page
      pageSize
      pages
      hasNext
      items {
        id filename originalFilename mimeType fileSize pageCount status errorMessage
        createdAt updatedAt indexedAt
      }
    }
  }
`;

const RENAME_MUTATION = `
  mutation RenameDocument($id: ID!, $filename: String!) {
    renameDocument(documentId: $id, filename: $filename) { id filename }
  }
`;

const DELETE_MUTATION = `
  mutation DeleteDocument($id: ID!) {
    deleteDocument(documentId: $id)
  }
`;

const statuses: { value: DocumentStatus | ""; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "INDEXED", label: "Indexed" },
  { value: "PROCESSING", label: "Processing" },
  { value: "QUEUED", label: "Queued" },
  { value: "FAILED", label: "Failed" },
];

function LibraryContent() {
  const params = useSearchParams();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [status, setStatus] = useState<DocumentStatus | "">(
    (params.get("status") as DocumentStatus | null) ?? "",
  );
  const [page, setPage] = useState(1);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [renameTarget, setRenameTarget] = useState<Document | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Document | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setPage(1);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (params.get("upload") === "1") {
      setUploadOpen(true);
      router.replace("/documents", { scroll: false });
    }
  }, [params, router]);

  const documentsQuery = useQuery({
    queryKey: ["documents", page, debouncedSearch, status],
    queryFn: () =>
      gql<{ documents: DocumentConnection }>(DOCUMENTS_QUERY, {
        page,
        pageSize: 12,
        search: debouncedSearch || null,
        status: status || null,
      }),
    refetchInterval: (query) => {
      const items = query.state.data?.documents.items ?? [];
      return items.some((item) =>
        ["UPLOADED", "QUEUED", "PROCESSING"].includes(item.status),
      )
        ? 3000
        : false;
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, filename }: { id: string; filename: string }) =>
      gql(RENAME_MUTATION, { id, filename }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setRenameTarget(null);
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : "Rename failed."),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => gql(DELETE_MUTATION, { id }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setDeleteTarget(null);
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : "Delete failed."),
  });

  const upload = async (file: File) => {
    setError(null);
    setBusy(true);
    const formData = new FormData();
    formData.append("file", file);
    try {
      await apiJson("/api/v1/documents/upload", { method: "POST", body: formData });
      setUploadOpen(false);
      setPage(1);
      setSearch("");
      setStatus("");
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "The PDF could not be uploaded.");
    } finally {
      setBusy(false);
    }
  };

  const data = documentsQuery.data?.documents;
  const hasFilters = Boolean(debouncedSearch || status);

  return (
    <>
      <PageHeader
        actions={
          <Button onClick={() => setUploadOpen(true)}>
            <Plus className="size-4" />
            Upload PDF
          </Button>
        }
        description="Upload PDFs, follow ingestion and manage the documents available to chat and tools."
        eyebrow="Library"
        title="Your documents"
      />

      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
          <Input
            className="pl-10"
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search filenames…"
            value={search}
          />
        </div>
        <select
          className="h-10 rounded-xl border border-white/10 bg-slate-950/60 px-3 text-sm text-slate-200 outline-none focus:border-brand-400/60"
          onChange={(event) => {
            setStatus(event.target.value as DocumentStatus | "");
            setPage(1);
          }}
          value={status}
        >
          {statuses.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <Badge className="h-10 justify-center px-3" tone="neutral">
          {data?.total ?? 0} documents
        </Badge>
      </div>

      {error ? (
        <div className="mb-4 flex items-center justify-between rounded-xl border border-rose-400/20 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
          {error}
          <button className="text-rose-100/70 hover:text-white" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      {documentsQuery.isLoading ? (
        <LoadingBlock label="Loading library" />
      ) : documentsQuery.isError ? (
        <Card className="p-6 text-sm text-rose-200">The library could not be loaded.</Card>
      ) : !data?.items.length ? (
        <EmptyState
          action={
            hasFilters ? (
              <Button
                onClick={() => {
                  setSearch("");
                  setStatus("");
                }}
                variant="secondary"
              >
                Clear filters
              </Button>
            ) : (
              <Button onClick={() => setUploadOpen(true)}>
                <Upload className="size-4" />
                Upload a PDF
              </Button>
            )
          }
          description={
            hasFilters
              ? "No documents match the current search and status filter."
              : "Add a contract, report or research paper. Ingestion runs in the background and status updates automatically."
          }
          icon={<FileText className="size-5" />}
          title={hasFilters ? "No matches" : "No documents yet"}
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="hidden grid-cols-[1fr_110px_100px_150px_96px] gap-3 border-b border-white/[0.06] px-5 py-3 text-[11px] font-medium uppercase tracking-wider text-slate-500 md:grid">
            <span>Document</span>
            <span>Status</span>
            <span>Size</span>
            <span>Uploaded</span>
            <span className="text-right">Actions</span>
          </div>
          <div className="divide-y divide-white/[0.05]">
            {data.items.map((document) => (
              <div
                className="grid grid-cols-1 gap-3 px-5 py-4 transition hover:bg-white/[0.025] md:grid-cols-[1fr_110px_100px_150px_96px] md:items-center"
                key={document.id}
              >
                <Link className="flex min-w-0 items-center gap-3" href={`/documents/${document.id}`}>
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-brand-500/10 text-brand-300">
                    <FileText className="size-4" />
                  </span>
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-slate-100">
                      {document.filename}
                    </span>
                    <span className="mt-0.5 block text-xs text-slate-500">
                      {document.pageCount ? `${document.pageCount} pages` : "Page count pending"}
                      {document.errorMessage ? ` · ${document.errorMessage}` : ""}
                    </span>
                  </span>
                </Link>
                <div>
                  <StatusBadge status={document.status} />
                </div>
                <span className="text-xs text-slate-400">{formatBytes(document.fileSize)}</span>
                <span className="text-xs text-slate-400">{formatDate(document.createdAt)}</span>
                <div className="flex items-center justify-end gap-1">
                  <Link
                    aria-label={`Download ${document.filename}`}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white"
                    href={`/documents/${document.id}`}
                    title="Open viewer"
                  >
                    <Download className="size-4" />
                  </Link>
                  <button
                    aria-label={`Rename ${document.filename}`}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white"
                    onClick={() => {
                      setRenameTarget(document);
                      setRenameValue(document.filename);
                    }}
                    type="button"
                  >
                    <Pencil className="size-4" />
                  </button>
                  <button
                    aria-label={`Delete ${document.filename}`}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-300"
                    onClick={() => setDeleteTarget(document)}
                    type="button"
                  >
                    <Trash2 className="size-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
          <div className="flex items-center justify-between border-t border-white/[0.06] px-5 py-3">
            <p className="text-xs text-slate-500">
              Page {data.page} of {Math.max(1, data.pages)}
            </p>
            <div className="flex gap-2">
              <Button
                disabled={data.page <= 1}
                onClick={() => setPage((current) => Math.max(1, current - 1))}
                size="sm"
                variant="secondary"
              >
                Previous
              </Button>
              <Button
                disabled={!data.hasNext}
                onClick={() => setPage((current) => current + 1)}
                size="sm"
                variant="secondary"
              >
                Next
              </Button>
            </div>
          </div>
        </Card>
      )}

      <Modal
        description="PDF only, validated by magic bytes. Ingestion starts immediately."
        onClose={() => {
          if (!busy) setUploadOpen(false);
        }}
        open={uploadOpen}
        title="Upload a document"
      >
        <label
          className="flex cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed border-white/15 bg-slate-950/40 px-6 py-12 text-center transition hover:border-brand-400/40 hover:bg-brand-500/[0.04]"
          htmlFor="document-upload"
        >
          <span className="mb-4 flex size-12 items-center justify-center rounded-2xl bg-brand-500/10 text-brand-300">
            <Upload className="size-5" />
          </span>
          <span className="text-sm font-medium text-white">
            {busy ? "Uploading…" : "Choose a PDF or drop it here"}
          </span>
          <span className="mt-1 text-xs text-slate-500">
            The file is stored privately under your account.
          </span>
          <input
            accept="application/pdf,.pdf"
            className="hidden"
            disabled={busy}
            id="document-upload"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
              event.target.value = "";
            }}
            type="file"
          />
        </label>
      </Modal>

      <Modal
        footer={
          <>
            <Button onClick={() => setRenameTarget(null)} variant="ghost">
              Cancel
            </Button>
            <Button
              loading={renameMutation.isPending}
              onClick={() => {
                if (!renameTarget) return;
                const filename = renameValue.trim();
                if (!filename) return;
                renameMutation.mutate({ id: renameTarget.id, filename });
              }}
            >
              Save name
            </Button>
          </>
        }
        onClose={() => setRenameTarget(null)}
        open={Boolean(renameTarget)}
        title="Rename document"
      >
        <Label htmlFor="rename-filename">Display name</Label>
        <Input
          id="rename-filename"
          onChange={(event) => setRenameValue(event.target.value)}
          value={renameValue}
        />
      </Modal>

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
              Delete permanently
            </Button>
          </>
        }
        onClose={() => setDeleteTarget(null)}
        open={Boolean(deleteTarget)}
        title="Delete this document?"
      >
        <p className="text-sm leading-relaxed text-slate-400">
          <span className="font-medium text-slate-200">{deleteTarget?.filename}</span> will be
          removed from the library, its chunks and vectors deleted, and the stored PDF removed.
          This cannot be undone.
        </p>
      </Modal>
    </>
  );
}

export default function DocumentsPage() {
  return (
    <Suspense fallback={<LoadingBlock label="Loading library" />}>
      <LibraryContent />
    </Suspense>
  );
}
