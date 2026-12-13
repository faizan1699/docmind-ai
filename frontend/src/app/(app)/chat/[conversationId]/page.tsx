"use client";

import { useParams } from "next/navigation";

import { ChatWorkspace } from "@/components/chat/chat-workspace";

export default function ConversationPage() {
  const params = useParams<{ conversationId: string }>();
  return <ChatWorkspace conversationId={params.conversationId} />;
}
