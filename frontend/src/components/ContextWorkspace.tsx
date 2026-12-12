"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import styles from "./ContextWorkspace.module.css";

type Note = { id: number; kind: string; title: string; content: string; created_at: string };
type Change = { id: number; path: string; kind: string; revision: number; at: string };
type SymbolRow = { path: string; name: string; type: string; line: number };
type Snapshot = {
  revision: number; indexed_at: string; partial: boolean;
  file_count: number; symbol_count: number;
  files: { path: string; sha256: string; bytes: number }[];
  symbols: SymbolRow[];
};
type Overview = {
  project: string; indexed: boolean; snapshot: Snapshot | null;
  notes: Note[]; changes: Change[];
};
type History = { source: string; kind: string; at: string; description: string; status?: string };
type Answer = { answer: string; revision: number; sources: { path: string; line: number }[] };

async function api<T>(path: string, method: "GET" | "POST" | "DELETE" = "GET", body?: unknown): Promise<T> {
  const res = await fetch(`/api/context/${path}`, {
    method, cache: "no-store",
    headers: method === "POST" ? { "Content-Type": "application/json" } : undefined,
    body: method === "POST" ? JSON.stringify(body ?? {}) : undefined,
  });
  const text = await res.text();
  let data: { detail?: unknown } & Record<string, unknown>;
  try { data = JSON.parse(text) as typeof data; } catch { data = { detail: text }; }
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${res.status}`);
  return data as T;
}

export default function ContextWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [history, setHistory] = useState<History[]>([]);
  const [kind, setKind] = useState("decision");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [brief, setBrief] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let mounted = true;
    async function initialize() {
      try {
        const result = await api<{ projects: string[] }>("projects");
        if (mounted) {
          setProjects(result.projects);
          setProject(result.projects[0] ?? "");
        }
      } catch (exc) { if (mounted) setError(String(exc)); }
    }
    void initialize();
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    if (!project) return;
    let mounted = true;
    async function load() {
      try {
        const [info, events] = await Promise.all([
          api<Overview>(`project/${encodeURIComponent(project)}`),
          api<{ events: History[] }>(`timeline/${encodeURIComponent(project)}`),
        ]);
        if (mounted) { setOverview(info); setHistory(events.events); }
      } catch (exc) { if (mounted) setError(String(exc)); }
    }
    void load();
    return () => { mounted = false; };
  }, [project]);

  const reload = async () => {
    if (!project) return;
    const [info, events] = await Promise.all([
      api<Overview>(`project/${encodeURIComponent(project)}`),
      api<{ events: History[] }>(`timeline/${encodeURIComponent(project)}`),
    ]);
    setOverview(info);
    setHistory(events.events);
  };

  const act = async (task: () => Promise<void>) => {
    setError(""); setNotice(""); setBusy(true);
    try { await task(); } catch (exc) { setError(exc instanceof Error ? exc.message : String(exc)); }
    finally { setBusy(false); }
  };

  const indexProject = () => act(async () => {
    const result = await api<{ revision: number; changes: number; partial: boolean }>("index", "POST", { project });
    await reload();
    setNotice(`Inventory saved: revision ${result.revision}, ${result.changes} changes${result.partial ? "; partial scan" : ""}.`);
  });

  const addNote = () => act(async () => {
    await api<Note>("notes", "POST", { project, kind, title: title.trim(), content: content.trim() });
    setTitle(""); setContent("");
    await reload();
    setNotice("Project note saved to local SQLite.");
  });

  const deleteNote = (id: number) => act(async () => {
    await api(`notes/${encodeURIComponent(project)}/${id}`, "DELETE");
    await reload();
  });

  const loadBrief = () => act(async () => {
    const result = await api<{ text: string }>(`brief/${encodeURIComponent(project)}`);
    setBrief(result.text);
  });

  const ask = () => act(async () => {
    const result = await api<Answer>("ask", "POST", { project, question: question.trim() });
    setAnswer(result);
  });

  return <main className={styles.page}>
    <nav className={styles.nav}>
      <Link href="/">← Chat</Link>
      <Link href="/repository">Repository</Link>
      <Link href="/builder">Stage 11 Builder</Link>
      <Link href="/repair">Stage 12 Repair</Link>
    </nav>
    <h1>Stage 13 · Persistent Project Intelligence</h1>
    <p className={styles.hint}>Remember repository revisions, important decisions, and debugging history across sessions. All data stays on this laptop.</p>
    {error && <p className={styles.error} role="alert">{error}</p>}
    {notice && <p className={styles.notice} role="status">{notice}</p>}

    <section className={styles.panel}>
      <h2>1. Select and index a project</h2>
      <div className={styles.row}>
        <label className={styles.field}>Workspace project
          <select value={project} onChange={e => {
            setProject(e.target.value); setOverview(null); setAnswer(null); setBrief(""); setHistory([]);
          }}>
            <option value="">Select project</option>
            {projects.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <button disabled={!project || busy} onClick={() => { void indexProject(); }}>Index project / detect changes</button>
        <button className={styles.secondary} disabled={!project || busy} onClick={() => { void act(reload); }}>Refresh</button>
      </div>
      {overview?.snapshot ? <>
        <p>Revision <strong>{overview.snapshot.revision}</strong> · {overview.snapshot.file_count} files · {overview.snapshot.symbol_count} symbols · indexed {overview.snapshot.indexed_at}</p>
        {overview.snapshot.partial && <p className={styles.hint}>Partial scan: some files were skipped or scan budget was exceeded. Missing paths are not treated as deletions.</p>}
        <details><summary>Indexed paths and symbols</summary>
          <div className={styles.columns}>
            <ul>{overview.snapshot.files.slice(0, 45).map(f => <li key={f.path}><code>{f.path}</code></li>)}</ul>
            <ul>{overview.snapshot.symbols.slice(0, 45).map((s, i) => <li key={`${s.path}-${s.line}-${i}`}><code>{s.name}</code> — {s.path}:{s.line}</li>)}</ul>
          </div>
        </details>
      </> : <p className={styles.hint}>This project has not been indexed in Stage 13 yet.</p>}
    </section>

    <section className={styles.panel}>
      <h2>2. Save architecture decisions and requirements</h2>
      <p className={styles.hint}>Notes are saved only when you click Save. Do not enter secrets, passwords, or tokens.</p>
      <div className={styles.row}>
        <label className={styles.field}>Type
          <select value={kind} onChange={e => setKind(e.target.value)}>
            <option value="decision">Architecture decision</option>
            <option value="requirement">Requirement</option>
            <option value="convention">Coding convention</option>
            <option value="finding">Debugging finding</option>
          </select>
        </label>
        <label className={styles.field}>Title
          <input value={title} maxLength={120} onChange={e => setTitle(e.target.value)} placeholder="Example: Use SQLite for local persistence" />
        </label>
      </div>
      <label className={styles.field}>Details
        <textarea value={content} maxLength={2000} rows={3} onChange={e => setContent(e.target.value)} placeholder="Reason, tradeoffs, acceptance criteria..." />
      </label>
      <button disabled={!project || busy || title.trim().length < 3 || content.trim().length < 3} onClick={() => { void addNote(); }}>Save project note</button>
      {overview?.notes.length ? <div className={styles.noteList}>
        {overview.notes.map(note => <article key={note.id} className={styles.note}>
          <div className={styles.row}><strong>{note.title}</strong><small>{note.kind}</small>
            <button className={styles.danger} disabled={busy} onClick={() => { void deleteNote(note.id); }}>Delete</button></div>
          <p>{note.content}</p>
        </article>)}
      </div> : <p className={styles.hint}>No saved project notes yet.</p>}
    </section>

    <section className={styles.panel}>
      <h2>3. Ask Ollama using saved project context</h2>
      <p className={styles.hint}>The question uses your saved notes, file inventory, and current code excerpts. Stage 13 does not edit code or run tests.</p>
      <label className={styles.field}>Project question
        <textarea value={question} maxLength={850} rows={3} onChange={e => setQuestion(e.target.value)} placeholder="What modules handle task storage, and what design decisions should I preserve?" />
      </label>
      <div className={styles.row}>
        <button disabled={busy || !overview?.indexed || question.trim().length < 3} onClick={() => { void ask(); }}>Ask with project memory</button>
        <button className={styles.secondary} disabled={busy || !overview?.indexed} onClick={() => { void loadBrief(); }}>Generate context brief</button>
      </div>
      {answer && <article className={styles.answer}>
        <h3>Answer (indexed revision {answer.revision})</h3>
        <pre>{answer.answer}</pre>
        <p className={styles.hint}>Sources: {answer.sources.length ? answer.sources.map(s => `${s.path}:${s.line}`).join(", ") : "none"}</p>
      </article>}
      {brief && <article className={styles.answer}>
        <div className={styles.row}><h3>Reusable project brief</h3>
          <button className={styles.secondary} onClick={() => { void navigator.clipboard.writeText(brief); }}>Copy brief</button></div>
        <pre>{brief}</pre>
      </article>}
    </section>

    <section className={styles.panel}>
      <h2>4. Persistent change and agent history</h2>
      <p className={styles.hint}>Changes are detected when you re-index. Stage 11 and Stage 12 activity appears here when available.</p>
      {history.length ? <ul className={styles.history}>
        {history.slice(0, 35).map((event, i) => <li key={`${i}-${event.at}`}>
          <strong>{event.kind}</strong> — {event.description} <span>{event.status ? `· ${event.status} ` : ""}{event.source} · {event.at}</span>
        </li>)}
      </ul> : <p className={styles.hint}>No history yet. Index the project, modify a source file, and index again to detect changes.</p>}
    </section>
  </main>;
}
