"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bot, ChevronRight, CircleAlert, Code2, Menu, MessageSquareText,
  Plus, RefreshCw, Send, Settings2, Square, Trash2, X,
} from "lucide-react";
import MessageView from "./MessageView";
import { loadConversations as loadLegacyConversations } from "@/lib/storage";
import {
  deleteConversation, listConversations, loadConversation, loadPreferences,
  saveConversation, savePreferences,
} from "@/lib/memory";
import { readEventStream } from "@/lib/stream";
import type {
  ChatMessage, Conversation, HealthResponse, StreamEvent, UserPreferences,
} from "@/lib/types";

type ConnectionState = "checking" | "online" | "offline" | "missing";
type Metrics = { generatedTokens: number; tokensPerSecond: number };
const MIGRATION_MARKER = "localcodingai-sqlite-imported-v1";
const emptyPreferences: UserPreferences = { language: "", framework: "", code_style: "" };

function id() { return crypto.randomUUID(); }
function timestamp() { return Date.now(); }
function conciseTitle(prompt: string) {
  const title = prompt.replace(/\s+/g, " ").trim();
  return title.length > 36 ? `${title.slice(0, 36)}…` : title;
}

export default function ChatShell() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [loadingChat, setLoadingChat] = useState(false);
  const [draft, setDraft] = useState("");
  const [generating, setGenerating] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [connection, setConnection] = useState<ConnectionState>("checking");
  const [modelName, setModelName] = useState("qwen2.5-coder:3b");
  const [error, setError] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [preferences, setPreferences] = useState<UserPreferences>(emptyPreferences);
  const [savingSettings, setSavingSettings] = useState(false);
  const [settingsMessage, setSettingsMessage] = useState("");
  const controllerRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const sendingRef = useRef(false);

  const activeChat = conversations.find((chat) => chat.id === activeId) ?? null;

  const checkHealth = useCallback(async () => {
    setConnection("checking");
    try {
      const response = await fetch("/api/health", { cache: "no-store" });
      if (!response.ok) throw new Error("API unavailable");
      const health = (await response.json()) as HealthResponse;
      setModelName(health.configured_model ?? "qwen2.5-coder:3b");
      setConnection(
        health.ollama !== "connected" ? "offline" :
        health.model_installed ? "online" : "missing",
      );
    } catch {
      setConnection("offline");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        let summaries = await listConversations();
        // Import Stage 2 browser history only once. Missing IDs only; never overwrite SQLite.
        let hasImported = false;
        try { hasImported = localStorage.getItem(MIGRATION_MARKER) === "done"; } catch { /* unavailable */ }
        if (!hasImported) {
          const oldChats = loadLegacyConversations();
          const knownIds = new Set(summaries.map((chat) => chat.id));
          for (const old of oldChats) {
            if (!knownIds.has(old.id)) await saveConversation(old);
          }
          try { localStorage.setItem(MIGRATION_MARKER, "done"); } catch { /* unavailable */ }
          summaries = await listConversations();
        }
        const first = summaries.length ? await loadConversation(summaries[0].id) : null;
        const prefs = await loadPreferences();
        if (cancelled) return;
        setConversations(summaries.map((summary) =>
          first?.id === summary.id ? first : { ...summary, messages: [] },
        ));
        setActiveId(first?.id ?? null);
        setPreferences(prefs);
        setReady(true);
      } catch (reason) {
  if (!cancelled) {
    setError(
      `SQLite memory unavailable: ${
        reason instanceof Error ? reason.message : String(reason)
      }`
    );

    setReady(true);
  }
}
      if (!cancelled) void checkHealth();
    }, 0);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [checkHealth]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: generating ? "auto" : "smooth" });
  }, [activeChat?.messages, generating]);

  useEffect(() => { inputRef.current?.focus(); }, [activeId]);

  function newChat() {
    if (generating || loadingChat) return;
    setActiveId(null);
    setDraft("");
    setMetrics(null);
    setError("");
    setSidebarOpen(false);
    inputRef.current?.focus();
  }

  async function selectChat(chatId: string) {
    if (generating || loadingChat || !ready) return;
    setLoadingChat(true);
    setError("");
    try {
      const chat = await loadConversation(chatId);
      setConversations((previous) => previous.map((item) => item.id === chatId ? chat : item));
      setActiveId(chatId);
      setMetrics(null);
      setSidebarOpen(false);
    } catch (reason) {
      setError(`Could not open conversation: ${reason instanceof Error ? reason.message : String(reason)}`);
    } finally {
      setLoadingChat(false);
    }
  }

  async function deleteChat(chatId: string) {
    if (generating || loadingChat || !ready) return;
    if (!window.confirm("Permanently delete this conversation from SQLite?")) return;
    try {
      await deleteConversation(chatId);
      const remaining = conversations.filter((chat) => chat.id !== chatId);
      setConversations(remaining);
      // New-chat view prevents showing a sidebar summary without its messages.
      if (activeId === chatId) setActiveId(null);
      setMetrics(null);
      setError("");
    } catch (reason) {
      setError(`Delete failed: ${reason instanceof Error ? reason.message : String(reason)}`);
    }
  }

  function appendToAssistant(chatId: string, assistantId: string, chunk: string) {
    if (!chunk) return;
    setConversations((previous) => previous.map((chat) =>
      chat.id !== chatId ? chat : {
        ...chat,
        updatedAt: timestamp(),
        messages: chat.messages.map((msg) =>
          msg.id === assistantId ? { ...msg, content: msg.content + chunk } : msg,
        ),
      },
    ));
  }

  async function sendMessage() {
    const prompt = draft.trim();
    if (!ready || !prompt || generating || sendingRef.current || prompt.length > 50000) return;
    sendingRef.current = true;
    setGenerating(true);
    setError("");
    setMetrics(null);

    const chatId = activeId ?? id();
    const now = timestamp();
    const userMessage: ChatMessage = { id: id(), role: "user", content: prompt, createdAt: now };
    const assistantMessage: ChatMessage = { id: id(), role: "assistant", content: "", createdAt: now + 1 };
    const priorMessages = activeChat?.messages ?? [];
    const startChat: Conversation = {
      id: chatId,
      title: activeChat?.title ?? conciseTitle(prompt),
      updatedAt: now,
      messages: [...priorMessages, userMessage],
    };
    const apiMessages = startChat.messages
      .filter((message) => message.content.trim())
      .slice(-24)
      .map(({ role, content }) => ({ role, content }));
    let persistedStart = false;
    let completedContent = "";
    let pendingText = "";
    let lastFlush = 0;
    const controller = new AbortController();
    controllerRef.current = controller;

    function flush() {
      if (!pendingText) return;
      appendToAssistant(chatId, assistantMessage.id, pendingText);
      pendingText = "";
      lastFlush = performance.now();
    }

    try {
      // Commit the user message first. A crash during inference will not lose the prompt.
      await saveConversation(startChat);
      persistedStart = true;
      setConversations((previous) => [
        { ...startChat, messages: [...startChat.messages, assistantMessage] },
        ...previous.filter((chat) => chat.id !== chatId),
      ]);
      setActiveId(chatId);
      setDraft("");

      const response = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: apiMessages }),
        signal: controller.signal,
      });
      if (!response.ok) {
        const result = await response.json().catch(() => ({})) as { error?: string };
        throw new Error(result.error ?? `Chat request failed: HTTP ${response.status}`);
      }

      await readEventStream(response, (event: StreamEvent) => {
        if (event.type === "token") {
          completedContent += event.content;
          pendingText += event.content;
          if (performance.now() - lastFlush >= 75) flush();
        } else if (event.type === "done") {
          flush();
          setMetrics({
            generatedTokens: event.generated_tokens,
            tokensPerSecond: event.tokens_per_second,
          });
        } else if (event.type === "error") {
          throw new Error(event.message);
        }
      });
      flush();
    } catch (reason) {
      flush();
      setError(
        controller.signal.aborted ? "Generation stopped. Partial response will be saved." :
        reason instanceof Error ? reason.message : "Unknown generation error",
      );
      if (!controller.signal.aborted) void checkHealth();
    } finally {
      if (persistedStart) {
        const finalChat: Conversation = {
          ...startChat,
          updatedAt: timestamp(),
          messages: [
            ...startChat.messages,
            ...(completedContent ? [{ ...assistantMessage, content: completedContent }] : []),
          ],
        };
        setConversations((previous) => [
          finalChat, ...previous.filter((chat) => chat.id !== chatId),
        ]);
        try {
          // One database write per completed/aborted turn, not one per streamed token.
          await saveConversation(finalChat);
        } catch (reason) {
          setError(`The answer is visible but SQLite could not save it: ${reason instanceof Error ? reason.message : String(reason)}`);
        }
      }
      controllerRef.current = null;
      sendingRef.current = false;
      setGenerating(false);
    }
  }

  async function persistSettings() {
    setSavingSettings(true);
    setSettingsMessage("");
    try {
      const saved = await savePreferences(preferences);
      setPreferences(saved);
      setSettingsMessage("Preferences saved in SQLite. They will guide future answers.");
    } catch (reason) {
      setSettingsMessage(`Save failed: ${reason instanceof Error ? reason.message : String(reason)}`);
    } finally {
      setSavingSettings(false);
    }
  }

  function onComposerKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void sendMessage();
    }
  }

  const connectionText =
    connection === "online" ? "Connected" :
    connection === "checking" ? "Checking" :
    connection === "missing" ? "Model missing" : "Offline";

  return (
    <div className="app-shell">
      {sidebarOpen && (
        <button className="mobile-backdrop" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} />
      )}
      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
        <div className="brand-row">
          <div className="brand-symbol"><Code2 size={20} /></div>
          <span className="brand-name">LocalCoding<span>AI</span></span>
          <button className="icon-button mobile-close" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)}>
            <X size={18} />
          </button>
        </div>
        <button className="new-chat" onClick={newChat} disabled={generating || loadingChat || !ready}>
          <Plus size={17} /> New chat <ChevronRight size={16} className="new-chat-right" />
        </button>
        <div className="sidebar-label">CONVERSATIONS (SQLITE)</div>
        <div className="chat-history">
          {conversations.length === 0 && <div className="sidebar-empty">Your saved chats will appear here.</div>}
          {conversations.map((chat) => (
            <div className={`history-entry ${activeId === chat.id ? "history-active" : ""}`} key={chat.id}>
              <button
                className="history-select"
                disabled={generating || loadingChat}
                onClick={() => void selectChat(chat.id)}
                title={chat.title}
              >
                <MessageSquareText size={16} />
                <span>{chat.title}</span>
              </button>
              <button
                className="history-delete"
                title="Delete conversation"
                aria-label={`Delete ${chat.title}`}
                disabled={generating || loadingChat}
                onClick={() => void deleteChat(chat.id)}
              >
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </div>
        <div className="sidebar-footer">
          <div className="footer-avatar"><Bot size={18} /></div>
          <div><strong>Personal workspace</strong><span>SQLite · D: drive</span></div>
          <button className="icon-button" title="Coding preferences" aria-label="Coding preferences"
            disabled={!ready || generating} onClick={() => { setSettingsMessage(""); setSettingsOpen(true); }}>
            <Settings2 size={17} />
          </button>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button mobile-menu" aria-label="Open sidebar" onClick={() => setSidebarOpen(true)}>
              <Menu size={20} />
            </button>
            <div className="topbar-model">
              <span className="model-label">LocalCodingAI</span>
              <span className="model-name">{modelName}</span>
            </div>
          </div>
          <div className="topbar-status">
            <span className={`status-dot status-${connection}`} />
            <span>{connectionText}</span>
            <button className="icon-button" onClick={() => void checkHealth()} aria-label="Refresh connection" title="Refresh connection">
              <RefreshCw size={15} />
            </button>
          </div>
        </header>

        <section className="conversation-area" aria-label="Conversation messages">
          <div className="conversation-inner">
            {!ready || loadingChat ? (
              <div className="welcome-screen"><h1>Loading saved conversations…</h1></div>
            ) : !activeChat || activeChat.messages.length === 0 ? (
              <div className="welcome-screen">
                <div className="welcome-icon"><Code2 size={32} /></div>
                <div className="welcome-eyebrow">YOUR PERSONAL CODING ASSISTANT</div>
                <h1>What are we building today?</h1>
                <p>Write code, debug problems, explore architecture, and plan applications — powered by a local AI model on your laptop.</p>
                <div className="suggestions">
                  {[
                    "Design a FastAPI project architecture",
                    "Write clean Python code with tests",
                    "Explain how React hooks work",
                    "Help debug a TypeScript error",
                  ].map((prompt) => (
                    <button key={prompt} onClick={() => { setDraft(prompt); inputRef.current?.focus(); }}>
                      <Code2 size={15} /> {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="messages-list">
                {activeChat.messages.map((message) => (
                  <MessageView key={message.id} message={message}
                    isStreaming={generating && message === activeChat.messages[activeChat.messages.length - 1] && message.role === "assistant"} />
                ))}
                <div ref={bottomRef} />
              </div>
            )}
          </div>
        </section>

        <div className="composer-section">
          {error && <div className="error-banner"><CircleAlert size={16} /><span>{error}</span><button title="Dismiss" onClick={() => setError("")}><X size={15} /></button></div>}
          {metrics && <div className="metrics-line">{metrics.generatedTokens} tokens · {metrics.tokensPerSecond.toFixed(2)} tokens/sec</div>}
          <div className="composer-card">
            <textarea
              ref={inputRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onComposerKeyDown}
              placeholder="Ask LocalCodingAI to write, explain, or debug code..."
              disabled={generating || !ready || loadingChat}
              rows={3}
              maxLength={50000}
              aria-label="Message to LocalCodingAI"
            />
            <div className="composer-bottom">
              <div className="composer-hint">Enter to send · Shift+Enter for new line</div>
              {generating ? (
                <button className="send-button stop-button" onClick={() => controllerRef.current?.abort()} title="Stop generation" aria-label="Stop generation">
                  <Square size={17} fill="currentColor" />
                </button>
              ) : (
                <button className="send-button" disabled={!draft.trim() || !ready || loadingChat} onClick={() => void sendMessage()} title="Send message" aria-label="Send message">
                  <Send size={18} />
                </button>
              )}
            </div>
          </div>
          <p className="privacy-note">Runs locally · Completed conversations and coding preferences are stored in SQLite on this laptop</p>
        </div>
      </main>

      {settingsOpen && (
        <div className="settings-backdrop" onClick={() => setSettingsOpen(false)}>
          <div className="settings-dialog" role="dialog" aria-modal="true" aria-label="Coding preferences"
            onClick={(event) => event.stopPropagation()}>
            <div className="settings-heading"><h2>Coding preferences</h2>
              <button className="icon-button" aria-label="Close settings" onClick={() => setSettingsOpen(false)}><X size={18} /></button>
            </div>
            <p>These settings are saved in SQLite and supplied to the coding model for future requests.</p>
            <label>Preferred language
              <input value={preferences.language} maxLength={100} placeholder="e.g. Python, TypeScript"
                onChange={(event) => setPreferences((p) => ({ ...p, language: event.target.value }))} />
            </label>
            <label>Preferred framework
              <input value={preferences.framework} maxLength={100} placeholder="e.g. FastAPI, React"
                onChange={(event) => setPreferences((p) => ({ ...p, framework: event.target.value }))} />
            </label>
            <label>Coding style and conventions
              <textarea value={preferences.code_style} maxLength={500} rows={4}
                placeholder="e.g. Type hints, pytest, clear filenames, comments on nontrivial logic"
                onChange={(event) => setPreferences((p) => ({ ...p, code_style: event.target.value }))} />
            </label>
            {settingsMessage && <p className="settings-feedback">{settingsMessage}</p>}
            <button className="settings-save" onClick={() => void persistSettings()} disabled={savingSettings}>
              {savingSettings ? "Saving…" : "Save preferences"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
