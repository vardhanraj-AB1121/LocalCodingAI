"use client";

import { useEffect, useState } from "react";
import { Check, FileCode2, Folder, FolderPlus, RefreshCw, Save, ShieldAlert, Trash2 } from "lucide-react";
import styles from "./FileWorkspace.module.css";

type Operation = "create" | "replace" | "delete" | "mkdir";
type Entry = { name: string; path: string; type: "file" | "directory" };
type TreeResponse = { directory: string; entries: Entry[]; truncated: boolean };
type ReadResponse = { path: string; content: string; sha256: string; bytes: number };
type PreviewResponse = {
  token: string; path: string; operation: Operation; diff: string;
  expires_in_seconds: number; before_bytes: number; after_bytes: number;
};
type ApplyResponse = { status: string; path: string; operation: Operation; backup: string | null; message: string };

async function api<T>(route: string, payload?: object): Promise<T> {
  const response = await fetch(`/api/files/${route}`, {
    method: payload === undefined ? "GET" : "POST",
    headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
  });
  const data = await response.json() as { detail?: string; error?: string };
  if (!response.ok) throw new Error(data.detail ?? data.error ?? `HTTP ${response.status}`);
  return data as T;
}

function errorText(err: unknown): string { return err instanceof Error ? err.message : String(err); }

export default function FileWorkspace() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [folder, setFolder] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [selected, setSelected] = useState("");
  const [target, setTarget] = useState("");
  const [content, setContent] = useState("");
  const [operation, setOperation] = useState<Operation>("create");
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("Select a project in D:\\LocalCodingAI\\workspaces.");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void api<{ projects: string[] }>("projects")
        .then(result => {
          setProjects(result.projects);
          setProject(result.projects[0] ?? "");
          if (result.projects.length === 0) setStatus("No projects found. Create a folder inside workspaces first.");
        })
        .catch(err => setStatus(`Connection error: ${errorText(err)}`));
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!project) return;
    const timer = window.setTimeout(() => {
      void api<TreeResponse>(`tree/${encodeURIComponent(project)}?path=${encodeURIComponent(folder)}`)
        .then(data => {
          setEntries(data.entries);
          if (data.truncated) setStatus("Directory list was truncated at 250 entries.");
        })
        .catch(err => setStatus(`Could not load directory: ${errorText(err)}`));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [project, folder]);

  async function refresh() {
    try {
      const data = await api<{ projects: string[] }>("projects");
      setProjects(data.projects);
      setProject(current => data.projects.includes(current) ? current : (data.projects[0] ?? ""));
      if (!project) return;
      const tree = await api<TreeResponse>(`tree/${encodeURIComponent(project)}?path=${encodeURIComponent(folder)}`);
      setEntries(tree.entries);
      setStatus("Workspace refreshed.");
    } catch (err) { setStatus(`Refresh failed: ${errorText(err)}`); }
  }

  async function choose(entry: Entry) {
    setPreview(null);
    if (entry.type === "directory") {
      setFolder(entry.path);
      setStatus(`Opened ${entry.path}/`);
      return;
    }
    setBusy(true);
    try {
      const result = await api<ReadResponse>(`read/${encodeURIComponent(project)}?path=${encodeURIComponent(entry.path)}`);
      setSelected(result.path);
      setTarget(result.path);
      setContent(result.content);
      setOperation("replace");
      setStatus(`Opened ${result.path} (${result.bytes} bytes). Preview before saving.`);
    } catch (err) { setStatus(`Read failed: ${errorText(err)}`); }
    finally { setBusy(false); }
  }

  function changeOperation(value: Operation) {
    setOperation(value);
    setPreview(null);
    if (value === "create" || value === "mkdir") {
      setSelected("");
      setTarget(folder ? `${folder}/` : "");
      setContent("");
    } else if (selected) {
      setTarget(selected);
    }
  }

  async function makePreview() {
    if (!project || !target.trim() || busy) return;
    setBusy(true);
    setPreview(null);
    try {
      const result = await api<PreviewResponse>("preview", {
        project, path: target.trim(), operation,
        content: operation === "create" || operation === "replace" ? content : "",
      });
      setPreview(result);
      setStatus(`Review the ${operation} preview. Nothing has been written yet.`);
    } catch (err) { setStatus(`Preview rejected: ${errorText(err)}`); }
    finally { setBusy(false); }
  }

  async function applyPreview() {
    if (!preview || busy) return;
    const prepared = preview;
    if (!window.confirm(`Approve ${prepared.operation.toUpperCase()} for ${project}/${prepared.path}?`)) return;
    setBusy(true);
    setPreview(null);
    try {
      const result = await api<ApplyResponse>("apply", { token: prepared.token });
      setStatus(`${result.operation} applied: ${result.path}. ${result.backup ? `Backup: ${result.backup}.` : ""} Re-index in Stage 4 to refresh code search.`);
      const tree = await api<TreeResponse>(`tree/${encodeURIComponent(project)}?path=${encodeURIComponent(folder)}`);
      setEntries(tree.entries);
      if (result.operation === "delete") {
        setSelected(""); setTarget(""); setContent(""); setOperation("create");
      } else if (result.operation === "create" || result.operation === "replace") {
        const current = await api<ReadResponse>(`read/${encodeURIComponent(project)}?path=${encodeURIComponent(result.path)}`);
        setSelected(current.path); setTarget(current.path); setContent(current.content); setOperation("replace");
      }
    } catch (err) { setStatus(`Apply failed: ${errorText(err)}. Create a fresh preview before trying again.`); }
    finally { setBusy(false); }
  }

  const parent = folder.includes("/") ? folder.substring(0, folder.lastIndexOf("/")) : "";

  return (
    <div className={styles.root}>
      <header className={styles.header}>
        <FileCode2 size={30} aria-hidden />
        <div><h1>File Workspace</h1><p>Stage 5 · Local-only · Preview + explicit approval before changes</p></div>
      </header>
      <section className={styles.panel}>
        <div className={styles.row}>
          <label htmlFor="file-project">Project</label>
          <select id="file-project" value={project} disabled={busy} onChange={event => {
            setProject(event.target.value); setFolder(""); setEntries([]); setSelected("");
            setTarget(""); setContent(""); setPreview(null); setOperation("create");
          }}>
            {projects.length === 0 && <option value="">No projects</option>}
            {projects.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
          <button type="button" onClick={() => void refresh()} disabled={busy}><RefreshCw size={16} /> Refresh</button>
        </div>
        <p className={styles.breadcrumb}><button type="button" onClick={() => { setFolder(""); setPreview(null); }}>Root</button>{folder ? ` / ${folder}` : ""}</p>
        {folder && <button type="button" onClick={() => { setFolder(parent); setPreview(null); }} disabled={busy}>← Parent directory</button>}
        <div className={styles.list} aria-label="Project files">
          {entries.length === 0 && <p className={styles.hint}>No accessible files in this folder.</p>}
          {entries.map(entry => <button type="button" key={entry.path} className={entry.path === selected ? styles.selected : ""} disabled={busy} onClick={() => void choose(entry)}>
            {entry.type === "directory" ? <Folder size={16}/> : <FileCode2 size={16}/>}
            <span>{entry.name}</span>{entry.type === "directory" && <span className={styles.hint}>Folder</span>}
          </button>)}
        </div>
      </section>
      <section className={styles.panel}>
        <h2>Prepare a file operation</h2>
        <p className={styles.hint}>Paths are relative to the selected project. Use / between folders. Existing files can only be replaced or deleted after opening them.</p>
        <div className={styles.row}>
          <label htmlFor="file-operation">Operation</label>
          <select id="file-operation" value={operation} disabled={busy} onChange={event => changeOperation(event.target.value as Operation)}>
            <option value="create">Create file</option>
            <option value="replace">Replace file contents</option>
            <option value="delete">Delete file</option>
            <option value="mkdir">Create folder</option>
          </select>
        </div>
        <label htmlFor="file-target">Project-relative target path</label>
        <input id="file-target" type="text" value={target} disabled={busy || operation === "delete" || operation === "replace"}
          placeholder="src/utils/example.py" onChange={event => { setTarget(event.target.value); setPreview(null); }} />
        {(operation === "create" || operation === "replace") && <>
          <label htmlFor="file-editor">UTF-8 file contents</label>
          <textarea id="file-editor" spellCheck={false} rows={15} value={content} disabled={busy}
            onChange={event => { setContent(event.target.value); setPreview(null); }} placeholder="Write or paste source code here" />
        </>}
        {(operation === "delete" || operation === "replace") && !selected && <p className={styles.warning}>Select an existing file in the browser before modifying or deleting it.</p>}
        <button type="button" className={styles.primary} disabled={busy || !project || !target.trim() || ((operation === "delete" || operation === "replace") && (!selected || selected !== target))} onClick={() => void makePreview()}>
          <ShieldAlert size={16} /> Preview {operation}
        </button>
      </section>
      {preview && <section className={styles.panel}>
        <h2>Review before applying</h2>
        <p className={styles.warning}><ShieldAlert size={16}/> This action changes project files. Review carefully; the preview expires after 10 minutes.</p>
        <p className={styles.hint}>{preview.operation} · {preview.path} · {preview.before_bytes} → {preview.after_bytes} bytes</p>
        <pre className={styles.diff}>{preview.diff}</pre>
        <div className={styles.row}>
          <button type="button" className={styles.primary} disabled={busy} onClick={() => void applyPreview()}><Check size={16}/> Approve and apply</button>
          <button type="button" disabled={busy} onClick={() => { setPreview(null); setStatus("Preview cancelled. No files were changed."); }}><Trash2 size={15}/> Cancel</button>
        </div>
      </section>}
      <section className={styles.panel}>
        <div className={styles.row}><Save size={17}/><strong>Operation status</strong></div>
        <p className={styles.status} role="status">{status}</p>
        <p className={styles.hint}><FolderPlus size={14}/> No code is executed in Stage 5. Re-index edited projects on the Repository Intelligence page to refresh Stage 4 search results.</p>
      </section>
    </div>
  );
}
