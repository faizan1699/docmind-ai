"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Boxes,
  Check,
  FileText,
  FolderPlus,
  Pencil,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";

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
  Spinner,
  Textarea,
} from "@/components/ui";
import { gql } from "@/lib/graphql";
import type { Collection, CollectionConnection, Document, DocumentConnection } from "@/lib/types";
import { cn, formatDate } from "@/lib/utils";

const COLLECTIONS_QUERY = `
  query Collections($search: String) {
    collections(page: 1, pageSize: 50, search: $search) {
      total
      items { id name description documentIds documentCount createdAt updatedAt }
    }
  }
`;

const LIBRARY_QUERY = `
  query CollectionLibrary {
    documents(status: INDEXED, pageSize: 100) {
      total
      items { id filename pageCount status }
    }
  }
`;

const CREATE_MUTATION = `
  mutation CreateCollection($name: String!, $description: String, $documentIds: [ID!]) {
    createCollection(name: $name, description: $description, documentIds: $documentIds) {
      id
    }
  }
`;

const UPDATE_MUTATION = `
  mutation UpdateCollection(
    $id: ID!
    $name: String
    $description: String
    $documentIds: [ID!]
  ) {
    updateCollection(
      collectionId: $id
      name: $name
      description: $description
      documentIds: $documentIds
    ) {
      id
    }
  }
`;

const DELETE_MUTATION = `
  mutation DeleteCollection($id: ID!) {
    deleteCollection(collectionId: $id)
  }
`;

export default function CollectionsPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Collection | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Collection | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(search.trim()), 280);
    return () => window.clearTimeout(timer);
  }, [search]);

  const collectionsQuery = useQuery({
    queryKey: ["collections", debounced],
    queryFn: () =>
      gql<{ collections: CollectionConnection }>(COLLECTIONS_QUERY, {
        search: debounced || null,
      }),
  });

  const libraryQuery = useQuery({
    queryKey: ["chat-library"],
    queryFn: () => gql<{ documents: DocumentConnection }>(LIBRARY_QUERY),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => gql(DELETE_MUTATION, { id }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["collections"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setDeleteTarget(null);
    },
  });

  const documentNames = new Map(
    (libraryQuery.data?.documents.items ?? []).map((document) => [document.id, document.filename]),
  );
  const data = collectionsQuery.data?.collections;

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };

  const openEdit = (collection: Collection) => {
    setEditing(collection);
    setEditorOpen(true);
  };

  return (
    <>
      <PageHeader
        actions={
          <Button onClick={openCreate}>
            <FolderPlus className="size-4" />
            New collection
          </Button>
        }
        description="Group related documents for focused conversations and analysis. Deleting a collection never deletes its documents."
        eyebrow="Collections"
        title="Organize your evidence"
      />

      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
          <Input
            className="pl-10"
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search collections…"
            value={search}
          />
        </div>
        <Badge className="h-10 justify-center px-3">{data?.total ?? 0} collections</Badge>
      </div>

      {collectionsQuery.isLoading ? (
        <LoadingBlock label="Loading collections" />
      ) : collectionsQuery.isError ? (
        <Card className="p-6 text-sm text-rose-200">Collections could not be loaded.</Card>
      ) : !data?.items.length ? (
        <EmptyState
          action={
            <Button onClick={openCreate}>
              <Plus className="size-4" />
              Create a collection
            </Button>
          }
          description={
            debounced
              ? "No collections match this search."
              : "Create a collection for a case, project or course, then scope conversations to exactly those documents."
          }
          icon={<Boxes className="size-5" />}
          title={debounced ? "No matching collections" : "No collections yet"}
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.items.map((collection) => {
            const names = collection.documentIds
              .map((id) => documentNames.get(id))
              .filter(Boolean)
              .slice(0, 3) as string[];
            return (
              <Card className="flex flex-col p-5" key={collection.id}>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-500/10 text-brand-300">
                    <Boxes className="size-5" />
                  </div>
                  <div className="flex gap-1">
                    <button
                      aria-label="Edit collection"
                      className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white"
                      onClick={() => openEdit(collection)}
                      type="button"
                    >
                      <Pencil className="size-4" />
                    </button>
                    <button
                      aria-label="Delete collection"
                      className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-300"
                      onClick={() => setDeleteTarget(collection)}
                      type="button"
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                </div>
                <h2 className="mt-4 text-base font-semibold text-white">{collection.name}</h2>
                <p className="mt-1 line-clamp-2 min-h-10 text-sm leading-relaxed text-slate-400">
                  {collection.description || "No description"}
                </p>
                <div className="mt-4 flex-1 space-y-1.5">
                  {names.length ? (
                    names.map((name) => (
                      <div className="flex items-center gap-2 text-xs text-slate-400" key={name}>
                        <FileText className="size-3.5 shrink-0 text-slate-500" />
                        <span className="truncate">{name}</span>
                      </div>
                    ))
                  ) : (
                    <p className="text-xs text-slate-500">No documents in this collection.</p>
                  )}
                  {collection.documentCount > names.length ? (
                    <p className="text-[11px] text-slate-500">
                      +{collection.documentCount - names.length} more
                    </p>
                  ) : null}
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-white/[0.06] pt-3">
                  <Badge tone="brand">
                    {collection.documentCount} document{collection.documentCount === 1 ? "" : "s"}
                  </Badge>
                  <span className="text-[11px] text-slate-500">
                    Updated {formatDate(collection.updatedAt)}
                  </span>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      <CollectionEditor
        collection={editing}
        documents={libraryQuery.data?.documents.items ?? []}
        loadingDocuments={libraryQuery.isLoading}
        onClose={() => setEditorOpen(false)}
        open={editorOpen}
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
              Delete collection
            </Button>
          </>
        }
        onClose={() => setDeleteTarget(null)}
        open={Boolean(deleteTarget)}
        title="Delete this collection?"
      >
        <p className="text-sm leading-relaxed text-slate-400">
          <span className="font-medium text-slate-200">{deleteTarget?.name}</span> will be removed.
          The documents inside it stay in your library and are not deleted.
        </p>
      </Modal>
    </>
  );
}

function CollectionEditor({
  open,
  onClose,
  collection,
  documents,
  loadingDocuments,
}: {
  open: boolean;
  onClose: () => void;
  collection: Collection | null;
  documents: Document[];
  loadingDocuments: boolean;
}) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setName(collection?.name ?? "");
    setDescription(collection?.description ?? "");
    setSelected(collection?.documentIds ?? []);
    setSearch("");
    setError(null);
  }, [collection, open]);

  const mutation = useMutation({
    mutationFn: async () => {
      const payload = {
        name: name.trim(),
        description: description.trim(),
        documentIds: selected,
      };
      if (collection) {
        return gql(UPDATE_MUTATION, { id: collection.id, ...payload });
      }
      return gql(CREATE_MUTATION, payload);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["collections"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      onClose();
    },
    onError: (cause) =>
      setError(cause instanceof Error ? cause.message : "The collection could not be saved."),
  });

  const filtered = documents.filter((document) =>
    document.filename.toLowerCase().includes(search.trim().toLowerCase()),
  );

  return (
    <Modal
      description="Only indexed documents can be included. Membership never changes ownership."
      footer={
        <>
          <Button onClick={onClose} variant="ghost">
            Cancel
          </Button>
          <Button
            loading={mutation.isPending}
            onClick={() => {
              if (!name.trim()) {
                setError("A name is required.");
                return;
              }
              mutation.mutate();
            }}
          >
            {collection ? "Save changes" : "Create collection"}
          </Button>
        </>
      }
      onClose={onClose}
      open={open}
      title={collection ? "Edit collection" : "New collection"}
    >
      <div className="space-y-4">
        <div>
          <Label htmlFor="collection-name">Name</Label>
          <Input
            id="collection-name"
            maxLength={120}
            onChange={(event) => setName(event.target.value)}
            placeholder="Series A documents"
            value={name}
          />
        </div>
        <div>
          <Label htmlFor="collection-description">Description</Label>
          <Textarea
            id="collection-description"
            maxLength={2000}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="What belongs in this collection?"
            rows={2}
            value={description}
          />
        </div>
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <Label className="mb-0">Documents</Label>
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
          <div className="max-h-48 space-y-1 overflow-y-auto rounded-xl border border-white/10 bg-slate-950/40 p-2">
            {loadingDocuments ? (
              <div className="flex justify-center py-6">
                <Spinner />
              </div>
            ) : filtered.length ? (
              filtered.map((document) => {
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
                {documents.length ? "No matching documents." : "No indexed documents yet."}
              </p>
            )}
          </div>
        </div>
        {error ? <p className="text-xs text-rose-300">{error}</p> : null}
      </div>
    </Modal>
  );
}
