import { apiRequest } from "./client";

export type ChatMode = "chat" | "draft_workpaper";
export type ChatMessage = {
  id: number;
  engagement_id: number;
  user_id: number;
  conversation_id: number | null;
  criterion_id: number | null;
  role: "user" | "assistant";
  mode: ChatMode;
  content: string;
  status: "OK" | "BLOCKED" | "FAILED";
  prompt_version: string;
  model: string;
  created_at: string;
};
export type Conversation = {
  id: number;
  engagement_id: number;
  user_id: number;
  criterion_id: number | null;
  title: string;
  created_at: string;
  updated_at: string;
};
export type DraftProcedure = { procedure_ref: string; response: string; evidence_ids: number[] };
export type DraftWorkpaper = {
  procedures: DraftProcedure[];
  narrative: string;
  suggested_result: "IN_PLACE" | "NOT_IN_PLACE" | "NOT_APPLICABLE" | "NOT_TESTED";
  justification: string;
  gaps: string[];
};
export type ChatResponse = {
  message_id: number;
  conversation_id: number;
  answer: string | null;
  draft: DraftWorkpaper | null;
  cited_evidence_ids: number[];
  invalid_citations: number[];
  truncated: boolean;
  status: "OK";
};
export type ChatRequest = {
  message: string;
  mode?: ChatMode;
  criterion_id?: number;
  evidence_ids?: number[];
  notes?: string;
  conversation_id?: number;
};

export const getChat = (id: number, limit = 200) =>
  apiRequest<ChatMessage[]>(`/api/engagements/${id}/chat?limit=${limit}`);
export const sendChat = (id: number, body: ChatRequest) =>
  apiRequest<ChatResponse>(`/api/engagements/${id}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
export const getConversations = (id: number) =>
  apiRequest<Conversation[]>(`/api/engagements/${id}/chat/conversations`);
export const getConversationMessages = (id: number, conversationId: number) =>
  apiRequest<ChatMessage[]>(`/api/engagements/${id}/chat/conversations/${conversationId}/messages`);
export const deleteConversation = (id: number, conversationId: number) =>
  apiRequest<void>(`/api/engagements/${id}/chat/conversations/${conversationId}`, {
    method: "DELETE",
  });
