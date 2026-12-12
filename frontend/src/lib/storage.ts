import type { Conversation } from "./types";

const STORAGE_KEY = "localcodingai-chats-v1";
const MAX_CONVERSATIONS = 25;
const MAX_MESSAGES_PER_CHAT = 40;

export function loadConversations(): Conversation[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const data: unknown = JSON.parse(raw);
    if (!Array.isArray(data)) return [];
    return data
      .filter((item): item is Conversation =>
        item !== null &&
        typeof item === "object" &&
        typeof item.id === "string" &&
        typeof item.title === "string" &&
        Array.isArray(item.messages),
      )
      .slice(0, MAX_CONVERSATIONS);
  } catch {
    return [];
  }
}

export function saveConversations(conversations: Conversation[]): void {
  if (typeof window === "undefined") return;
  try {
    const limited = conversations.slice(0, MAX_CONVERSATIONS).map((chat) => ({
      ...chat,
      messages: chat.messages.slice(-MAX_MESSAGES_PER_CHAT),
    }));
    localStorage.setItem(STORAGE_KEY, JSON.stringify(limited));
  } catch {
    // Browser storage can be disabled or full. The active chat remains in memory.
    console.warn("LocalCodingAI: browser storage unavailable or full");
  }
}
