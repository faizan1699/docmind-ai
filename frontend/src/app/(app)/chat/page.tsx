"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ChatWorkspace } from "@/components/chat/chat-workspace";
import { LoadingBlock } from "@/components/ui";

function ChatIndex() {
  const params = useSearchParams();
  return <ChatWorkspace initialDocumentId={params.get("document") ?? undefined} />;
}

export default function ChatPage() {
  return (
    <Suspense fallback={<LoadingBlock label="Opening chat" />}>
      <ChatIndex />
    </Suspense>
  );
}
