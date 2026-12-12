"use client";

import { useEffect, useRef, useState } from "react";
import { FolderSearch, Search, Play, Square, RefreshCw } from "lucide-react";
import styles from "./RepositoryPanel.module.css";

type Source = { path: string; line: number; kind: string };
type Result = Source & { snippet: string; score: number };
type Message = { role: "user" | "assistant"; content: string };
type Stats = { files: number; symbols: number; chunks: number; truncated: boolean };

type IndexResponse = { project: string; files: number; symbols: number; chunks: number; truncated: boolean; semantic_ready: boolean };
type SearchResponse = { results: Result[]; warning: string | null };
type Event = { type: "token"; content: string } |
  { type: "done"; generated_tokens: number; tokens_per_second: number } |
  { type: "error"; message: string } |
  { type: "sources"; sources: Source[] };

async function json<T>(path: string, payload?: unknown): Promise<T> {
  const response = await fetch(`/api/repository/${path}`, {
    method: payload === undefined ? "GET" : "POST",
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
  });
  const value = await response.json() as { detail?: string; error?: string };
  if (!response.ok) throw new Error(value.detail ?? value.error ?? `HTTP ${response.status}`);
  return value as T;
}

export default function RepositoryPanel() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [stats, setStats] = useState<Stats | null>(null);
  const [semanticIndex, setSemanticIndex] = useState(false);
  const [semanticQuery, setSemanticQuery] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Result[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [status, setStatus] = useState("Place a project folder under D:\\LocalCodingAI\\workspaces, then refresh.");
  const [busy, setBusy] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [speed, setSpeed] = useState<number | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void json<{ projects: string[] }>("projects")
        .then(data => { setProjects(data.projects); setProject(data.projects[0] ?? ""); })
        .catch(err => setStatus(String(err)));
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  async function refresh() {
    try {
      const data = await json<{ projects: string[] }>("projects");
      setProjects(data.projects);
      setProject(p => data.projects.includes(p) ? p : (data.projects[0] ?? ""));
      setStatus(`${data.projects.length} project folders available.`);
    } catch (err) { setStatus(String(err)); }
  }

  async function index() {
    if (!project || busy || streaming) return;
    setBusy(true);
    setStatus("Scanning and indexing. Semantic mode also generates embeddings locally.");
    try {
      const result = await json<IndexResponse>("index", { project, semantic: semanticIndex });
      setStats({ files: result.files, chunks: result.chunks, symbols: result.symbols, truncated: result.truncated });
      setResults([]);
      setMessages([]);
      setSources([]);
      setStatus(`Indexed ${result.files} files, ${result.symbols} symbols, ${result.chunks} chunks.` +
        (result.truncated ? " Limit reached; some files were skipped." : "") +
        (result.semantic_ready ? " Semantic vectors ready." : ""));
    } catch (err) { setStatus(`Index error: ${String(err)}`); }
    finally { setBusy(false); }
  }

  async function search() {
    if (!project || !query.trim() || busy || streaming) return;
    setBusy(true);
    try {
      const result = await json<SearchResponse>("search", { project, query: query.trim(), semantic: semanticQuery });
      setResults(result.results);
      setStatus(result.warning ?? `Found ${result.results.length} indexed matches.`);
    } catch (err) { setStatus(`Search error: ${String(err)}`); }
    finally { setBusy(false); }
  }

  async function ask() {
    const question = query.trim();
    if (!project || !question || busy || streaming) return;
    const conversation: Message[] = [...messages, { role: "user" as const, content: question }].slice(-12);
    setMessages([...conversation, { role: "assistant", content: "" }]);
    setQuery("");
    setSpeed(null);
    setSources([]);
    setStatus("Retrieving code and generating answer...");
    setStreaming(true);
    const abort = new AbortController();
    controller.current = abort;
    let received = "";
    try {
      const response = await fetch("/api/repository/chat/stream", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project, semantic: semanticQuery, messages: conversation }),
        signal: abort.signal,
      });
      if (!response.ok || !response.body) {
        const problem = await response.json().catch(() => ({})) as { error?: string; detail?: string };
        throw new Error(problem.detail ?? problem.error ?? `HTTP ${response.status}`);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          const event = JSON.parse(line) as Event;
          if (event.type === "sources") setSources(event.sources);
          if (event.type === "error") throw new Error(event.message);
          if (event.type === "done") { setSpeed(event.tokens_per_second); setStatus("Response completed."); }
          if (event.type === "token") {
            received += event.content;
            setMessages([...conversation, { role: "assistant", content: received }]);
          }
        }
        if (done) break;
      }
    } catch (err) {
      setStatus(abort.signal.aborted ? "Generation stopped." : `Chat error: ${String(err)}`);
    } finally {
      // Keep partial output visible after user cancellation.
      setMessages([...conversation, ...(received ? [{ role: "assistant" as const, content: received }] : [])]);
      setStreaming(false);
      controller.current = null;
    }
  }

  return (
    <div className={styles.root}>
      <header className={styles.header}><FolderSearch size={28}/><div>
        <h1>Repository Intelligence</h1>
        <p>Read-only project understanding · Exact search · Symbols · Optional semantic RAG</p>
      </div></header>
      <section className={styles.panel}>
        <label htmlFor="repo-project">Project folder</label>
        <div className={styles.row}>
          <select id="repo-project" value={project} disabled={busy || streaming}
            onChange={e => { setProject(e.target.value); setStats(null); setMessages([]); setResults([]); }}>
            {projects.length === 0 && <option value="">No workspaces found</option>}
            {projects.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
          <button type="button" className={styles.secondary} onClick={() => void refresh()} disabled={busy || streaming}>
            <RefreshCw size={16}/> Refresh
          </button>
        </div>
        <div className={styles.options}>
          <label><input type="checkbox" checked={semanticIndex} disabled={busy || streaming}
            onChange={e => setSemanticIndex(e.target.checked)}/> Generate ChromaDB semantic index (uses all-minilm)</label>
        </div>
        <button type="button" className={styles.primary} onClick={() => void index()}
          disabled={!project || busy || streaming}><Play size={16}/> {busy ? "Working..." : "Index project"}</button>
        {stats && <p className={styles.stats}>Files: {stats.files} · Symbols: {stats.symbols} · Chunks: {stats.chunks}{stats.truncated ? " · Limit reached" : ""}</p>}
        <div className={styles.status} role="status">{status}</div>
      </section>
      <section className={styles.panel}>
        <h2>Search or ask about your code</h2>
        <div className={styles.options}>
          <label><input type="checkbox" checked={semanticQuery} onChange={e => setSemanticQuery(e.target.checked)}/>
            Use semantic retrieval when available (may briefly switch Ollama models)</label>
        </div>
        <textarea value={query} onChange={e => setQuery(e.target.value)} rows={3} maxLength={250}
          placeholder="Where is authentication implemented?" aria-label="Repository question" disabled={busy || streaming}/>
        <div className={styles.row}>
          <button type="button" className={styles.secondary} disabled={!query.trim() || !project || busy || streaming}
            onClick={() => void search()}><Search size={16}/> Search code</button>
          {streaming ? <button type="button" className={styles.stop} onClick={() => controller.current?.abort()}><Square size={16}/> Stop</button> :
            <button type="button" className={styles.primary} disabled={!query.trim() || !project || busy}
              onClick={() => void ask()}>Ask LocalCodingAI</button>}
        </div>
      </section>
      {results.length > 0 && <section className={styles.panel}><h2>Search results</h2>
        {results.map((r, i) => <article className={styles.match} key={`${r.path}:${r.line}:${i}`}>
          <strong>{r.path}:{r.line}</strong> <span>{r.kind} · {r.score.toFixed(2)}</span>
          <pre>{r.snippet}</pre>
        </article>)}
      </section>}
      {messages.length > 0 && <section className={styles.panel}><h2>Repository chat</h2>
        {messages.map((m, i) => <article className={styles.message} key={i}>
          <strong>{m.role === "user" ? "You" : "LocalCodingAI"}</strong>
          <pre>{m.content || "Generating..."}</pre>
        </article>)}
        {speed !== null && <p className={styles.stats}>{speed.toFixed(2)} tokens/sec</p>}
        {sources.length > 0 && <div className={styles.sources}>
          <strong>Indexed sources</strong>
          {sources.map((s, i) => <div key={i}>{s.path}:{s.line} <small>({s.kind})</small></div>)}
        </div>}
        <p className={styles.hint}>This workspace chat is session-only. Your Stage 3 saved chats remain unchanged.</p>
      </section>}
    </div>
  );
}
