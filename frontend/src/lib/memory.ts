import type { Conversation, UserPreferences } from "./types";

export type ConversationSummary = Pick<Conversation, "id" | "title" | "updatedAt">;

async function api<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  const response = await fetch(`/api/memory/${path}`, {
    method,
    headers: data === undefined ? undefined : { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
    cache: "no-store",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string; error?: string };
    throw new Error(body.detail ?? body.error ?? `Memory request failed: HTTP ${response.status}`);
  }
  return response.status === 204 ? (undefined as T) : (response.json() as Promise<T>);
}

export async function listConversations(): Promise<ConversationSummary[]> {
  const result = await api<{ conversations: ConversationSummary[] }>("conversations");
  return result.conversations;
}

export function loadConversation(id: string): Promise<Conversation> {
  return api<Conversation>(`conversations/${encodeURIComponent(id)}`);
}

export function saveConversation(conversation: Conversation): Promise<{ saved: boolean }> {
  return api<{ saved: boolean }>(
    `conversations/${encodeURIComponent(conversation.id)}`, "PUT", conversation,
  );
}

export function deleteConversation(id: string): Promise<void> {
  return api<void>(`conversations/${encodeURIComponent(id)}`, "DELETE");
}

export function loadPreferences(): Promise<UserPreferences> {
  return api<UserPreferences>("preferences");
}

export function savePreferences(preferences: UserPreferences): Promise<UserPreferences> {
  return api<UserPreferences>("preferences", "PUT", preferences);
}
