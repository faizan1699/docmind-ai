export type User = {
  id: string;
  email: string;
  name: string;
  role: "USER" | "ADMIN";
  is_verified: boolean;
  is_active: boolean;
  created_at: string;
};

export type DocumentStatus = "UPLOADED" | "QUEUED" | "PROCESSING" | "INDEXED" | "FAILED";

export type Document = {
  id: string;
  filename: string;
  originalFilename: string;
  mimeType: string;
  fileSize: number;
  pageCount: number | null;
  status: DocumentStatus;
  errorMessage: string | null;
  createdAt: string;
  updatedAt: string;
  indexedAt: string | null;
};

export type DocumentConnection = {
  items: Document[];
  total: number;
  page: number;
  pageSize: number;
  pages: number;
  hasNext: boolean;
};

export type SearchHit = {
  documentId: string;
  filename: string;
  pageNumber: number;
  chunkIndex: number;
  snippet: string;
  score: number;
  matchType: "SEMANTIC" | "KEYWORD" | "HYBRID";
};

export type SearchConnection = {
  items: SearchHit[];
  total: number;
  page: number;
  pageSize: number;
  pages: number;
  hasNext: boolean;
};

export type Citation = {
  documentId: string;
  filename: string;
  page: number;
  chunkIndex: number;
  chunkId: string;
  excerpt: string;
};

export type Message = {
  id: string;
  role: "USER" | "ASSISTANT" | "SYSTEM";
  content: string;
  citations: Citation[];
  modelName: string | null;
  latencyMs: number | null;
  createdAt: string;
};

export type ConversationSummary = {
  id: string;
  title: string;
  documentIds: string[];
  lastMessageAt: string | null;
  createdAt: string;
  updatedAt: string;
};

export type ConversationDetail = ConversationSummary & {
  messages: Message[];
};

export type ConversationConnection = {
  items: ConversationSummary[];
  total: number;
  page: number;
  pageSize: number;
  pages: number;
  hasNext: boolean;
};

export type Collection = {
  id: string;
  name: string;
  description: string | null;
  documentIds: string[];
  documentCount: number;
  createdAt: string;
  updatedAt: string;
};

export type CollectionConnection = {
  items: Collection[];
  total: number;
  page: number;
  pageSize: number;
  pages: number;
  hasNext: boolean;
};

export type ToolItem = {
  title: string;
  content: string;
  citations: Citation[];
  options: string[];
  answer: string | null;
  explanation: string | null;
};

export type ToolResult = {
  tool: string;
  title: string;
  overview: string;
  items: ToolItem[];
  citations: Citation[];
};

export type DocumentPage = {
  document_id: string;
  page_number: number;
  page_count: number | null;
  chunks: { chunk_index: number; page_number: number; content: string }[];
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
};
